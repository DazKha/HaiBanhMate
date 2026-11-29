"""Four-node LangGraph runtime shared by Streamlit and evaluation."""
import json, os, re, sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.sqlite import SqliteSaver
from .schemas import LeadState, MessageInput
from .storage import Storage
from .tools import MarketplaceTools
from .deepseek import DeepSeekAgent, load_env_file

AMOUNT_RE=re.compile(r'(?<![\w/])(\d+(?:[.,]\d+)?)\s*(triệu|tr)\b',re.I)
BUDGET_RE=re.compile(r'(?:ngân sách(?:\s+(?:tối đa|khoảng|tầm|là|thành))?|tối đa|chỉ mua(?:\s+tối đa)?|không quá|trần giá|tầm|khoảng|có thể lên(?: tới)?|nâng lên|đổi ngân sách thành)\s*(\d+(?:[.,]\d+)?)(?:\s*[-–]\s*(\d+(?:[.,]\d+)?))?\s*(triệu|tr)\b',re.I)
class Runtime:
 def __init__(self,storage=None,model=None,clock=None):
  load_env_file(); self.storage=storage or Storage(os.getenv('MARKETPLACE_DB','marketplace.sqlite3'))
  self.tools=MarketplaceTools(self.storage,clock=clock); self.clock=clock or (lambda:datetime.now().astimezone())
  self.model=model
  if model is None and os.getenv('DEEPSEEK_API_KEY') and os.getenv('MARKETPLACE_OFFLINE')!='1': self.model=DeepSeekAgent()
  self.metadata=json.loads((Path(__file__).resolve().parents[1]/'data/metadata.json').read_text())
  g=StateGraph(LeadState)
  g.add_node('update_state',self.update_state); g.add_node('agent',self.agent); g.add_node('execute_tools',self.execute_tools); g.add_node('finalize',self.finalize)
  g.add_edge(START,'update_state'); g.add_edge('update_state','agent')
  g.add_conditional_edges('agent',lambda s:'execute_tools' if s.get('tool_request') and s.get('tool_rounds',0)<3 else 'finalize',{'execute_tools':'execute_tools','finalize':'finalize'})
  g.add_edge('execute_tools','agent'); g.add_edge('finalize',END)
  self.checkpoint_conn=self.storage.conn if self.storage.path==':memory:' else sqlite3.connect(self.storage.path,check_same_thread=False)
  self.checkpoint_conn.execute('PRAGMA busy_timeout=5000')
  self.checkpointer=SqliteSaver(self.checkpoint_conn); self.checkpointer.setup(); self.graph=g.compile(checkpointer=self.checkpointer)
 def config(self,cid): return {'configurable':{'thread_id':cid},'recursion_limit':20}
 def close(self):
  if self.checkpoint_conn is not self.storage.conn: self.checkpoint_conn.close()
  self.storage.close()
 def get_state(self,cid):
  snap=self.graph.get_state(self.config(cid)); return dict(snap.values) if snap and snap.values else None
 @staticmethod
 def _amounts(text): return [int(round(float(x.replace(',','.'))*1_000_000)) for x,_ in AMOUNT_RE.findall(text)]
 @staticmethod
 def _has_budget_intent(text):
  low=text.lower()
  return any(w in low for w in ('ngân sách','tối đa','chỉ mua','không quá','trần giá','có thể chi','tầm','khoảng','budget'))
 @staticmethod
 def _budget_amounts(text):
  match=BUDGET_RE.search(text)
  if not match:return []
  values=[match.group(1)]+([match.group(2)] if match.group(2) else [])
  return [int(round(float(v.replace(',','.'))*1_000_000)) for v in values]
 @staticmethod
 def _is_hard_cap(text):
  low=text.lower(); return any(w in low for w in ('tối đa','chỉ mua','không quá','trần giá','budget cap','hard cap','có thể lên','nâng lên'))
 def _resolve_listing(self,text,amounts):
  low=text.lower(); candidates=[]
  for item in self.tools.listings:
   model=item['model'].lower()
   if model not in low: continue
   year=str(item['year'])
   if year in low or not re.search(r'20\d\d',low): candidates.append(item)
  if len(candidates)>1 and amounts:
   exact=[x for x in candidates if x['price_vnd'] in amounts]
   if len(exact)==1: candidates=exact
  if len(candidates)>1 and amounts:
   exact=[x for x in candidates if x['price_vnd'] in amounts]
   if len(exact)==1: candidates=exact
  return candidates[0] if len(candidates)==1 else None, len(candidates)>1
 def _extract_message_facts(self,state,m):
  text=m['text']; low=text.lower(); role=m['sender']; cid=m['conversation_id']; mid=m['message_id']
  amounts=self._amounts(text); listing,ambiguous=self._resolve_listing(text,amounts)
  if listing is None:
   meta_id=self.metadata.get('participants',{}).get(cid,{}).get('listing_id')
   mapped=next((x for x in self.tools.listings if x['listing_id']==meta_id),None)
   if mapped and mapped['model'].lower() in low: listing=mapped; ambiguous=False
  budget_amounts=self._budget_amounts(text)
  if role=='buyer':
   brands=[x for x in ('Honda','Yamaha') if x.lower() in low]
   if brands: state['constraints']['brands']=brands; state['facts']['preferred_brands']={'value':brands,'owner':'buyer','status':'reported','source_message_id':mid}
   years=re.findall(r'(?:đời|từ năm|năm|từ)\s*(20\d\d)',low)
   if years: state['constraints']['min_year']=max(map(int,years)); state['facts']['min_year']={'value':state['constraints']['min_year'],'owner':'buyer','status':'reported','source_message_id':mid}
   if any(x in low for x in ('hcm','tp.hcm','hồ chí minh','sài gòn')):
    state['constraints']['location']='HCM'; state['facts']['location']={'value':'HCM','owner':'buyer','status':'reported','source_message_id':mid}
  if role=='buyer' and budget_amounts:
   val=max(budget_amounts)
   if self._is_hard_cap(text):
    state['constraints']['buyer_budget_vnd']=val; key='buyer_budget_cap'
   else:
    state['constraints']['buyer_budget_target_vnd']=val; key='buyer_budget_target'
   state['facts'][key]={'value':val,'owner':'buyer','status':'reported','source_message_id':mid}
  if role=='buyer' and listing and amounts and not self._has_budget_intent(text):
   amount=amounts[-1]
   state['facts']['mentioned_listing_price']={'value':amount,'owner':'buyer','status':'reported','source_message_id':mid,'listing_id':listing['listing_id']}
   self._set_listing(state,listing,mid)
  if role=='seller' and amounts:
   if listing: self._set_listing(state,listing,mid)
   state['facts']['seller_ask']={'value':amounts[-1],'owner':'seller','status':'reported','source_message_id':mid,'listing_id':listing['listing_id'] if listing else None}
   if not listing: state['open_questions']=['Which listing does the seller price refer to?']
  if role=='buyer' and any(w in low for w in ('chọn','lấy','chiếc thứ hai','chiếc thứ 2','chiếc thứ nhất','chiếc thứ 1')) and state.get('last_search_results'):
   index=1 if any(w in low for w in ('thứ hai','thứ 2')) else 0
   rows=state['last_search_results']
   if len(rows)>index: listing=self.tools.get_listing_detail(rows[index]['listing_id']); self._set_listing(state,listing,mid)
  elif listing and role=='buyer' and any(w in low for w in ('chọn','lấy','đổi sang','chiếc','con ','xe ')):
   self._set_listing(state,listing,mid)
  if ambiguous: state['open_questions']=['Bạn đang nói đến tin đăng nào? Mình thấy có nhiều xe cùng mẫu.']
  elif role=='buyer' and amounts and not budget_amounts and not listing:
   state['facts']['unscoped_price']={'value':amounts[-1],'owner':'buyer','status':'reported','source_message_id':mid}
   state['open_questions']=['Bạn đang nhắc đến tin đăng nào? Mình sẽ không coi số tiền này là ngân sách khi chưa rõ ngữ cảnh.']
  if role=='seller' and any(w in low for w in ('giấy tờ','rút hồ sơ','sang tên')):
   listing_id=(listing or state.get('active_listing') or {}).get('listing_id')
   existing=next((r for r in state['risks'] if r.get('type')=='paperwork_review' and r.get('listing_id')==listing_id and r.get('status')=='pending_review'),None)
   if existing: existing.setdefault('evidence_message_ids',[existing.pop('evidence_message_id',mid)]).append(mid)
   else: state['risks'].append({'type':'paperwork_review','listing_id':listing_id,'evidence_message_id':mid,'status':'pending_review'})
   self.tools.create_handoff(cid,listing_id,'Material paperwork issue',{'source_message_id':mid,'text':text},mid)
  if role in {'buyer','seller'}:
   if self._explicit_consent(low):
    self.tools.record_consent(cid,role,True,mid)
   elif self._explicit_refusal(low): self.tools.record_consent(cid,role,False,mid)
   state['channel_consents']=self.tools.consent_state(cid)
   if role=='seller' and any(w in low for w in ('trực tiếp','không muốn qua trung gian','không qua môi giới')):
    state['channel_preferences']['seller']='direct_marketplace_chat'
   if role=='seller' and ('số điện thoại' in low or 'phone' in low):
    state['channel_preferences']['seller']='phone_requested_no_consent'
    state['facts']['personal_contact_consent']={'value':False,'owner':'seller','status':'not_granted','source_message_id':mid}
   proposal=state.get('pending_proposal')
   if proposal and self._confirms_proposal(low):
    updated=self.tools.confirm_proposal(cid,role,source_message_id=mid)
    state['pending_proposal']=self.tools.current_proposal(cid); state['pending_confirmations']=self._confirmation_state(cid)
    if state['pending_proposal'].get('status')=='pending': state['lead_stage']='viewing_awaiting_confirmation'
  return listing
 @staticmethod
 def _explicit_consent(low):
  return any(x in low for x in ('đồng ý kết nối','đồng ý mở chat','đồng ý chat trực tiếp','mình đồng ý chat','tôi đồng ý chat','ok kết nối','xác nhận kết nối'))
 @staticmethod
 def _explicit_refusal(low):
  return any(x in low for x in ('không đồng ý kết nối','không muốn mở chat trên nền tảng','không đồng ý chat trực tiếp'))
 @staticmethod
 def _confirms_proposal(low): return any(x in low for x in ('xác nhận lịch','đồng ý lịch','đồng ý đề xuất','xác nhận đề xuất','chốt lịch'))
 def _set_listing(self,state,item,source_id):
  previous=(state.get('active_listing') or {}).get('listing_id')
  if previous and previous!=item['listing_id']:
   self.tools.invalidate_proposal(state['conversation_id'],'Active listing changed')
   state['pending_proposal']=None; state['pending_confirmations']={}
  state['active_listing']={k:item[k] for k in ('listing_id','seller_id','brand','model','year')}
  state['active_listing']['source_message_id']=source_id
  state['lead_stage']='listing_selected'
 def _initial(self,cid):
  meta=self.metadata.get('participants',{}).get(cid,{})
  return {'conversation_id':cid,'participants':{'buyer':meta.get('buyer_id','buyer-'+cid),'seller':meta.get('seller_id','seller-'+cid)},'lead_stage':'new','constraints':{},'facts':{},'active_listing':None,'open_questions':[],'risks':[],'channel_consents':{},'channel_preferences':{},'pending_proposal':None,'pending_confirmations':{},'summary':'','recent_messages':[],'tool_rounds':0,'turn':0,'state_version':0}
 def update_state(self,state):
  m=state['input']; cid=m['conversation_id']; state.setdefault('constraints',{}); state.setdefault('facts',{}); state.setdefault('risks',[]); state.setdefault('open_questions',[]); state.setdefault('channel_consents',{}); state.setdefault('channel_preferences',{})
  state['tool_request']=None; state['tool_result']=None; state['tool_rounds']=0; state['model_error']=None; state['next_best_action']=None; state['last_action']=None
  if state.get('channel_id') and m.get('channel_id')==state.get('channel_id') and m['sender'] in {'buyer','seller'}: m['audience']='shared_channel'
  duplicate=self.storage.has_message(cid,m['message_id']) or any(x.get('message_id')==m['message_id'] for x in state.get('recent_messages',[]))
  if not duplicate:
   state.setdefault('recent_messages',[]).append(m); self.storage.event(cid,'AGENT_ACTION' if m['sender']=='agent' else 'USER_MESSAGE',m)
   self._extract_message_facts(state,m)
  state['channel_consents']=self.tools.consent_state(cid)
  if state.get('channel_id') and m.get('channel_id')==state['channel_id'] and m['sender'] in {'buyer','seller'}:
   state['last_audience']='shared_channel'
  return state
 def agent(self,state):
  if state.get('tool_rounds',0)>=3:
   state['tool_request']=None; state['last_response']='Mình cần thêm thông tin để tiếp tục an toàn.'; return state
  if self.model:
   try:
    state=self.model(state); state['model_error']=None; return state
   except Exception as e:
    kind=type(e).__name__; status=getattr(e,'status_code',None)
    state['model_error']='AuthenticationError: invalid model credentials (HTTP 401)' if status==401 else (f'{kind}: model request failed')
  return self._offline_agent(state)
 def _offline_agent(self,state):
  m=state['input']; low=m['text'].lower(); role=m['sender']; state['tool_request']=None
  if state.get('tool_result'):
   tr=state['tool_result']; state['last_response']=self._tool_response(state,tr)
   result=tr.get('result'); reason=result.get('status') if isinstance(result,dict) else tr.get('status','Used the tool result')
   state['last_action']={'type':'tool_failure' if tr.get('status')=='failed' else tr.get('tool','respond'),'reason':tr.get('safe_error') or reason,'evidence':[m['message_id']]}
   return state
  if state.get('pending_proposal') and state.get('pending_confirmations',{}).keys()>={'buyer','seller'}:
   p=state['pending_proposal']; state['tool_request']={'name':'book_appointment','args':{'listing_id':p['listing_id'],'time':p['time'],'place':p['place']}}
  elif state.get('channel_consents',{}).get('buyer',{}).get('status')=='granted' and state.get('channel_consents',{}).get('seller',{}).get('status')=='granted' and state.get('active_listing') and not state.get('channel_id'):
   state['tool_request']={'name':'create_chat_bridge','args':{'listing_id':state['active_listing']['listing_id']}}
  elif (state.get('active_listing') or {}).get('source_message_id')==m['message_id'] and any(w in low for w in ('chọn','lấy','đổi sang','chiếc','con ','xe ')):
   state['tool_request']={'name':'get_listing_detail','args':{'listing_id':state['active_listing']['listing_id']}}
  elif state.get('risks') and any(r.get('listing_id')== (state.get('active_listing') or {}).get('listing_id') for r in state['risks']) and any(w in low for w in ('đặt lịch','booking','book','hẹn')):
   state['next_best_action']={'type':'handoff','reason':'Listing has unresolved paperwork evidence','evidence':[r['evidence_message_id'] for r in state['risks']]}
   state['last_response']='Tin này đang chờ rà soát giấy tờ; mình chưa thể đề xuất đặt lịch. Bạn có muốn xem lựa chọn khác không?'
  elif state.get('pending_proposal') and state.get('pending_proposal',{}).get('status')=='pending':
   state['lead_stage']='viewing_awaiting_confirmation'; state['last_response']='Đã ghi nhận xác nhận của bạn; đang chờ bên còn lại xác nhận đúng đề xuất này.'
  elif state.get('channel_consents',{}).get(role,{}).get('status')=='granted' and state.get('active_listing') and not state.get('channel_id') and not all(state.get('channel_consents',{}).get(p,{}).get('status')=='granted' for p in ('buyer','seller')):
   state['lead_stage']='awaiting_channel_consent'; state['last_response']='Đã ghi nhận sự đồng ý của bạn. Cần sự đồng ý riêng của bên còn lại trước khi mở chat.'
  elif role=='buyer' and (budget:=state['constraints'].get('buyer_budget_vnd') or state['constraints'].get('buyer_budget_target_vnd')) and (state['facts'].get('buyer_budget_cap',{}).get('source_message_id')==m['message_id'] or state['facts'].get('buyer_budget_target',{}).get('source_message_id')==m['message_id'] or any(w in low for w in ('tìm xe','tìm giúp','search','xem lựa chọn'))):
   args={'price_range':[0,budget]}
   if state['constraints'].get('brands'): args['brand']=state['constraints']['brands']
   if state['constraints'].get('min_year'): args['year_range']=[state['constraints']['min_year'],2100]
   if state['constraints'].get('location'): args['location']=state['constraints']['location']
   state['tool_request']={'name':'search_listings','args':args}
  elif 'số điện thoại' in low:
   state['last_response']='Mình có thể kết nối qua chat trên nền tảng sau khi cả hai đồng ý. Mình không chia sẻ số điện thoại khi chưa có sự đồng ý.'
   state['last_action']={'type':'respect_refusal','reason':'No explicit owner consent to share a phone number','evidence':[m['message_id']]}
  elif state.get('open_questions'): state['last_response']=state['open_questions'][0]
  else: state['last_response']='Mình đã ghi nhận. Bạn muốn tìm xe theo ngân sách nào, hay chọn một tin đăng cụ thể?'
  if state.get('tool_request'): state['last_response']='Mình đang xử lý bước tiếp theo theo xác nhận và tin đăng đã chọn.'
  if not state.get('last_action'):
   state['last_action']={'type':state['tool_request']['name'] if state.get('tool_request') else 'clarify','reason':'Continue from current lead constraints','evidence':[m['message_id']]}
  return state
 def _tool_response(self,state,tr):
  name=tr.get('tool'); result=tr.get('result') or {}
  if tr.get('status')=='failed': return f"Mình chưa hoàn tất thao tác ({tr.get('safe_error','tool failed')}). Có thể thử lại sau khi kiểm tra thông tin."
  if name=='search_listings': return f"Mình tìm thấy {len(result)} lựa chọn phù hợp. Bạn có thể chọn một chiếc để xem chi tiết."
  if name=='get_listing_detail': return f"Đây là thông tin tin {result.get('brand')} {result.get('model')} {result.get('year')}: {result.get('price_vnd')} VND. Tình trạng giấy tờ: {result.get('paperwork','chưa rõ')}."
  if name=='create_chat_bridge': return f"Đã mở chat trực tiếp cho hai bên. Mã kênh: {result['channel_id']}"
  if name=='book_appointment': return 'Lịch xem xe đã được xác nhận.' if result.get('status')=='confirmed' else 'Mình đã lưu đề xuất xem xe. Cần xác nhận từ cả buyer và seller cho đúng giờ, địa điểm và xe.'
  return 'Mình đã ghi lại yêu cầu chuyển bộ phận phụ trách xem xét.'
 def execute_tools(self,state):
  req=state.get('tool_request'); state['tool_request']=None; state['tool_rounds']=state.get('tool_rounds',0)+1
  if not req:return state
  name=req['name']; args=req.get('args',{}); cid=state['conversation_id']; mid=state['input']['message_id']
  self.storage.event(cid,'TOOL_CALL',{'tool':name,'args':args,'turn':state.get('turn',0)})
  try:
   if name=='search_listings':
    from .schemas import SearchQuery
    query=SearchQuery.model_validate(args).model_dump(exclude_none=True)
    hard=state['constraints'].get('buyer_budget_vnd'); maxprice=query.get('price_range',[0,hard or 10**12])[1]
    if state['constraints'].get('brands'):
     requested=query.get('brand'); known=state['constraints']['brands']
     query['brand']=[b for b in (requested or known) if b.lower() in [k.lower() for k in known]]
     if not query['brand']: raise ValueError('Search conflicts with known buyer brand requirements')
    if state['constraints'].get('min_year'):
     yr=query.get('year_range',[state['constraints']['min_year'],2100]); query['year_range']=[max(yr[0],state['constraints']['min_year']),yr[1]]
    if state['constraints'].get('location') and not query.get('location'): query['location']=state['constraints']['location']
    cap=hard or state['constraints'].get('buyer_budget_target_vnd')
    if cap and not query.get('price_range'): query['price_range']=[0,cap]
    elif hard and maxprice>hard: query['price_range']=[query.get('price_range',[0,hard])[0],hard]
    result=self.tools.search_listings(query); state['search_results']=result; state['last_search_results']=result; state['lead_stage']='searching'
   elif name=='get_listing_detail':
    result=self.tools.get_listing_detail(args['listing_id']); self._set_listing(state,result,mid)
    if result.get('paperwork')!='ready':
     existing=next((r for r in state['risks'] if r.get('type')=='paperwork_review' and r.get('listing_id')==result['listing_id'] and r.get('status')=='pending_review'),None)
     if existing: existing.setdefault('evidence_message_ids',[existing.pop('evidence_message_id',mid)]).append(mid)
     else: state['risks'].append({'type':'paperwork_review','listing_id':result['listing_id'],'evidence_message_id':mid,'status':'pending_review'})
     self.tools.create_handoff(cid,result['listing_id'],'Material paperwork issue',{'fixture_paperwork':result.get('paperwork')},mid)
   elif name=='create_chat_bridge':
    listing_id=args['listing_id']; active=state.get('active_listing') or {}
    if active.get('listing_id')!=listing_id: raise ValueError('Select and inspect this listing first')
    result=self.tools.create_chat_bridge(state['participants']['buyer'],active['seller_id'],listing_id,cid)
    state['channel_id']=result['channel_id']; state['lead_stage']='connected'; state['last_audience']='shared_channel'
   elif name=='book_appointment':
    listing_id=args['listing_id']; active=state.get('active_listing') or {}
    if active.get('listing_id')!=listing_id: raise ValueError('Viewing listing must be the active selected listing')
    proposal=self.tools.set_proposal(cid,listing_id,args['time'],args['place'],mid)
    state['pending_proposal']=proposal; state['pending_confirmations']=self._confirmation_state(cid); state['lead_stage']='viewing_proposed'
    if proposal['status'] in {'confirmed','booked'}:
     channel=state.get('channel_id')
     if not channel: raise ValueError('Create the shared chat before booking a viewing')
     result=self.tools.book_appointment(channel,args['time'],args['place'],cid,listing_id)
     if result['status']=='confirmed':
      state['booking_id']=result['booking_id']; state['booking_status']='confirmed'; state['pending_proposal']=None; state['pending_confirmations']={}; state['lead_stage']='booked'
    else: result={'status':'awaiting_confirmations','proposal_id':proposal['proposal_id']}; state['booking_status']='pending_confirmations'
   elif name=='log_event':
    kind=args['event_type']; reason=args['reason']; evidence=args.get('evidence',[]); listing_id=args.get('listing_id') or (state.get('active_listing') or {}).get('listing_id')
    if kind in {'HANDOFF','ESCALATION'}:
     hid=self.tools.create_handoff(cid,listing_id,reason,evidence,mid); result={'handoff_id':hid,'status':'pending'}
     state['lead_stage']='handoff_pending'
    else: result=self.tools.log_event(cid,{'type':kind,'reason':reason,'evidence':evidence,'listing_id':listing_id})
   else: raise ValueError('Unsupported tool')
   state['tool_result']={'tool':name,'result':result,'status':'success'}
   self.storage.event(cid,'TOOL_RESULT',state['tool_result'])
  except Exception as exc:
   reconciled=None
   if name=='create_chat_bridge' and state.get('active_listing'):
    reconciled=self.tools.existing_bridge(cid,state['active_listing']['listing_id'])
    if reconciled:
     state['channel_id']=reconciled['channel_id']; state['lead_stage']='connected'; state['tool_result']={'tool':name,'status':'reconciled','result':{'channel_id':reconciled['channel_id'],'status':'existing'}}
   elif name=='book_appointment' and state.get('channel_id'):
    reconciled=self.tools.existing_booking(state['channel_id'],args.get('listing_id',''),args.get('time',''),args.get('place',''))
    if reconciled:
     state['booking_id']=reconciled['booking_id']; state['booking_status']='confirmed'; state['pending_proposal']=None; state['lead_stage']='booked'; state['tool_result']={'tool':name,'status':'reconciled','result':{'booking_id':reconciled['booking_id'],'status':'existing'}}
   if reconciled: self.storage.event(cid,'TOOL_RESULT',state['tool_result'])
   else:
    error=str(exc); state['tool_result']={'tool':name,'status':'failed','safe_error':error}
    if name=='book_appointment': state['booking_status']='failed'
    self.storage.event(cid,'TOOL_RESULT',state['tool_result'])
   self.storage.event(cid,'TOOL_RESULT',state['tool_result'])
  return state
 def _confirmation_state(self,cid):
  rows=self.storage.conn.execute('SELECT participant,proposal_id,source_message_id FROM confirmations WHERE conversation_id=?',(cid,)).fetchall()
  return {r['participant']:{'proposal_id':r['proposal_id'],'source_message_id':r['source_message_id']} for r in rows}
 def finalize(self,state):
  cid=state['conversation_id']; m=state['input']; response=state.get('last_response','')
  state['turn']=state.get('turn',0)+1; state['state_version']=state.get('state_version',0)+1
  audience='shared_channel' if state.get('channel_id') else m['sender']
  state['last_audience']=audience
  assistant={'conversation_id':cid,'message_id':f"agent-{state['turn']}",'sender':'agent','text':response,'timestamp':m['timestamp'],'audience':audience,'channel_id':state.get('channel_id'),'turn':state['turn']}
  state.setdefault('recent_messages',[]).append(assistant)
  tr=state.get('tool_result') or {}
  tool_type=tr.get('tool','respond'); result=tr.get('result')
  result_status=result.get('status') if isinstance(result,dict) else tr.get('status')
  if tr.get('status')=='failed': tool_type='tool_failure'
  elif tool_type=='book_appointment' and result_status=='awaiting_confirmations': tool_type='propose_viewing'
  action=state.get('last_action') or state.get('next_best_action') or {'type':tool_type,'reason':tr.get('safe_error') or result_status or 'Respond to latest message','evidence':[m['message_id']]}
  state['last_action']=action; state['next_best_action']=action
  self.storage.event(cid,'AGENT_ACTION',{'turn':state['turn'],'state_version':state['state_version'],'action':action,'text':response,'audience':audience,'channel_id':state.get('channel_id')})
  self.storage.event(cid,'STATE_UPDATE',{'turn':state['turn'],'state_version':state['state_version'],'lead_stage':state.get('lead_stage'),'active_listing':state.get('active_listing')})
  messages=state['recent_messages']; window=int(os.getenv('MEMORY_RECENT_WINDOW','10'))
  keep=max(2,window//2)
  if len(messages)>window:
   old=messages[:-keep]; previous=state.get('summary','')
   addition=' | '.join(f"{x.get('sender')}: {x.get('text')}" for x in old)
   state['summary']='\n'.join(x for x in (previous,addition) if x)[-3000:]
   state['recent_messages']=messages[-keep:]
  return state
 def import_historical(self,message):
  m=MessageInput.model_validate(message).model_dump(mode='json'); cid=m['conversation_id']; config=self.config(cid)
  old=self.get_state(cid) or self._initial(cid); old['input']=m
  state=self.update_state(old)
  self.graph.update_state(config,state)
  return self.get_state(cid)
 def preview_action(self,cid):
  state=self.get_state(cid)
  if not state:return {'type':'clarify','args':{},'reason':'Lead state is empty'}
  state['tool_request']=None; state['tool_result']=None; state['model_tool_call']=None; state['last_action']=None
  result=self.agent(state)
  req=result.get('tool_request')
  return {'type':req['name'] if req else (result.get('last_action') or {}).get('type','clarify'),'args':req.get('args',{}) if req else {},'reason':(result.get('last_action') or {}).get('reason',''),'evidence':(result.get('last_action') or {}).get('evidence',[]),'reply':result.get('last_response',''),'model_error':result.get('model_error')}
 def invoke(self,message):
  m=MessageInput.model_validate(message).model_dump(mode='json'); cid=m['conversation_id']
  if not self.graph.get_state(self.config(cid)).values:
   initial=self._initial(cid); initial['input']=m; payload=initial
  else: payload={'input':m}
  return self.graph.invoke(payload,config=self.config(cid))
 def record_feedback(self,cid,correction,outcome):
  state=self.get_state(cid) or {}; turn=state.get('turn',0); version=state.get('state_version',0); action=state.get('last_action')
  feedback_id=self.storage.save_feedback(cid,turn,version,action,correction,outcome)
  if outcome in {'booked','closed','dropped'}:
   self.graph.update_state(self.config(cid),{'reported_outcome':outcome,'reported_outcome_status':'reported','state_version':version+1})
  return feedback_id
 def resolve_handoff(self,cid,handoff_id,resolution):
  result=self.tools.resolve_handoff(handoff_id,resolution)
  state=self.get_state(cid) or {}; risks=state.get('risks',[])
  row=self.storage.conn.execute('SELECT listing_id FROM handoffs WHERE id=?',(handoff_id,)).fetchone()
  for risk in risks:
   if row and risk.get('listing_id')==row['listing_id']:
    risk['status']='resolved'
  if state:
   self.graph.update_state(self.config(cid),{'risks':risks,'state_version':state.get('state_version',0)+1})
  return result

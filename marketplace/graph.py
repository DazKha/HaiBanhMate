"""Four-node LangGraph runtime shared by Streamlit and evaluation."""
import json, os, sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.sqlite import SqliteSaver
from .schemas import LeadState, MessageInput, SemanticUpdate, TOOL_MODELS
from .storage import Storage
from .tools import MarketplaceTools
from .deepseek import DeepSeekAgent, load_env_file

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
  snap=self.graph.get_state(self.config(cid)); state=dict(snap.values) if snap and snap.values else None
  if state and state.get('channel_id') and not self._channel_matches_context(state):
   self._detach_channel(state,'Legacy or stale channel has no current scoped consent')
   state['state_version']=state.get('state_version',0)+1
   self.storage.event(cid,'STATE_UPDATE',{'state_version':state['state_version'],'reason':'Legacy or stale channel detached'})
   self.graph.update_state(self.config(cid),{k:state.get(k) for k in ('channel_id','channel_context','previous_channels','pending_proposal','pending_confirmations','lead_stage','state_version')})
   snap=self.graph.get_state(self.config(cid)); state=dict(snap.values) if snap and snap.values else state
  return state
 def _extraction_context(self,state,message):
  known_sources=[{k:m.get(k) for k in ('message_id','sender','audience','channel_id','text')} for m in state.get('recent_messages',[])[-24:]]
  if not any(m.get('message_id')==message['message_id'] for m in known_sources):
   known_sources.append({k:message.get(k) for k in ('message_id','sender','audience','channel_id','text')})
  return {'conversation_id':state['conversation_id'],'actor':message['sender'],'current_message':message,
   'state':{k:state.get(k) for k in ('participants','lead_stage','constraints','facts','active_listing','risks','open_questions','channel_consents','channel_preferences','pending_proposal','pending_confirmations','channel_id','channel_context')},
   'rolling_summary':state.get('summary',''),'recent_conversation':known_sources,
   'recent_tool_results':state.get('search_results',[]),'last_listings_presented':state.get('last_search_presented',state.get('last_search_results',[])),
   'available_inventory':[{k:item.get(k) for k in ('listing_id','brand','model','year','price_vnd','location','seller_id','available','paperwork')} for item in self.tools.listings],
   'lead_fixture_listing_id':self.metadata.get('participants',{}).get(state['conversation_id'],{}).get('listing_id'),
   'valid_source_message_ids':[m['message_id'] for m in known_sources if m.get('message_id')]}
 @staticmethod
 def _evidence_source(state,source_id,evidence_text):
  if not source_id or not evidence_text:return None
  messages=list(state.get('recent_messages',[]))+([state.get('input',{})] if state.get('input') else [])
  source=next((m for m in messages if m.get('message_id')==source_id),None)
  if not source:return None
  if evidence_text.casefold().strip() not in (source.get('text') or '').casefold():return None
  return source
 @staticmethod
 def _clarify(state,question):
  if question not in state.setdefault('open_questions',[]): state['open_questions'].append(question)
 def _resolve_semantic_listing(self,state,reference):
  if reference.listing_id:
   by_id=next((item for item in self.tools.listings if item['listing_id']==reference.listing_id),None)
   if by_id:
    if reference.model_signal and by_id['model'].casefold()!=reference.model_signal.casefold(): return None
    if reference.year_signal is not None and by_id['year']!=reference.year_signal: return None
    return by_id
  if reference.kind=='explicit_id': return None
  if reference.kind in {'model','model_year'} and reference.model_signal:
   matches=[item for item in self.tools.listings if item['model'].casefold()==reference.model_signal.casefold() and (reference.year_signal is None or item['year']==reference.year_signal)]
   return matches[0] if len(matches)==1 else None
  if reference.kind=='ordinal' and reference.ordinal:
   rows=state.get('last_search_presented') or state.get('last_search_results') or []
   if 1<=reference.ordinal<=len(rows):
    listing_id=rows[reference.ordinal-1].get('listing_id')
    return next((item for item in self.tools.listings if item['listing_id']==listing_id),None)
  return None
 def _active_context(self,state):
  listing=state.get('active_listing') or {}; participants=state.get('participants') or {}
  if not listing.get('listing_id') or not listing.get('seller_id') or not participants.get('buyer'):return None
  return {'listing_id':listing['listing_id'],'buyer_id':participants['buyer'],'seller_id':listing['seller_id']}
 def _channel_matches_context(self,state):
  channel_id=state.get('channel_id'); context=self._active_context(state)
  if not channel_id or not context:return False
  bridge=self.tools.bridge(channel_id); consents=self.tools.consent_state(state['conversation_id'],**context)
  return bool(bridge and all(bridge[k]==context[k] for k in context) and all(consents.get(p,{}).get('status')=='granted' for p in ('buyer','seller')))
 def _detach_channel(self,state,reason):
  channel_id=state.get('channel_id')
  if not channel_id:return
  bridge=self.tools.bridge(channel_id) or {}
  context={k:bridge[k] for k in ('listing_id','buyer_id','seller_id') if k in bridge}
  old={'channel_id':channel_id,**context}
  channels=state.setdefault('previous_channels',[])
  if not any(x.get('channel_id')==channel_id for x in channels):channels.append(old)
  state['channel_id']=None; state['channel_context']=None
  self.tools.invalidate_proposal(state['conversation_id'],reason)
  state['pending_proposal']=None; state['pending_confirmations']={}
  state['lead_stage']='awaiting_channel_consent'
  self.storage.event(state['conversation_id'],'CHANNEL_DETACHED',{'channel_id':channel_id,'context':context,'reason':reason})
 def _message_matches_active_context(self,state,message):
  channel_id=message.get('channel_id')
  if not channel_id:return True
  bridge=self.tools.bridge(channel_id); context=self._active_context(state)
  return bool(bridge and context and state.get('channel_id')==channel_id and all(bridge[k]==context[k] for k in context))
 def _apply_semantic_update(self,state,update,m):
  role=m['sender']; cid=m['conversation_id']; mid=m['message_id']; update=SemanticUpdate.model_validate(update)
  # A changed proposal creates a new version; agreement expressed in the same
  # sentence cannot confirm that not-yet-current version.
  if update.proposal_change and (update.proposal_change.time or update.proposal_change.place) and update.viewing_confirmation.status!='unchanged':
   update.viewing_confirmation.status='unchanged'; update.viewing_confirmation.source_message_id=None; update.viewing_confirmation.evidence_text=''
  state['semantic_update']=update.model_dump(mode='json'); state['semantic_status']='applied'
  if role not in {'buyer','seller'}: return
  for change in update.constraint_updates:
   source=self._evidence_source(state,change.source_message_id,change.evidence_text)
   if role!='buyer': continue
   if not source or source.get('sender')!='buyer': self._clarify(state,'Mình chưa xác thực được câu nguồn của thay đổi tiêu chí. Bạn có thể nhắc lại tiêu chí cần cập nhật không?'); continue
   key={'buyer_budget_target_vnd':'buyer_budget_target_vnd','buyer_budget_hard_cap_vnd':'buyer_budget_vnd'}.get(change.field,change.field)
   fact_key={'buyer_budget_target_vnd':'buyer_budget_target','buyer_budget_hard_cap_vnd':'buyer_budget_cap'}.get(change.field,change.field)
   if change.operation=='remove': state['constraints'].pop(key,None); state['facts'].pop(fact_key,None); continue
   value=change.value
   if change.field.startswith('buyer_budget') and (not isinstance(value,int) or value<=0): self._clarify(state,'Mức ngân sách chưa rõ; bạn cho mình số tiền hợp lệ được không?'); continue
   state['constraints'][key]=value
   state['facts'][fact_key]={'value':value,'owner':'buyer','status':'reported','source_message_id':change.source_message_id,'evidence_text':change.evidence_text,'subject':'buyer','object_scope':change.object_scope}
  resolved=self._resolve_semantic_listing(state,update.listing_reference)
  reference=update.listing_reference
  ref_source=self._evidence_source(state,reference.source_message_id,reference.evidence_text) if reference.source_message_id else None
  if reference.kind not in {'none','ambiguous'} and (not ref_source or ref_source.get('sender')!=role):
   resolved=None; self._clarify(state,'Mình chưa xác thực được câu nguồn của lựa chọn xe. Bạn có thể nhắc lại tin muốn chọn không?')
  if reference.kind=='explicit_id' and reference.listing_id and not resolved:
   state['open_questions'].append('Mình chưa tìm thấy listing ID đó trong inventory/context được cung cấp. Bạn có thể xác nhận tin đăng không?')
  if reference.kind=='ambiguous' or (('select_listing' in update.intents or 'listing_detail' in update.intents) and resolved is None):
   state['open_questions'].append('Bạn muốn chọn tin nào? Mình chưa thể phân biệt xe được nhắc đến.')
  elif reference.kind=='rejected':
   state['open_questions'].append('Đã ghi nhận bạn chưa chọn listing đó. Bạn muốn xem tin nào tiếp theo?')
  elif resolved and role=='buyer' and ('select_listing' in update.intents or ('listing_detail' in update.intents and not state.get('active_listing'))):
   if reference.ordinal:
    rows=state.get('last_search_presented') or state.get('last_search_results') or []
    ordinal_id=rows[reference.ordinal-1].get('listing_id') if reference.ordinal<=len(rows) else None
    if resolved and ordinal_id and resolved['listing_id']!=ordinal_id:
     state['open_questions'].append('Tên xe và thứ tự trong danh sách không khớp. Bạn muốn chọn listing nào?')
     resolved=None
   if resolved:
    self._set_listing(state,resolved,reference.source_message_id or mid)
    state['active_listing']['selection_evidence']=reference.evidence_text
    state['listing_selection']={'listing_id':resolved['listing_id'],'source_message_id':reference.source_message_id,'evidence_text':reference.evidence_text,'signals':reference.model_dump(mode='json')}
    state['open_questions']=[question for question in state.get('open_questions',[]) if 'chọn tin nào' not in question and 'Tên xe và thứ tự' not in question]
  elif resolved and role=='seller' and ('seller_ask' in {price.kind for price in update.price_mentions} or 'paperwork' in update.intents):
   self._set_listing(state,resolved,reference.source_message_id or mid)
  for price in update.price_mentions:
   source=self._evidence_source(state,price.source_message_id,price.evidence_text)
   if not source or source.get('sender')!=role: self._clarify(state,'Mình chưa xác thực được giá được nhắc tới. Bạn có thể gửi lại giá hoặc tin đăng không?'); continue
   if not isinstance(price.amount_vnd,int) or price.amount_vnd<=0: self._clarify(state,'Giá xe chưa rõ; bạn có thể xác nhận số tiền không?'); continue
   listing_id=price.listing_id if any(x['listing_id']==price.listing_id for x in self.tools.listings) else None
   if listing_id is None and resolved: listing_id=resolved['listing_id']
   if listing_id is None and state.get('active_listing'): listing_id=state['active_listing']['listing_id']
   value={'value':price.amount_vnd,'owner':role,'status':'reported','source_message_id':price.source_message_id,'evidence_text':price.evidence_text,'listing_id':listing_id,'subject':role,'object_scope':price.kind}
   if price.kind=='seller_ask' and role=='seller': state['facts']['seller_ask']=value
   elif price.kind=='listing_price': state['facts']['mentioned_listing_price']=value
   elif price.kind=='budget_target' and role=='buyer': state['constraints']['buyer_budget_target_vnd']=price.amount_vnd; state['facts']['buyer_budget_target']=value
   elif price.kind=='hard_cap' and role=='buyer': state['constraints']['buyer_budget_vnd']=price.amount_vnd; state['facts']['buyer_budget_cap']=value
  context=self._active_context(state)
  current_channel_message=self._message_matches_active_context(state,m)
  if m.get('channel_id') and not current_channel_message: state['stale_channel_message']=True
  # Preferences about intermediaries and personal-contact sharing are not
  # scoped to an active vehicle listing. Keep their evidence, but never infer
  # marketplace-chat consent from either preference.
  if not state['stale_channel_message']:
   intermediary=update.intermediary_preference
   pref_source=self._evidence_source(state,intermediary.source_message_id,intermediary.evidence_text) if intermediary.status!='unchanged' else None
   if intermediary.status!='unchanged' and pref_source and pref_source.get('sender')==role:
    state.setdefault('channel_preferences',{})[role]={'status':intermediary.status,'condition':intermediary.condition,'source_message_id':intermediary.source_message_id,'evidence_text':intermediary.evidence_text}
   contact=update.personal_contact
   contact_source=self._evidence_source(state,contact.source_message_id,contact.evidence_text) if contact.status!='unchanged' else None
   if role=='buyer' and contact_source and contact_source.get('sender')=='buyer':
    contact_status={'affirmative':'granted','negative':'refused','deferred':'pending','conditional':'conditional','unclear':'unclear'}[contact.status]
    state['facts']['personal_contact_consent']={'value':contact_status=='granted','owner':role,'status':contact_status,'source_message_id':contact.source_message_id,'evidence_text':contact.evidence_text,'object_scope':'personal_contact'}
  if not state['stale_channel_message'] and context:
   consent=update.channel_consent
   source=self._evidence_source(state,consent.source_message_id,consent.evidence_text) if consent.status!='unchanged' else None
   if consent.status!='unchanged' and (consent.object_scope!='marketplace_chat' or not source or source.get('sender')!=role): self._clarify(state,'Mình chưa thể gắn câu trả lời với consent mở chat cho listing hiện tại. Bạn xác nhận lại việc dùng chat marketplace được không?')
   if consent.object_scope=='marketplace_chat' and consent.status!='unchanged' and source and source.get('sender')==role and role in {'buyer','seller'}:
    mapped={'affirmative':'granted','negative':'refused','deferred':'pending','conditional':'conditional','unclear':'unclear'}[consent.status]
    self.tools.record_consent(cid,role,mapped,consent.source_message_id,**context)
    state['channel_consent_response']={'status':mapped,'source_message_id':consent.source_message_id,**context,'evidence_text':consent.evidence_text}
    if mapped=='refused': state['lead_stage']='connection_refused'
    elif mapped!='granted': state['lead_stage']='awaiting_channel_consent'
    elif state.get('channel_id') is None: state['lead_stage']='awaiting_channel_consent'
   proposal=state.get('pending_proposal')
   change=update.proposal_change
   change_source=self._evidence_source(state,change.source_message_id,change.evidence_text) if change else None
   if proposal and change and change_source and change_source.get('sender')==role and (change.time or change.place):
    next_time=change.time or proposal['time']; next_place=change.place or proposal['place']
    if next_time!=proposal['time'] or next_place!=proposal['place']:
     changed=self.tools.set_proposal(cid,proposal['listing_id'],next_time,next_place,change.source_message_id)
     state['pending_proposal']=changed; state['pending_confirmations']={}; state['proposal_updated_this_turn']=True; state['lead_stage']='viewing_proposed'
     state['confirmation_response']={'status':'proposal_changed','source_message_id':change.source_message_id,'proposal_id':changed['proposal_id'],'evidence_text':change.evidence_text}
   confirmation=update.viewing_confirmation
   confirm_source=self._evidence_source(state,confirmation.source_message_id,confirmation.evidence_text) if confirmation.status!='unchanged' else None
   current=state.get('pending_proposal')
   if current and confirmation.object_scope=='viewing_proposal' and confirmation.status!='unchanged' and confirm_source and confirm_source.get('sender')==role and role in {'buyer','seller'}:
    status={'affirmative':'confirmed','negative':'refused','deferred':'pending','conditional':'conditional','unclear':'unclear'}[confirmation.status]
    exact=confirmation.proposal_id==current['proposal_id']
    if exact and status=='confirmed' and current_channel_message:
     proposed={k:current[k] for k in ('listing_id','time','place')}
     self.tools.confirm_proposal(cid,role,proposal=proposed,source_message_id=confirmation.source_message_id)
     state['pending_confirmations']=self._confirmation_state(cid)
    else:
     if exact:self.tools.clear_confirmation(cid,role,current['proposal_id'],status,confirmation.source_message_id)
     state['pending_confirmations'][role]={'proposal_id':confirmation.proposal_id,'source_message_id':confirmation.source_message_id,'status':status,'evidence_text':confirmation.evidence_text}
    state['confirmation_response']={'status':status if exact else 'unclear','source_message_id':confirmation.source_message_id,'proposal_id':confirmation.proposal_id,'evidence_text':confirmation.evidence_text}
    if not exact: self._clarify(state,'Tin nhắn chưa xác nhận đúng phiên bản lịch hiện tại. Bạn xác nhận lại lịch đang hiển thị giúp mình nhé?')
    confirmations=self._confirmation_state(cid)
    state['lead_stage']='viewing_confirmed' if {p for p,item in confirmations.items() if item.get('status')=='confirmed'}=={'buyer','seller'} else 'viewing_awaiting_confirmation'
   elif confirmation.status!='unchanged' and (not confirm_source or confirm_source.get('sender')!=role or confirmation.object_scope!='viewing_proposal'):
    self._clarify(state,'Mình chưa xác thực được nội dung xác nhận cho đề xuất xem xe hiện tại. Bạn xác nhận lại giúp mình nhé?')
   state['pending_proposal']=self.tools.current_proposal(cid)
   state['channel_consents']=self.tools.consent_state(cid,**context)
  for risk in update.risk_updates:
   source=self._evidence_source(state,risk.source_message_id,risk.evidence_text)
   if not source or source.get('sender')!=role: self._clarify(state,'Mình chưa xác thực được nguồn thông tin giấy tờ/tình trạng xe. Bạn gửi lại chi tiết được không?'); continue
   listing_id=risk.listing_id if any(x['listing_id']==risk.listing_id for x in self.tools.listings) else None
   if listing_id is None:
    scoped=[item for item in self.tools.listings if risk.model_signal and item['model'].casefold()==risk.model_signal.casefold() and (risk.year_signal is None or item['year']==risk.year_signal)]
    listing_id=scoped[0]['listing_id'] if len(scoped)==1 else ((state.get('active_listing') or {}).get('listing_id'))
   if not listing_id: continue
   existing=next((r for r in state['risks'] if r.get('kind',r.get('type'))==risk.kind and r.get('listing_id')==listing_id and r.get('status') in {'pending_review','reported'}),None)
   if risk.kind=='paperwork_review' and risk.paperwork_status:
    state['facts']['paperwork_status_reported']={'value':risk.paperwork_status,'owner':role,'status':'reported','source_message_id':risk.source_message_id,'evidence_text':risk.evidence_text,'listing_id':listing_id}
   has_hold=self.storage.conn.execute("SELECT 1 FROM handoffs WHERE conversation_id=? AND listing_id=? AND status='pending' LIMIT 1",(cid,listing_id)).fetchone()
   if risk.status=='resolved' and role in {'buyer','seller'} and has_hold:
    # Participant claims are reported facts; only the local review action resolves a hold.
    risk_status='pending_review'
   else: risk_status='pending_review' if risk.kind=='paperwork_review' and risk.status=='reported' and risk.paperwork_status=='pending' else risk.status
   item={'type':risk.kind,'kind':risk.kind,'listing_id':listing_id,'status':risk_status,'source_message_id':risk.source_message_id,'evidence_message_id':risk.source_message_id,'evidence_text':risk.evidence_text,'reported_by':role}
   if existing: existing.update(item)
   else: state['risks'].append(item)
   if risk.kind=='paperwork_review' and risk.status=='reported' and risk.paperwork_status=='pending': self.tools.create_handoff(cid,listing_id,'Reported paperwork issue',{'source_message_id':risk.source_message_id,'text':risk.evidence_text},risk.source_message_id)
  for uncertainty in update.uncertainties:
   if uncertainty.question and (not uncertainty.source_message_id or self._evidence_source(state,uncertainty.source_message_id,uncertainty.evidence_text)):
    if uncertainty.question not in state['open_questions']: state['open_questions'].append(uncertainty.question)
  for request in update.verification_requests:
   source=self._evidence_source(state,request.source_message_id,request.evidence_text)
   if not source or source.get('sender')!=role: self._clarify(state,'Mình chưa xác thực được yêu cầu kiểm tra này. Bạn nhắc lại điều cần kiểm tra được không?'); continue
   listing_id=request.listing_id if any(item['listing_id']==request.listing_id for item in self.tools.listings) else None
   if not listing_id and request.model_signal:
    matches=[item for item in self.tools.listings if item['model'].casefold()==request.model_signal.casefold() and (request.year_signal is None or item['year']==request.year_signal)]
    listing_id=matches[0]['listing_id'] if len(matches)==1 else None
   if not listing_id: listing_id=(state.get('active_listing') or {}).get('listing_id')
   entry={'topic':request.topic,'listing_id':listing_id,'source_message_id':request.source_message_id,'evidence_text':request.evidence_text,'status':'pending'}
   state.setdefault('verification_requests',[])
   if not any(item.get('topic')==entry['topic'] and item.get('listing_id')==entry['listing_id'] and item.get('status')=='pending' for item in state['verification_requests']):
    state['verification_requests'].append(entry)
 def _set_listing(self,state,item,source_id):
  previous=state.get('active_listing') or {}; previous_id=previous.get('listing_id')
  participants=state.setdefault('participants',{})
  buyer_id=participants.get('buyer')
  changed=previous_id is not None and (previous_id!=item['listing_id'] or previous.get('seller_id')!=item['seller_id'])
  if changed:
   old_channel=state.get('channel_id')
   if old_channel:self._detach_channel(state,'Active listing context changed')
   else:
    self.tools.invalidate_proposal(state['conversation_id'],'Active listing context changed')
    state['pending_proposal']=None; state['pending_confirmations']={}
   if state.get('booking_id') and state.get('booking_listing_id',previous_id)!=item['listing_id']:
    history=state.setdefault('historical_bookings',[])
    history.append({'booking_id':state['booking_id'],'listing_id':state.get('booking_listing_id',previous_id)})
    state['booking_id']=None; state['booking_status']='historical'; state['booking_listing_id']=None
  state['active_listing']={k:item[k] for k in ('listing_id','seller_id','brand','model','year')}
  state['active_listing']['source_message_id']=source_id
  participants['seller']=item['seller_id']
  state['lead_stage']='listing_selected'
  context=self._active_context(state)
  state['channel_consents']=self.tools.consent_state(state['conversation_id'],**context) if context else {}
  if state.get('channel_id') and not self._channel_matches_context(state):
   self._detach_channel(state,'Active listing context changed or consent is no longer granted')
  if not state.get('channel_id') and context:
   consents=state['channel_consents']
   if all(consents.get(p,{}).get('status')=='granted' for p in ('buyer','seller')):
    old=self.tools.existing_bridge(state['conversation_id'],item['listing_id'])
    if old and all(old[k]==context[k] for k in context):
     state['channel_id']=old['channel_id']; state['channel_context']=context.copy()
 def _initial(self,cid):
  meta=self.metadata.get('participants',{}).get(cid,{})
  return {'conversation_id':cid,'participants':{'buyer':meta.get('buyer_id','buyer-'+cid),'seller':meta.get('seller_id','seller-'+cid)},'lead_stage':'new','constraints':{},'facts':{'personal_contact_consent':{'value':False,'status':'not_granted','object_scope':'personal_contact'}},'active_listing':None,'open_questions':[],'risks':[],'verification_requests':[],'channel_consents':{},'channel_preferences':{},'pending_proposal':None,'pending_confirmations':{},'previous_channels':[],'historical_bookings':[],'summary':'','recent_messages':[],'last_search_presented':[],'tool_rounds':0,'turn':0,'state_version':0,'channel_id':None,'model_status':'unknown'}
 def update_state(self,state):
  m=state['input']; cid=m['conversation_id']
  for key,default in (('constraints',{}),('facts',{}),('risks',[]),('open_questions',[]),('channel_consents',{}),('channel_preferences',{})):
   state.setdefault(key,default)
  state['tool_request']=None; state['tool_result']=None; state['tool_rounds']=0; state['model_error']=None
  state['next_best_action']=None; state['last_action']=None; state['stale_channel_message']=False
  state['proposal_updated_this_turn']=False; state['channel_consent_response']=None; state['confirmation_response']=None
  if state.get('channel_id') and m.get('channel_id')==state.get('channel_id') and m['sender'] in {'buyer','seller'}:
   m['audience']='shared_channel'
  duplicate=self.storage.has_message(cid,m['message_id']) or any(x.get('message_id')==m['message_id'] for x in state.get('recent_messages',[]))
  if duplicate:
   state['semantic_status']='duplicate'; state['model_status']='ready'; return state
  state.setdefault('recent_messages',[]).append(m)
  self.storage.event(cid,'AGENT_ACTION' if m['sender']=='agent' else 'USER_MESSAGE',m)
  if m['sender'] not in {'buyer','seller'}:
   state['semantic_status']='ignored'; state['model_status']='ready'
  elif not self.model or not hasattr(self.model,'extract'):
   state['semantic_status']='unavailable'; state['model_status']='unavailable'; state['model_error']='ModelUnavailable'
  else:
   try:
    update=SemanticUpdate.model_validate(self.model.extract(self._extraction_context(state,m)))
    self._apply_semantic_update(state,update,m)
    state['model_status']='ready'; state['model_error']=None
    metrics=getattr(self.model,'metrics',None)
    if metrics is not None: state['model_usage']=dict(metrics)
   except Exception as exc:
    state['semantic_status']='failed'; state['semantic_error']='Structured semantic extraction failed'
    state['model_status']='failed'; state['model_error']=f'{type(exc).__name__}: semantic extraction failed'
    self.storage.event(cid,'MODEL_ERROR',{'stage':'update_state','kind':type(exc).__name__,'message_id':m['message_id']})
  context=self._active_context(state)
  state['channel_consents']=self.tools.consent_state(cid,**context) if context else {}
  if state.get('channel_id') and not self._channel_matches_context(state):
   self._detach_channel(state,'Active channel has no current scoped consent or listing match')
  if state.get('channel_id') and m.get('channel_id')==state['channel_id'] and m['sender'] in {'buyer','seller'}:
   state['last_audience']='shared_channel'
  return state
 def agent(self,state):
  if state.get('tool_rounds',0)>=3:
   state['tool_request']=None; state['model_status']='tool_limit'
   state['last_response']='Mình đã đạt giới hạn thao tác tự động ở lượt này. Thông tin đã có được lưu; bước tiếp theo đang chờ xử lý.'
   state['next_best_action']={'type':'pending','reason':'Per-turn tool-call limit reached','evidence':[state['input']['message_id']]}
   return state
  if not self.model or not hasattr(self.model,'extract'):
   state['tool_request']=None; state['model_status']='unavailable'; state['model_error']='ModelUnavailable'
   state['last_response']='Mô hình hiện không khả dụng nên lượt này chưa được xử lý. Tin nhắn đã được lưu; vui lòng thử lại sau.'
   state['next_best_action']={'type':'model_unavailable','reason':'Semantic model is not configured','evidence':[state['input']['message_id']]}
   return state
  if state.get('model_error'):
   state['tool_request']=None
   state['last_response']='Mô hình chưa xử lý được lượt này. Tin nhắn đã được lưu nhưng chưa áp dụng thay đổi; vui lòng thử lại.'
   state['next_best_action']={'type':'model_failed','reason':'Model call failed; no deterministic action was substituted','evidence':[state['input']['message_id']]}
   return state
  try:
   output=self.model(state)
   if isinstance(output,dict) and 'input' not in output and ('action' in output or 'reply' in output):
    action=output.get('action','respond'); state['last_response']=output.get('reply','')
    if action in TOOL_MODELS: state['tool_request']={'name':action,'args':output.get('args',{})}
    state['next_best_action']={'type':action,'reason':output.get('reason','Model selected next action'),'evidence':output.get('evidence',[state['input']['message_id']])}
   elif isinstance(output,dict): state.update(output)
   state['model_error']=None; state['model_status']='ready'
   return state
  except Exception as exc:
   status=getattr(exc,'status_code',None); kind='AuthenticationError' if status==401 else type(exc).__name__
   state['tool_request']=None; state['model_status']='failed'; state['model_error']=f'{kind}: model request failed'
   state['last_response']='Mô hình gặp lỗi khi xử lý lượt này. Tin nhắn đã được lưu nhưng chưa hoàn tất; vui lòng thử lại.'
   state['next_best_action']={'type':'model_failed','reason':'Model call failed; no deterministic action was substituted','evidence':[state['input']['message_id']]}
   self.storage.event(state['conversation_id'],'MODEL_ERROR',{'stage':'agent','kind':kind,'message_id':state['input']['message_id']})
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
  name=req['name']; args=dict(req.get('args',{})); decision_reason=args.pop('decision_reason',None); decision_evidence=args.pop('evidence',[]); cid=state['conversation_id']; mid=state['input']['message_id']
  self.storage.event(cid,'TOOL_CALL',{'tool':name,'args':args,'turn':state.get('turn',0)})
  try:
   if name not in TOOL_MODELS: raise ValueError('Unsupported tool request')
   args=TOOL_MODELS[name].model_validate(args).model_dump(mode='json',exclude_none=True)
   available_sources={x.get('message_id') for x in state.get('recent_messages',[])}|{mid}
   if decision_evidence and any(evidence not in available_sources for evidence in decision_evidence):
    raise ValueError('Tool decision cites evidence outside conversation context')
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
    result=self.tools.search_listings(query); state['search_results']=result; state['last_search_results']=result; state['last_search_presented']=result; state['lead_stage']='searching'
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
    context=self._active_context(state)
    if not context or context['seller_id']!=active['seller_id']: raise ValueError('Active listing participants are incomplete')
    result=self.tools.create_chat_bridge(state['participants']['buyer'],active['seller_id'],listing_id,cid)
    state['channel_id']=result['channel_id']; state['channel_context']=context.copy(); state['lead_stage']='connected'; state['last_audience']='shared_channel'
   elif name=='book_appointment':
    listing_id=args['listing_id']; active=state.get('active_listing') or {}
    if active.get('listing_id')!=listing_id: raise ValueError('Viewing listing must be the active selected listing')
    channel=state.get('channel_id'); bridge=self.tools.bridge(channel) if channel else None; context=self._active_context(state)
    if not bridge or not context or any(bridge[k]!=context[k] for k in context): raise ValueError('Create a current listing channel before proposing a viewing')
    proposal=self.tools.set_proposal(cid,listing_id,args['time'],args['place'],mid)
    state['pending_proposal']=proposal; state['pending_confirmations']=self._confirmation_state(cid); state['lead_stage']='viewing_proposed'
    if proposal['status'] in {'confirmed','booked'}:
     result=self.tools.book_appointment(channel,args['time'],args['place'],cid,listing_id)
     if result['status'] in {'confirmed','existing'}:
      state['booking_id']=result['booking_id']; state['booking_listing_id']=listing_id; state['booking_status']='confirmed'; state['pending_proposal']=None; state['pending_confirmations']={}; state['lead_stage']='booked'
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
     context=self._active_context(state)
     if context and all(reconciled[k]==context[k] for k in context):
      state['channel_id']=reconciled['channel_id']; state['channel_context']=context.copy(); state['lead_stage']='connected'; state['tool_result']={'tool':name,'status':'reconciled','result':{'channel_id':reconciled['channel_id'],'status':'existing'}}
   elif name=='book_appointment' and state.get('channel_id'):
    reconciled=self.tools.existing_booking(state['channel_id'],args.get('listing_id',''),args.get('time',''),args.get('place',''))
    if reconciled:
     state['booking_id']=reconciled['booking_id']; state['booking_listing_id']=args.get('listing_id'); state['booking_status']='confirmed'; state['pending_proposal']=None; state['lead_stage']='booked'; state['tool_result']={'tool':name,'status':'reconciled','result':{'booking_id':reconciled['booking_id'],'status':'existing'}}
   if reconciled: self.storage.event(cid,'TOOL_RESULT',state['tool_result'])
   else:
    error=str(exc); state['tool_result']={'tool':name,'status':'failed','safe_error':error}
    if name=='book_appointment': state['booking_status']='failed'
    self.storage.event(cid,'TOOL_RESULT',state['tool_result'])
   self.storage.event(cid,'TOOL_RESULT',state['tool_result'])
  return state
 def _confirmation_state(self,cid):
  rows=self.storage.conn.execute('SELECT participant,proposal_id,source_message_id FROM confirmations WHERE conversation_id=?',(cid,)).fetchall()
  return {r['participant']:{'proposal_id':r['proposal_id'],'source_message_id':r['source_message_id'],'status':'confirmed'} for r in rows}
 def finalize(self,state):
  cid=state['conversation_id']; m=state['input']; response=state.get('last_response','')
  tr=state.get('tool_result') or {}
  if tr.get('status')=='failed':
   response='Mình chưa hoàn tất thao tác. Tin nhắn đã được lưu; bạn có thể thử lại sau khi kiểm tra thông tin.'
   state['last_response']=response
   state['next_best_action']={'type':'tool_failure','reason':tr.get('safe_error','Tool failed'),'evidence':[m['message_id']]}
  state['turn']=state.get('turn',0)+1; state['state_version']=state.get('state_version',0)+1
  audience='shared_channel' if state.get('channel_id') else m['sender']
  state['last_audience']=audience
  assistant={'conversation_id':cid,'message_id':f"agent-{state['turn']}",'sender':'agent','text':response,'timestamp':m['timestamp'],'audience':audience,'channel_id':state.get('channel_id'),'turn':state['turn']}
  state.setdefault('recent_messages',[]).append(assistant)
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
   old=messages[:-keep]
   if self.model and hasattr(self.model,'compact_summary') and not state.get('model_error'):
    summary_state={k:state.get(k) for k in ('constraints','facts','active_listing','channel_consents','pending_proposal','pending_confirmations','risks','open_questions','lead_stage')}
    try:
     state['summary']=self.model.compact_summary(state.get('summary',''),old,summary_state)
     state['recent_messages']=messages[-keep:]
    except Exception:
     state['summary_status']='failed'; state['summary_error']='Rolling summary update failed; message history retained.'
   else:
    state['summary_status']='pending_model'
  metrics=getattr(self.model,'metrics',None)
  if metrics is not None: state['model_usage']=dict(metrics)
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

"""Four-node LangGraph runtime shared by Streamlit and evaluation."""
import hashlib, json, os, sqlite3, threading, time
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from typing import Any
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.sqlite import SqliteSaver
from .schemas import LeadState, MessageInput, PendingOfferCandidate, SemanticUpdate, TOOL_MODELS
from .storage import Storage
from .tools import MarketplaceTools
from .deepseek import DeepSeekAgent, load_env_file

class Runtime:
 def __init__(self,storage=None,model=None,clock=None):
  load_env_file(); self.storage=storage or Storage(os.getenv('MARKETPLACE_DB','marketplace.sqlite3'))
  self._runtime_lock=threading.RLock()
  self.tools=MarketplaceTools(self.storage,clock=clock); self.clock=clock or (lambda:datetime.now().astimezone())
  self.model=model
  if model is None and os.getenv('DEEPSEEK_API_KEY') and os.getenv('MARKETPLACE_OFFLINE')!='1': self.model=DeepSeekAgent()
  self.metadata=json.loads((Path(__file__).resolve().parents[1]/'data/metadata.json').read_text())
  g=StateGraph(LeadState)
  g.add_node('update_state',self.update_state); g.add_node('agent',self.agent); g.add_node('execute_tools',self.execute_tools); g.add_node('finalize',self.finalize)
  g.add_edge(START,'update_state'); g.add_edge('update_state','agent')
  g.add_conditional_edges('agent',lambda s:'execute_tools' if s.get('tool_request') and s.get('tool_rounds',0)<3 else 'finalize',{'execute_tools':'execute_tools','finalize':'finalize'})
  g.add_conditional_edges('execute_tools',lambda s:'finalize' if (s.get('tool_result') or {}).get('status')=='pending' else 'agent',{'agent':'agent','finalize':'finalize'})
  g.add_edge('finalize',END)
  # Keep checkpoint commits on their own connection. Semantic transactions
  # acquire the business writer lock before reading, avoiding stale snapshots.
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
 def ensure_demo_context(self,cid,source_cid):
  """Load the source transcript once as clearly labeled, non-shared demo context."""
  if source_cid not in {'c1','c2','c3'}: return self.get_state(cid)
  state=self.get_state(cid) or self._initial(cid)
  audience_map=self.metadata.get('historical_agent_audience_assumptions',{}).get(source_cid,{})
  if state.get('demo_context_source')==source_cid:
   changed=[]
   for item in state.get('recent_messages',[]):
    assumed=audience_map.get(item.get('message_id')) if item.get('audience')=='demo_history' and item.get('sender')=='agent' else None
    if assumed and item.get('fixture_audience')!=assumed:
     item['fixture_audience']=assumed; changed.append(item['message_id'])
   if changed:
    state['state_version']=state.get('state_version',0)+1
    self.graph.update_state(self.config(cid),{'recent_messages':state['recent_messages'],'state_version':state['state_version']})
    self.storage.event(cid,'STATE_UPDATE',{'reason':'demo_history_audience_backfill','message_ids':changed,'state_version':state['state_version']})
    return self.get_state(cid)
   return state
  history_path=Path(__file__).resolve().parents[1]/'data/chat_history.jsonl'
  source=[json.loads(line) for line in history_path.read_text().splitlines() if line.strip()]
  source=[item for item in source if item.get('conversation_id')==source_cid]
  if not source: return state
  if not self.graph.get_state(self.config(cid)).values:
   fixture_participants=self.metadata.get('participants',{}).get(source_cid,{})
   state['participants']={'buyer':fixture_participants.get('buyer_id',state['participants']['buyer']),
                          'seller':fixture_participants.get('seller_id',state['participants']['seller'])}
  messages=[]
  for index,item in enumerate(source,1):
   message_id=f'fixture-{source_cid}-{index}'
   message={**item,'conversation_id':cid,'message_id':message_id,
            'audience':'demo_history','channel_id':None,'fixture_source_conversation_id':source_cid}
   if item.get('sender')=='agent' and message_id in audience_map:
    message['fixture_audience']=audience_map[message_id]
   messages.append(message)
  existing=[item for item in state.get('recent_messages',[]) if item.get('audience')!='demo_history']
  state['recent_messages']=messages+existing
  state['demo_context_source']=source_cid
  config=self.config(cid)
  for item in messages:
   event_type='AGENT_ACTION' if item.get('sender')=='agent' else 'USER_MESSAGE'
   self.storage.event(cid,event_type,item)
  self.storage.event(cid,'DEMO_CONTEXT_IMPORTED',{'source_conversation_id':source_cid,'message_count':len(messages)})
  self.graph.update_state(config,state)
  return self.get_state(cid)
 def build_model_context(self,state):
  """Build a bounded view from current structured state, summary and cited raw sources."""
  message=state.get('input') or {}; participants=state.get('participants') or {}
  recent=[item for item in state.get('recent_messages',[]) if item.get('message_id')!=message.get('message_id')][-24:]
  memory_keys=('participants','lead_stage','constraints','facts','active_listing','open_questions','risks',
   'verification_requests','channel_consents','channel_preferences','pending_proposal','pending_confirmations',
   'channel_id','channel_context','booking_id','booking_status','historical_bookings','next_best_action',
   'listing_selection','last_search_presented','last_relayed_offer','offer_result','pending_offer_candidate')
  structured={key:state.get(key) for key in memory_keys if key in state}
  source_ids=set()
  def collect(value):
   if isinstance(value,dict):
    for key,item in value.items():
     if key in {'source_message_id','evidence_message_id'} and isinstance(item,str): source_ids.add(item)
     else: collect(item)
   elif isinstance(value,(list,tuple)):
    for item in value: collect(item)
  collect(structured)
  recent_ids={item.get('message_id') for item in recent if item.get('message_id')}
  recent_ids.add(message.get('message_id'))
  sources=[]
  for source_id in sorted(source_ids-recent_ids):
   raw=self.storage.message_by_id(state['conversation_id'],source_id)
   if raw:sources.append(raw)
  inventory=[{key:item.get(key) for key in ('listing_id','brand','model','year','price_vnd','location','seller_id','available','paperwork')} for item in self.tools.listings]
  context={
   'conversation_id':state['conversation_id'],
   'current_message':message,
   'trusted_actor':{'role':message.get('sender'),'participant_id':participants.get(message.get('sender')),'audience':message.get('audience'),'channel_id':message.get('channel_id'),'timestamp':message.get('timestamp')},
   'actor':message.get('sender'),
   'structured_memory':structured,
   'state':structured,
   'rolling_summary':state.get('summary',''),
   'recent_conversation':recent,
   'source_evidence':sources,
   'recent_tool_results':state.get('search_results',[]),
   'last_listings_presented':state.get('last_search_presented',state.get('last_search_results',[])),
   'available_inventory':inventory,
   'lead_fixture_listing_id':self.metadata.get('participants',{}).get(state.get('demo_context_source') or state['conversation_id'],{}).get('listing_id'),
   'valid_source_message_ids':sorted(recent_ids|source_ids),
   'semantic_update':state.get('semantic_update'),
   'semantic_status':state.get('semantic_status'),
   'tool_result_pending':bool(state.get('tool_result') and state.get('model_tool_call')),
   'memory_precedence':'Structured memory is authoritative for current values and commitments. Summary and source evidence explain history only; never restore superseded values or commitments from them.'
  }
  context['current_price_offer']=self.storage.latest_offer(state['conversation_id'])
  return context
 def _extraction_context(self,state,message):
  return self.build_model_context(state)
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
  conn=self.storage.conn
  for attempt in range(3):
   candidate=deepcopy(state)
   try:
    conn.execute('BEGIN IMMEDIATE')
    self._apply_semantic_update_mutating(candidate,update,m)
    conn.execute('COMMIT')
    return candidate
   except Exception as exc:
    if conn.in_transaction: conn.execute('ROLLBACK')
    busy=isinstance(exc,sqlite3.OperationalError) and getattr(exc,'sqlite_errorcode',None) in {sqlite3.SQLITE_BUSY,sqlite3.SQLITE_LOCKED,sqlite3.SQLITE_BUSY_SNAPSHOT}
    if not busy or attempt==2: raise
    time.sleep(0.03*(attempt+1))
 def _apply_semantic_update_mutating(self,state,update,m):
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
   if not source or source.get('message_id')!=mid or source.get('sender')!='buyer': self._clarify(state,'Mình chưa xác thực được câu nguồn hiện tại của thay đổi tiêu chí. Bạn có thể nhắc lại tiêu chí cần cập nhật không?'); continue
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
  if reference.kind not in {'none','ambiguous'} and (not ref_source or ref_source.get('message_id')!=mid or ref_source.get('sender')!=role):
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
   if not source or source.get('message_id')!=mid or source.get('sender')!=role: self._clarify(state,'Mình chưa xác thực được câu nguồn hiện tại của giá được nhắc tới. Bạn có thể gửi lại giá hoặc tin đăng không?'); continue
   if not isinstance(price.amount_vnd,int) or price.amount_vnd<=0: self._clarify(state,'Giá xe chưa rõ; bạn có thể xác nhận số tiền không?'); continue
   listing_id=price.listing_id if any(x['listing_id']==price.listing_id for x in self.tools.listings) else None
   if listing_id is None and resolved: listing_id=resolved['listing_id']
   if listing_id is None and state.get('active_listing'): listing_id=state['active_listing']['listing_id']
   value={'value':price.amount_vnd,'owner':role,'status':'reported','source_message_id':price.source_message_id,'evidence_text':price.evidence_text,'listing_id':listing_id,'subject':role,'object_scope':price.kind}
   if price.kind=='seller_ask' and role=='seller': state['facts']['seller_ask']=value
   elif price.kind=='listing_price': state['facts']['mentioned_listing_price']=value
   elif price.kind=='budget_target' and role=='buyer': state['constraints']['buyer_budget_target_vnd']=price.amount_vnd; state['facts']['buyer_budget_target']=value
   elif price.kind=='hard_cap' and role=='buyer': state['constraints']['buyer_budget_vnd']=price.amount_vnd; state['facts']['buyer_budget_cap']=value
  offer=update.offer_instruction
  if offer and role=='buyer':
   source=self._evidence_source(state,offer.source_message_id,offer.evidence_text)
   if source and source.get('message_id')==mid and source.get('sender')=='buyer':
    active_candidate=state.get('pending_offer_candidate')
    if offer.status=='withdrawn' or (active_candidate and offer.amount_vnd and offer.amount_vnd!=active_candidate['amount_vnd']):
     state['pending_offer_candidate']=None
    previous=self.storage.latest_offer(cid) if offer.status=='relay_existing' else None
    if previous:
     active=state.get('active_listing') or {}
     requested_listing=offer.listing_id or active.get('listing_id')
     if (previous and requested_listing==previous.get('listing_id')
         and active.get('listing_id')==previous.get('listing_id')
         and active.get('seller_id')==previous.get('seller_id')):
      state['offer_result']={'status':'already_relayed',**previous}
     else:
      self._clarify(state,'Mình chưa chuyển lời ở lượt này vì đề nghị trước thuộc một tin khác. Bạn xác nhận tin xe muốn nói tới nhé?')
    elif offer.status in {'authorized','relay_existing','confirm_relay'}:
     listing=resolved or next((item for item in self.tools.listings if item['listing_id']==(state.get('active_listing') or {}).get('listing_id')),None)
     direct_amount=any(price.kind=='unknown' and price.amount_vnd==offer.amount_vnd
                       and price.source_message_id==mid and price.listing_id==offer.listing_id
                       and self._evidence_source(state,price.source_message_id,price.evidence_text)
                       for price in update.price_mentions)
     candidate=state.get('pending_offer_candidate')
     last_buyer_assistant=next((item for item in reversed(state.get('recent_messages',[])[:-1])
       if item.get('sender')=='agent' and item.get('audience')=='buyer'),None)
     contextual=bool(candidate and offer.candidate_id==candidate['candidate_id']
                     and offer.question_message_id==candidate['question_message_id']
                     and offer.amount_source_message_id==candidate['source_message_id']
                     and offer.amount_vnd==candidate['amount_vnd']
                     and offer.listing_id==candidate['listing_id']
                     and last_buyer_assistant and last_buyer_assistant.get('message_id')==candidate['question_message_id']
                     and listing and listing['seller_id']==candidate['seller_id'])
     supported=direct_amount and offer.amount_source_message_id in {None,mid} or contextual
     if listing and listing['listing_id']==offer.listing_id and listing.get('available') and supported:
      self._set_listing(state,listing,offer.source_message_id)
      if offer.status=='confirm_relay':
       identity=hashlib.sha256(f"{cid}:{mid}:{listing['listing_id']}:{offer.amount_vnd}:{state.get('state_version',0)+1}".encode()).hexdigest()[:16]
       state['offer_candidate_this_turn']=PendingOfferCandidate(candidate_id=identity,version=state.get('state_version',0)+1,
        listing_id=listing['listing_id'],seller_id=listing['seller_id'],amount_vnd=offer.amount_vnd,
        source_message_id=mid,evidence_text=offer.evidence_text).model_dump(mode='json')
      else:
       state['offer_to_relay']={'listing_id':listing['listing_id'],'seller_id':listing['seller_id'],'amount_vnd':offer.amount_vnd,'source_message_id':mid}
     else: self._clarify(state,'Mình chưa xác định chắc chiếc xe hoặc mức giá bạn muốn đề nghị. Bạn cho mình biết rõ xe và giá nhé?')
  reply=update.offer_response
  if role=='seller' and reply.status!='unchanged':
   source=self._evidence_source(state,reply.source_message_id,reply.evidence_text)
   pending=self.storage.latest_offer(cid)
   active=state.get('active_listing') or {}
   valid=bool(source and source.get('message_id')==mid and source.get('sender')=='seller'
              and pending and pending.get('status') in {'awaiting_seller','seller_acknowledged'}
              and active.get('listing_id')==pending.get('listing_id')
              and active.get('seller_id')==pending.get('seller_id')
              and (reply.listing_id is None or reply.listing_id==pending.get('listing_id'))
              and (reply.status=='countered' or reply.amount_vnd is None or reply.amount_vnd==pending.get('amount_vnd')))
   if valid and reply.status=='countered':
    valid=bool(isinstance(reply.amount_vnd,int) and reply.amount_vnd>0
               and reply.amount_vnd!=pending['amount_vnd']
               and any(price.kind=='seller_ask' and price.amount_vnd==reply.amount_vnd
                       and price.source_message_id==mid and price.listing_id==pending['listing_id']
                       and self._evidence_source(state,price.source_message_id,price.evidence_text)
                       for price in update.price_mentions))
   if valid and reply.status in {'accepted','declined','countered','acknowledged'}:
    status={'accepted':'seller_accepted','declined':'seller_declined','countered':'seller_countered','acknowledged':'seller_acknowledged'}[reply.status]
    saved=self.storage.record_offer_response(pending['id'],status,mid,reply.evidence_text,
                                             reply.amount_vnd if status=='seller_countered' else None)
    if saved['updated']:
     state['offer_response_result']={'status':status,'offer':saved['offer'],'source_message_id':mid}
     self.storage.event(cid,'STATE_UPDATE',{'action':'offer_response','offer_id':pending['id'],'status':status,'source_message_id':mid,'listing_id':pending['listing_id'],'amount_vnd':pending['amount_vnd']})
  context=self._active_context(state)
  current_channel_message=self._message_matches_active_context(state,m)
  if m.get('channel_id') and not current_channel_message: state['stale_channel_message']=True
  # Preferences about intermediaries and personal-contact sharing are not
  # scoped to an active vehicle listing. Keep their evidence, but never infer
  # marketplace-chat consent from either preference.
  if not state['stale_channel_message']:
   intermediary=update.intermediary_preference
   pref_source=self._evidence_source(state,intermediary.source_message_id,intermediary.evidence_text) if intermediary.status!='unchanged' else None
   if intermediary.status!='unchanged' and pref_source and pref_source.get('message_id')==mid and pref_source.get('sender')==role:
    state.setdefault('channel_preferences',{})[role]={'status':intermediary.status,'condition':intermediary.condition,'source_message_id':intermediary.source_message_id,'evidence_text':intermediary.evidence_text}
   contact=update.personal_contact
   contact_source=self._evidence_source(state,contact.source_message_id,contact.evidence_text) if contact.status!='unchanged' else None
   if role=='buyer' and contact_source and contact_source.get('message_id')==mid and contact_source.get('sender')=='buyer':
    contact_status={'affirmative':'granted','negative':'refused','deferred':'pending','conditional':'conditional','unclear':'unclear'}[contact.status]
    state['facts']['personal_contact_consent']={'value':contact_status=='granted','owner':role,'status':contact_status,'source_message_id':contact.source_message_id,'evidence_text':contact.evidence_text,'object_scope':'personal_contact'}
  consent=update.channel_consent
  consent_source=self._evidence_source(state,consent.source_message_id,consent.evidence_text) if consent.status!='unchanged' else None
  consent_is_current=bool(consent_source and consent_source.get('message_id')==mid and consent_source.get('sender')==role and consent_source.get('channel_id')==m.get('channel_id'))
  if consent.status!='unchanged' and (state['stale_channel_message'] or not context or consent.object_scope!='marketplace_chat' or not consent_is_current):
   self._clarify(state,'Mình chưa thể xác thực consent mở chat từ tin nhắn hiện tại trong đúng listing/kênh. Bạn xác nhận lại giúp mình nhé?')
  if not state['stale_channel_message'] and context:
   if consent.object_scope=='marketplace_chat' and consent.status!='unchanged' and consent_is_current and role in {'buyer','seller'}:
    mapped={'affirmative':'granted','negative':'refused','deferred':'pending','conditional':'conditional','unclear':'unclear'}[consent.status]
    self.tools.record_consent(cid,role,mapped,consent.source_message_id,**context)
    state['channel_consent_response']={'status':mapped,'source_message_id':consent.source_message_id,**context,'evidence_text':consent.evidence_text}
    if mapped=='refused': state['lead_stage']='connection_refused'
    elif mapped!='granted': state['lead_stage']='awaiting_channel_consent'
    elif state.get('channel_id') is None: state['lead_stage']='awaiting_channel_consent'
   proposal=state.get('pending_proposal')
   change=update.proposal_change
   change_source=self._evidence_source(state,change.source_message_id,change.evidence_text) if change else None
   change_is_current=bool(change_source and change_source.get('message_id')==mid and change_source.get('sender')==role and change_source.get('channel_id')==m.get('channel_id'))
   if change and (change.time or change.place) and (not change_is_current or not current_channel_message or not self._channel_matches_context(state)):
    self._clarify(state,'Mình chưa thể cập nhật lịch từ bằng chứng cũ hoặc khác kênh. Bạn gửi lại giờ và địa điểm muốn đổi nhé?')
   if proposal and change and change_is_current and current_channel_message and self._channel_matches_context(state) and (change.time or change.place):
    next_time=change.time or proposal['time']; next_place=change.place or proposal['place']
    if next_time!=proposal['time'] or next_place!=proposal['place']:
     changed=self.tools.set_proposal(cid,proposal['listing_id'],next_time,next_place,change.source_message_id)
     state['pending_proposal']=changed; state['pending_confirmations']={}; state['proposal_updated_this_turn']=True; state['lead_stage']='viewing_proposed'
     state['confirmation_response']={'status':'proposal_changed','source_message_id':change.source_message_id,'proposal_id':changed['proposal_id'],'evidence_text':change.evidence_text}
   confirmation=update.viewing_confirmation
   confirm_source=self._evidence_source(state,confirmation.source_message_id,confirmation.evidence_text) if confirmation.status!='unchanged' else None
   current=state.get('pending_proposal')
   confirmation_is_current=bool(confirm_source and confirm_source.get('message_id')==mid and confirm_source.get('sender')==role and confirm_source.get('channel_id')==m.get('channel_id'))
   confirmation_is_valid=bool(current and confirmation.object_scope=='viewing_proposal' and confirmation_is_current and confirmation.proposal_id==current['proposal_id'] and current_channel_message and self._channel_matches_context(state))
   if confirmation.status!='unchanged' and not confirmation_is_valid:
    self._clarify(state,'Mình chưa thể xác thực xác nhận lịch từ tin nhắn hiện tại cho đúng phiên bản đề xuất. Bạn xác nhận lại lịch đang hiển thị nhé?')
   elif current and confirmation_is_valid and role in {'buyer','seller'}:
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
   state['pending_proposal']=self.tools.current_proposal(cid)
   state['channel_consents']=self.tools.consent_state(cid,**context)
  for risk in update.risk_updates:
   source=self._evidence_source(state,risk.source_message_id,risk.evidence_text)
   if not source or source.get('message_id')!=mid or source.get('sender')!=role: self._clarify(state,'Mình chưa xác thực được nguồn hiện tại của thông tin giấy tờ/tình trạng xe. Bạn gửi lại chi tiết được không?'); continue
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
   if not source or source.get('message_id')!=mid or source.get('sender')!=role: self._clarify(state,'Mình chưa xác thực được yêu cầu kiểm tra từ tin nhắn hiện tại. Bạn nhắc lại điều cần kiểm tra được không?'); continue
   listing_id=request.listing_id if any(item['listing_id']==request.listing_id for item in self.tools.listings) else None
   if not listing_id and request.model_signal:
    matches=[item for item in self.tools.listings if item['model'].casefold()==request.model_signal.casefold() and (request.year_signal is None or item['year']==request.year_signal)]
    listing_id=matches[0]['listing_id'] if len(matches)==1 else None
   if not listing_id: listing_id=(state.get('active_listing') or {}).get('listing_id')
   entry={'topic':request.topic,'listing_id':listing_id,'source_message_id':request.source_message_id,'evidence_text':request.evidence_text,'status':'pending'}
   state.setdefault('verification_requests',[])
   if not any(item.get('topic')==entry['topic'] and item.get('listing_id')==entry['listing_id'] and item.get('status')=='pending' for item in state['verification_requests']):
    state['verification_requests'].append(entry)
  self.storage.event(cid,'STATE_UPDATE',{'message_id':mid,'semantic_status':'applied','semantic_update':state.get('semantic_update'),'constraints':state.get('constraints'),'active_listing':state.get('active_listing'),'risks':state.get('risks'),'pending_proposal':state.get('pending_proposal'),'pending_confirmations':state.get('pending_confirmations')})
 def _set_listing(self,state,item,source_id):
  previous=state.get('active_listing') or {}; previous_id=previous.get('listing_id')
  participants=state.setdefault('participants',{})
  buyer_id=participants.get('buyer')
  changed=previous_id is not None and (previous_id!=item['listing_id'] or previous.get('seller_id')!=item['seller_id'])
  if changed:
   state['pending_offer_candidate']=None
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
  m=state['input']; cid=m['conversation_id']; mid=m['message_id']
  for key,default in (('constraints',{}),('facts',{}),('risks',[]),('open_questions',[]),('channel_consents',{}),('channel_preferences',{})):
   state.setdefault(key,default)
  state['tool_request']=None; state['tool_result']=None; state['tool_rounds']=0; state['model_error']=None; state['storage_error']=None
  state['next_best_action']=None; state['last_action']=None; state['stale_channel_message']=False
  state['proposal_updated_this_turn']=False; state['channel_consent_response']=None; state['confirmation_response']=None
  state['offer_result']=None; state['offer_to_relay']=None; state['offer_response_result']=None; state['offer_candidate_this_turn']=None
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
    state=self._apply_semantic_update(state,update,m)
    if state.get('offer_to_relay'):
     try:
      offer=self.storage.relay_offer(cid,**state['offer_to_relay'])
     except Exception:
      offer=self.storage.latest_offer(cid)
      pending=state['offer_to_relay']
      if not offer or offer['listing_id']!=pending['listing_id'] or offer['amount_vnd']!=pending['amount_vnd']:
       offer=None
     if offer:
      state['offer_result']={**offer,'status':'relayed'}
      state['last_relayed_offer']=offer
      outbound={'conversation_id':cid,'message_id':f"offer-{offer['id']}",'sender':'agent',
                'text':f"Người mua đề nghị {offer['amount_vnd']/1_000_000:g} triệu ₫ cho xe {offer['listing_id']}. Đây là đề nghị của người mua, chưa phải giá đã chốt. Bạn thấy mức này thế nào?",
                'timestamp':m['timestamp'],'audience':'seller','channel_id':None,'source_message_id':offer['source_message_id']}
      if not any(item.get('message_id')==outbound['message_id'] for item in state.setdefault('offer_messages',[])):
       state['offer_messages'].append(outbound)
       self.storage.event(cid,'AGENT_ACTION',outbound)
      self.storage.event(cid,'STATE_UPDATE',{'offer_id':offer['id'],'listing_id':offer['listing_id'],'source_message_id':offer['source_message_id'],'action':'relay_offer'})
     else:
      state['offer_result']={'status':'failed',**state['offer_to_relay']}
      self.storage.event(cid,'AGENT_ACTION',{'action':'relay_offer_failed','message_id':mid,'listing_id':state['offer_to_relay']['listing_id']})
    if state.get('offer_response_result'):
     reply=state['offer_response_result']; counter=reply['offer']; status=reply['status']
     if status=='seller_countered':
      message=f"Người bán xe {counter['listing_id']} chưa đồng ý mức {counter['amount_vnd']/1_000_000:g} triệu ₫ và đề nghị {counter['counter_amount_vnd']/1_000_000:g} triệu ₫. Đây là mức người bán đưa ra; bạn chưa xác nhận mua ở giá này."
     elif status=='seller_accepted':
      message=f"Người bán xe {counter['listing_id']} đồng ý mức bạn đề nghị {counter['amount_vnd']/1_000_000:g} triệu ₫. Việc mua bán và lịch xem xe chưa được xác nhận."
     elif status=='seller_declined':
      message=f"Người bán xe {counter['listing_id']} không đồng ý mức bạn đề nghị {counter['amount_vnd']/1_000_000:g} triệu ₫."
     else:
      message=f"Người bán xe {counter['listing_id']} đã nhận đề nghị {counter['amount_vnd']/1_000_000:g} triệu ₫, chưa quyết định đồng ý hay từ chối."
     outbound={'conversation_id':cid,'message_id':f"offer-response-{counter['id']}-{status}",'sender':'agent',
               'text':message,'timestamp':m['timestamp'],'audience':'buyer','channel_id':None,'source_message_id':mid}
     if not any(item.get('message_id')==outbound['message_id'] for item in state.setdefault('offer_messages',[])):
      state['offer_messages'].append(outbound)
      self.storage.event(cid,'AGENT_ACTION',outbound)
    state['model_status']='ready'; state['model_error']=None
    metrics=getattr(self.model,'metrics',None)
    if metrics is not None: state['model_usage']=dict(metrics)
   except sqlite3.Error as exc:
    state['semantic_update']=None; state['semantic_status']='storage_failed'; state['semantic_error']='Local semantic transaction failed and was rolled back'
    state['model_status']='storage_failed'; state['model_error']=None; state['storage_error']=f'{type(exc).__name__}: local database write failed'
    self.storage.event(cid,'STORAGE_ERROR',{'stage':'update_state','kind':type(exc).__name__,'message_id':mid})
   except Exception as exc:
    state['semantic_update']=None; state['semantic_status']='failed'; state['semantic_error']='Structured semantic update failed and was rolled back'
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
  if state.get('storage_error'):
   state['tool_request']=None
   state['last_response']='Mình chưa lưu dữ liệu xử lý của lượt này. Tin nhắn gốc đã được giữ lại; vui lòng thử lại.'
   state['next_best_action']={'type':'storage_failed','reason':'Local database transaction failed','evidence':[state['input']['message_id']]}
   return state
  if state.get('offer_candidate_this_turn'):
   candidate=state['offer_candidate_this_turn']; state['tool_request']=None
   state['last_response']=f"Bạn có muốn mình chuyển đề nghị {candidate['amount_vnd']/1_000_000:g} triệu cho người bán xe {candidate['listing_id']} không?"
   state['next_best_action']={'type':'confirm_offer_relay','reason':'Chờ người mua cho phép chuyển đề nghị giá cụ thể','evidence':[candidate['source_message_id']]}
   return state
  if state.get('offer_response_result'):
   saved=state['offer_response_result']; offer=saved['offer']; state['tool_request']=None
   if saved['status']=='seller_accepted':
    state['last_response']=f"Mình ghi nhận người bán đồng ý mức {offer['amount_vnd']/1_000_000:g} triệu cho xe {offer['listing_id']}. Hai bên đã thống nhất giá; nếu muốn, mình có thể hỗ trợ kết nối chat hoặc hẹn xem xe."
    action='seller_accepted_offer'; reason='Người bán đồng ý đề nghị giá đang chờ'
   elif saved['status']=='seller_declined':
    state['last_response']=f"Mình ghi nhận người bán chưa đồng ý mức {offer['amount_vnd']/1_000_000:g} triệu cho xe {offer['listing_id']}. Bạn muốn hỏi mức phù hợp với họ hay xem lựa chọn khác?"
    action='seller_declined_offer'; reason='Người bán từ chối đề nghị giá đang chờ'
   elif saved['status']=='seller_countered':
    state['last_response']=f"Mình đã chuyển mức {offer['counter_amount_vnd']/1_000_000:g} triệu bạn đề nghị cho người mua xe {offer['listing_id']}. Giờ chờ người mua phản hồi; họ chưa đồng ý giá này."
    action='seller_counteroffer'; reason='Người bán đưa mức giá khác và đã chuyển cho người mua'
   else:
    state['last_response']='Mình ghi nhận người bán đã nhận đề nghị. Mức giá vẫn đang chờ xác nhận rõ ràng.'
    action='seller_acknowledged_offer'; reason='Người bán xác nhận đã nhận đề nghị'
   state['next_best_action']={'type':action,'reason':reason,'evidence':[saved['source_message_id']]}
   return state
  if state.get('offer_result'):
   offer=state['offer_result']
   state['tool_request']=None
   if offer['status']=='failed':
    state['last_response']='Mình đã ghi nhận đề nghị, nhưng chưa chuyển được cho người bán trong bản demo. Bạn có thể thử lại sau.'
    state['next_best_action']={'type':'relay_offer_failed','reason':'Không ghi được đề nghị vào kho nội bộ','evidence':[state['input']['message_id']]}
   else:
    state['last_response']=f"Mình đã chuyển đề nghị {offer['amount_vnd']/1_000_000:g} triệu cho người bán xe {offer['listing_id']} trong bản demo. Giờ chờ người bán phản hồi; mức này chưa phải giá đã chốt."
    state['next_best_action']={'type':'relay_offer' if offer['status']=='relayed' else 'await_seller_reply',
                               'reason':'Đề nghị của người mua đã được chuyển một lần đến người bán trong demo',
                               'evidence':[offer['source_message_id']]}
   return state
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
   state['_model_context']=self.build_model_context(state)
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
  finally:
   state.pop('_model_context',None)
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
  provider_call=state.get('model_tool_call') or {}
  self.storage.event(cid,'TOOL_CALL',{'tool':name,'args':args,'provider_call_id':provider_call.get('id'),'provider_arguments':provider_call.get('arguments'),'turn':state.get('turn',0)})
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
    consents=self.tools.consent_state(cid,**context)
    missing=[participant for participant in ('buyer','seller') if consents.get(participant,{}).get('status')!='granted']
    if missing:
     names={'buyer':'người mua','seller':'người bán'}
     missing_names=', '.join(names[participant] for participant in missing)
     result={'status':'awaiting_consent','missing_participants':missing,'missing_participant_labels':missing_names}
     state['tool_result']={'tool':name,'status':'pending','result':result}
     state['next_best_action']={'type':f'awaiting_{missing[0]}_consent','reason':f'Chờ sự đồng ý mở chat của {missing_names}','evidence':[mid]}
     state['last_action']=state['next_best_action']
     self.storage.event(cid,'TOOL_RESULT',state['tool_result'])
     return state
    result=self.tools.create_chat_bridge(state['participants']['buyer'],active['seller_id'],listing_id,cid)
    state['channel_id']=result['channel_id']; state['channel_context']=context.copy(); state['lead_stage']='connected'; state['last_audience']='shared_channel'
   elif name=='book_appointment':
    listing_id=args['listing_id']; active=state.get('active_listing') or {}
    if active.get('listing_id')!=listing_id: raise ValueError('Viewing listing must be the active selected listing')
    channel=state.get('channel_id'); bridge=self.tools.bridge(channel) if channel else None; context=self._active_context(state)
    proposal=self.tools.set_proposal(cid,listing_id,args['time'],args['place'],mid)
    state['pending_proposal']=proposal; state['pending_confirmations']=self._confirmation_state(cid)
    if not bridge or not context or any(bridge[k]!=context[k] for k in context):
     consents=self.tools.consent_state(cid,**context) if context else {}
     missing=[participant for participant in ('buyer','seller') if consents.get(participant,{}).get('status')!='granted']
     if missing:
      state['booking_status']='pending_channel_consent'; state['lead_stage']='awaiting_channel_consent'
      state['tool_result']={'tool':name,'status':'pending','result':{'status':'awaiting_channel_consent','missing_participants':missing,'proposal_id':proposal['proposal_id']}}
      state['next_best_action']={'type':f'awaiting_{missing[0]}_channel_consent','reason':'Đã giữ đề xuất xem xe; cần consent mở kênh hiện hành','evidence':[mid]}
      state['last_action']=state['next_best_action']
      self.storage.event(cid,'TOOL_RESULT',state['tool_result'])
      return state
     bridge_result=self.tools.create_chat_bridge(state['participants']['buyer'],active['seller_id'],listing_id,cid)
     channel=bridge_result['channel_id']; state['channel_id']=channel; state['channel_context']=context.copy()
    state['lead_stage']='viewing_proposed'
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
   # A reconciled action and a failed action each produce one logical result.
   if reconciled:
    self.storage.event(cid, 'TOOL_RESULT', state['tool_result'])
   else:
    error = str(exc)
    state['tool_result'] = {'tool': name, 'status': 'failed', 'safe_error': error}
    if name == 'book_appointment':
     state['booking_status'] = 'failed'
    self.storage.event(cid, 'TOOL_RESULT', state['tool_result'])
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
  elif tr.get('status')=='pending' and tr.get('tool')=='create_chat_bridge':
   names=tr.get('result',{}).get('missing_participant_labels','người tham gia còn lại')
   response=f"Mình đã ghi nhận sự đồng ý của bạn. Kênh chat sẽ chờ {names} đồng ý trước khi được mở."
   state['last_response']=response
  elif tr.get('status')=='pending' and tr.get('tool')=='book_appointment' and (tr.get('result') or {}).get('status')=='awaiting_channel_consent':
   missing=(tr.get('result') or {}).get('missing_participants',[])
   proposal=state.get('pending_proposal') or {}
   when=proposal.get('time',''); place=proposal.get('place',''); listing=proposal.get('listing_id','xe này')
   if 'buyer' in missing:
    response=f"Mình đã lưu đề xuất xem {listing} lúc {when} tại {place}. Để trao đổi lịch với người bán, cần mở kênh chat trực tiếp cho tin xe này. Bạn đồng ý mở chat chứ?"
   else:
    response=f"Mình đã lưu đề xuất xem {listing} lúc {when} tại {place}. Kênh chat đang chờ người bán đồng ý mở; lịch chưa được gửi hoặc xác nhận."
   state['last_response']=response
  candidate=state.pop('offer_candidate_this_turn',None)
  if state.get('offer_result') and state['offer_result'].get('status') in {'relayed','already_relayed'}:
   state['pending_offer_candidate']=None
  state['turn']=state.get('turn',0)+1; state['state_version']=state.get('state_version',0)+1
  audience='shared_channel' if state.get('channel_id') else m['sender']
  state['last_audience']=audience
  assistant={'conversation_id':cid,'message_id':f"agent-{state['turn']}",'sender':'agent','text':response,'timestamp':m['timestamp'],'audience':audience,'channel_id':state.get('channel_id'),'turn':state['turn']}
  if candidate:
   candidate['question_message_id']=assistant['message_id']
   state['pending_offer_candidate']=PendingOfferCandidate.model_validate(candidate).model_dump(mode='json')
  state.setdefault('recent_messages',[]).append(assistant)
  tool_type=tr.get('tool','respond'); result=tr.get('result')
  result_status=result.get('status') if isinstance(result,dict) else tr.get('status')
  if tr.get('status')=='failed': tool_type='tool_failure'
  elif tool_type=='book_appointment' and result_status=='awaiting_confirmations': tool_type='propose_viewing'
  action=state.get('last_action') or state.get('next_best_action') or {'type':tool_type,'reason':tr.get('safe_error') or result_status or 'Respond to latest message','evidence':[m['message_id']]}
  state['last_action']=action; state['next_best_action']=action
  self.storage.event(cid,'AGENT_ACTION',{'message_id':assistant['message_id'],'turn':state['turn'],'state_version':state['state_version'],'action':action,'text':response,'audience':audience,'channel_id':state.get('channel_id')})
  self.storage.event(cid,'STATE_UPDATE',{'turn':state['turn'],'state_version':state['state_version'],'lead_stage':state.get('lead_stage'),'active_listing':state.get('active_listing')})
  messages=state['recent_messages']; window=int(os.getenv('MEMORY_RECENT_WINDOW','10'))
  keep=max(2,window//2)
  if len(messages)>window:
   old=messages[:-keep]
   if self.model and hasattr(self.model,'compact_summary') and not state.get('model_error'):
    summary_state={k:state.get(k) for k in ('participants','constraints','facts','active_listing','listing_selection','channel_consents','channel_preferences','pending_proposal','pending_confirmations','risks','verification_requests','open_questions','lead_stage','next_best_action','previous_channels','historical_bookings','booking_status')}
    try:
     state['summary']=self.model.compact_summary(state.get('summary',''),old,summary_state)
     state['recent_messages']=messages[-keep:]
     state['summary_status']='ready'; state['summary_error']=None
    except Exception:
     state['summary_status']='failed'; state['summary_error']='Rolling summary update failed; message history retained for retry.'
     self.storage.event(cid,'MODEL_ERROR',{'stage':'summary','kind':'summary_compaction_failed','turn':state['turn']})
   else:
    state['summary_status']='pending_model'; state['summary_error']=None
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
  with self._runtime_lock:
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

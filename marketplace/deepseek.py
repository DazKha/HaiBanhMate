"""DeepSeek tool-calling adapter. The backend remains authoritative for all actions."""
import json, os, re
from openai import OpenAI
from .schemas import tool_definitions

PROMPT_VERSION='marketplace-agent-v2'

FUNCTIONS=tool_definitions()


SYSTEM='''You are a careful two-sided motorbike marketplace assistant. Reply in Vietnamese unless the user uses another language. Ask focused questions when missing facts change the next action. Use tools when appropriate. Make no more than one tool call in a response. Do not invent consent, confirmations, availability, review outcomes or completed actions. Channel consent is captured separately from participant messages; booking confirmation is scoped to the exact current proposal. Never treat a tool request as success: wait for its result. Do not relax hard buyer budget or constraints. Distinguish budget target, hard cap, seller ask and a mentioned listing price. Buyer and seller statements are reported, not verified. Keep audience and channel visibility correct. A buyer's selected listing is only current after explicit selection or a listing-detail result. A paperwork handoff stays pending until resolved. Summarize search result trade-offs and preserve the user's choices.'''
class DeepSeekAgent:
 def __init__(self,model=None,api_key=None,client=None):
  self.model=model or os.getenv('DEEPSEEK_MODEL','deepseek-flash'); key=api_key or os.getenv('DEEPSEEK_API_KEY')
  if client is None and not key: raise ValueError('DEEPSEEK_API_KEY is not configured')
  self.client=client or OpenAI(api_key=key,base_url='https://api.deepseek.com',timeout=20.0,max_retries=0)
 def __call__(self,state):
  m=state['input']; context={k:state.get(k) for k in ('constraints','facts','active_listing','risks','open_questions','channel_consents','channel_preferences','pending_proposal','pending_confirmations','lead_stage','summary','last_search_results','tool_result')}
  msgs=[{'role':'system','content':SYSTEM},{'role':'system','content':'Current lead state: '+json.dumps(context,ensure_ascii=False,default=str)}]
  msgs.extend({'role':'assistant' if x.get('sender')=='agent' else 'user','content':f"[{x.get('sender')}] {x.get('text','')}"} for x in state.get('recent_messages',[])[-16:])
  if not state.get('recent_messages') or state['recent_messages'][-1].get('message_id')!=m['message_id']: msgs.append({'role':'user','content':f"[{m['sender']}] {m['text']}"})
  if state.get('tool_result') and state.get('model_tool_call'):
   call=state['model_tool_call']
   msgs.extend([{'role':'assistant','tool_calls':[{'id':call['id'],'type':'function','function':{'name':call['name'],'arguments':json.dumps(call['arguments'],ensure_ascii=False)}}]}, {'role':'tool','tool_call_id':call['id'],'content':json.dumps(state['tool_result'],ensure_ascii=False,default=str)}])
  choice_mode='none' if state.get('tool_result') else 'auto'
  response=self.client.chat.completions.create(model=self.model,messages=msgs,tools=FUNCTIONS,tool_choice=choice_mode,parallel_tool_calls=False,temperature=.2,max_tokens=800,extra_body={'thinking':{'type':'disabled'}})
  msg=response.choices[0].message; name=args=None
  if msg.tool_calls:
   if len(msg.tool_calls)>1: raise ValueError('Only one tool call is accepted per model round')
   call=msg.tool_calls[0]; name=call.function.name; args=json.loads(call.function.arguments); call_id=getattr(call,'id',None) or f"call-{state.get('turn',0)}"; state['model_tool_call_id']=call_id; state['model_tool_call']={'id':call_id,'name':name,'arguments':args}
  elif not state.get('tool_result') and msg.content:
   match=re.search(r'<tool_call>\s*(search_listings|get_listing_detail|create_chat_bridge|book_appointment|log_event)(\{.*?\})\s*</tool_call>',msg.content,re.S)
   if match:
    name=match.group(1); args=json.loads(match.group(2)); state['model_tool_call']={'id':f"inline-{state.get('turn',0)}",'name':name,'arguments':args}
  if name:
   if name=='search_listings':
    if 'brand' not in args and 'brands' in args: args['brand']=args.pop('brands')
    if 'price_range' not in args and 'max_price_vnd' in args: args['price_range']=[0,int(args.pop('max_price_vnd'))]
   if name not in {x['function']['name'] for x in FUNCTIONS}: raise ValueError('Unsupported model tool')
   state['tool_request']={'name':name,'args':args}; state['last_response']='Mình đang kiểm tra thông tin phù hợp.'
  else:
   state['last_response']=msg.content or 'Bạn có thể chia sẻ thêm một tiêu chí để mình hỗ trợ?'; state['tool_request']=None
  return state

def load_env_file(path='.env'):
 try: lines=open(path,encoding='utf-8').read().splitlines()
 except FileNotFoundError: return
 for line in lines:
  line=line.strip()
  if not line or line.startswith('#') or '=' not in line: continue
  key,value=line.split('=',1); key=key.strip(); value=value.strip().strip('"').strip("'")
  if key and key not in os.environ: os.environ[key]=value

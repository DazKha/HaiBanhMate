"""DeepSeek Chat Completions adapter using the OpenAI-compatible API."""
import json, os, re
from openai import OpenAI

FUNCTIONS=[
 {'type':'function','function':{'name':'search_listings','description':'Search available motorbike listings. Keep the buyer hard budget and known requirements unchanged.', 'parameters':{'type':'object','properties':{'brand':{'type':'array','items':{'type':'string'}},'model':{'type':'string'},'year_range':{'type':'array','items':{'type':'integer'},'minItems':2,'maxItems':2},'price_range':{'type':'array','items':{'type':'integer'},'minItems':2,'maxItems':2},'location':{'type':'string'},'keywords':{'type':'array','items':{'type':'string'}}},'additionalProperties':False}}},
 {'type':'function','function':{'name':'get_listing_detail','description':'Get the seeded listing details. Treat reported facts as unverified.', 'parameters':{'type':'object','properties':{'listing_id':{'type':'string'}},'required':['listing_id'],'additionalProperties':False}}},
 {'type':'function','function':{'name':'log_event','description':'Record an issue or handoff for local review. Include concise evidence.', 'parameters':{'type':'object','properties':{'conversation_id':{'type':'string'},'event':{'type':'object'}},'required':['conversation_id','event'],'additionalProperties':False}}}
]

SYSTEM='''You are a careful motorbike marketplace assistant. Speak Vietnamese unless the user uses another language. You help buyers find suitable bikes and ask focused questions. Preserve hard constraints; never relax them silently. Buyer budgets and seller asks are separate. Listing attributes and seller statements must be described with their evidence status; unknown means unknown. Do not claim a bridge or appointment exists unless the backend tool result says so. Never share phone numbers or personal data. Do not invent consent, tool results, staff review or verification. A paperwork issue requires a local HANDOFF event and must not be represented as resolved. Use search_listings when constraints permit a useful search; use get_listing_detail for a specific listing. Explain results and trade-offs briefly. Tool calls are requests and are subject to backend checks.'''

class DeepSeekAgent:
    def __init__(self, model=None, api_key=None, client=None):
        self.model=model or os.getenv('DEEPSEEK_MODEL','deepseek-flash')
        key=api_key or os.getenv('DEEPSEEK_API_KEY')
        if client is None and not key: raise ValueError('DEEPSEEK_API_KEY is not configured')
        self.client=client or OpenAI(api_key=key,base_url='https://api.deepseek.com',timeout=20.0,max_retries=0)
    def __call__(self,state):
        m=state['input']
        context={'constraints':state.get('constraints',{}),'facts':state.get('facts',{}),'active_listing':state.get('active_listing'),'risks':state.get('risks',[]),'open_questions':state.get('open_questions',[]),'summary':state.get('summary',''),'tool_result':state.get('tool_result')}
        messages=[{'role':'system','content':SYSTEM},{'role':'system','content':'Current lead state JSON: '+json.dumps(context,ensure_ascii=False,default=str)}]
        messages.extend({'role':'assistant' if x['sender']=='agent' else 'user','content':f"[{x['sender']}] {x['text']}"} for x in state.get('recent_messages',[])[-12:])
        if not state.get('recent_messages') or state['recent_messages'][-1].get('message_id')!=m['message_id']:
            messages.append({'role':'user','content':f"[{m['sender']}] {m['text']}"})
        tool_choice='none' if state.get('tool_result') else 'auto'
        response=self.client.chat.completions.create(model=self.model,messages=messages,tools=FUNCTIONS,tool_choice=tool_choice,temperature=0.2,max_tokens=800,extra_body={'thinking':{'type':'disabled'}})
        choice=response.choices[0].message
        name=None; args=None
        if choice.tool_calls:
            call=choice.tool_calls[0]
            name=call.function.name; args=json.loads(call.function.arguments)
            state['model_tool_call_id']=getattr(call,'id',None)
        elif not state.get('tool_result') and choice.content:
            match=re.search(r'<tool_call>\s*(search_listings|get_listing_detail|log_event)(\{.*?\})\s*</tool_call>',choice.content,re.S)
            if match:
                name=match.group(1); args=json.loads(match.group(2))
        if name:
            if name not in {'search_listings','get_listing_detail','log_event'}: raise ValueError('Unsupported model tool')
            if name=='search_listings':
                if 'brand' not in args and 'brands' in args: args['brand']=args.pop('brands')
                if 'price_range' not in args and 'max_price_vnd' in args: args['price_range']=[0,int(args.pop('max_price_vnd'))]
            state['tool_request']={'name':name,'args':args}
            state['last_response']='Mình đang kiểm tra thông tin phù hợp.'
        else:
            state['last_response']=choice.content or 'Bạn có thể chia sẻ thêm một tiêu chí để mình hỗ trợ?'
            state['tool_request']=None
        return state

def load_env_file(path='.env'):
    """Load simple KEY=value entries without overwriting shell-provided variables."""
    try: lines=open(path,encoding='utf-8').read().splitlines()
    except FileNotFoundError: return
    for line in lines:
        line=line.strip()
        if not line or line.startswith('#') or '=' not in line: continue
        key,value=line.split('=',1); key=key.strip(); value=value.strip().strip('"').strip("'")
        if key and key not in os.environ: os.environ[key]=value

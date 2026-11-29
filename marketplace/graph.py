import os, re
from typing import TypedDict
from langgraph.graph import StateGraph, START, END
from .schemas import LeadState, MessageInput
from .storage import Storage
from .tools import MarketplaceTools
from .deepseek import DeepSeekAgent, load_env_file

class Runtime:
    def __init__(self, storage=None, model=None):
        load_env_file()
        self.storage=storage or Storage(os.getenv('MARKETPLACE_DB','marketplace.sqlite3'))
        self.tools=MarketplaceTools(self.storage)
        self.model=model
        if self.model is None and os.getenv('DEEPSEEK_API_KEY') and os.getenv('MARKETPLACE_OFFLINE') != '1':
            self.model=DeepSeekAgent()
        g=StateGraph(LeadState)
        g.add_node('update_state',self.update_state); g.add_node('agent',self.agent)
        g.add_node('execute_tools',self.execute_tools); g.add_node('finalize',self.finalize)
        g.add_edge(START,'update_state'); g.add_edge('update_state','agent')
        g.add_conditional_edges('agent',lambda s:'execute_tools' if s.get('tool_request') else 'finalize',{'execute_tools':'execute_tools','finalize':'finalize'})
        g.add_edge('execute_tools','agent'); g.add_edge('finalize',END)
        self.graph=g.compile()
    def update_state(self,state):
        m=state['input']; text=m['text']; sender=m['sender']; cid=m['conversation_id']
        state['tool_result']=None
        state.setdefault('constraints',{}); state.setdefault('facts',{}); state.setdefault('risks',[]); state.setdefault('open_questions',[])
        if sender=='buyer':
            amounts=re.findall(r'(\d+)\s*(?:tr|triệu)',text.lower())
            if amounts:
                val=int(amounts[-1])*1_000_000
                state['constraints']['buyer_budget_vnd']=val
                state['facts']['buyer_budget']={'value':val,'source_message_id':m['message_id'],'status':'reported'}
            if 'honda' in text.lower() or 'yamaha' in text.lower(): state['constraints']['brands']=[x for x in ('Honda','Yamaha') if x.lower() in text.lower()]
            years=re.findall(r'(?:đời |từ năm |năm )(20\d\d)',text.lower())
            if years: state['constraints']['min_year']=int(years[-1])
            if 'ngại' in text.lower() or 'giấy tờ' in text.lower(): state['open_questions']=['Buyer paperwork requirements and urgency']
        if sender=='seller':
            amounts=re.findall(r'(\d+)\s*(?:tr|triệu)',text.lower())
            if amounts:
                val=int(amounts[-1])*1_000_000
                state['facts']['seller_ask']={'value':val,'source_message_id':m['message_id'],'status':'reported'}
                state['active_listing']={'listing_id':'AB21','ask_vnd':val,'seller_id':'seller-c1'}
        if sender=='seller' and ('giấy tờ' in text.lower() or 'rút hồ sơ' in text.lower()):
            state['risks'].append({'type':'paperwork_review','evidence_message_id':m['message_id'],'status':'pending_review'})
        state.setdefault('recent_messages',[]).append(m)
        self.storage.event(cid,'USER_MESSAGE',m)
        return state
    def agent(self,state):
        m=state['input']; text=m['text']; sender=m['sender']; cid=m['conversation_id']
        if state.get('tool_result') and not self.model:
            result=state['tool_result']['result']
            state['last_response']=(f"Mình tìm thấy {len(result)} lựa chọn phù hợp. Bạn có thể xem danh sách bên dưới." if state['tool_result']['tool']=='search_listings' else 'Mình đã kiểm tra thông tin tin đăng.')
            return state
        if self.model:
            try: return self.model(state)
            except Exception as e:
                kind=type(e).__name__
                if kind=='AuthenticationError': state['model_error']='AuthenticationError: invalid DeepSeek credentials (HTTP 401)'
                elif kind=='RateLimitError': state['model_error']='RateLimitError: DeepSeek rate limit reached'
                elif kind=='APITimeoutError': state['model_error']='APITimeoutError: DeepSeek request timed out'
                else: state['model_error']=f'{kind}: model request failed'
                state['tool_request']=None
        if sender=='buyer' and state.get('constraints',{}).get('buyer_budget_vnd'):
            q={'price_range':[0,state['constraints']['buyer_budget_vnd']]}
            if state['constraints'].get('brands'): q['brand']=state['constraints']['brands']
            if state['constraints'].get('min_year'): q['year_range']=[state['constraints']['min_year'],2035]
            state['tool_request']={'name':'search_listings','args':q}
            state['last_response']='Mình sẽ tìm các xe phù hợp với ngân sách và tiêu chí bạn vừa nêu.'
        elif 'giấy tờ' in text.lower() or 'rủi ro' in text.lower():
            state['last_response']='Thông tin hiện tại do người bán cung cấp và cần được kiểm tra. Mình đã ghi nhận yêu cầu rà soát trước khi đặt lịch; bạn cần sang tên ngay hay có thể chờ?'
            state['next_best_action']='handoff_paperwork_review'
            self.storage.event(cid,'HANDOFF',{'issue':'paperwork','evidence':state.get('risks',[])})
        elif 'điện thoại' in text.lower() or 'số điện thoại' in text.lower():
            state['last_response']='Mình có thể hỗ trợ mở chat trực tiếp trên nền tảng nếu cả hai đồng ý. Mình sẽ không chia sẻ số điện thoại khi chưa có sự đồng ý của chủ số.'
        else: state['last_response']='Mình đã ghi nhận thông tin. Bạn muốn ưu tiên tiêu chí nào để mình hỗ trợ bước tiếp theo?'
        state.pop('tool_request',None) if state.get('last_response') and state.get('next_best_action') else None
        return state
    def execute_tools(self,state):
        req=state['tool_request']; state['tool_request']=None; name=req['name']; args=req['args']; cid=state['input']['conversation_id']
        self.storage.event(cid,'TOOL_CALL',req)
        if name=='search_listings':
            budget=state.get('constraints',{}).get('buyer_budget_vnd')
            price=args.get('price_range')
            if budget and (not price or price[1] > budget): raise ValueError('Search request exceeds reported hard buyer budget')
            result=self.tools.search_listings(args)
        elif name=='get_listing_detail': result=self.tools.get_listing_detail(args['listing_id'])
        elif name=='log_event': result=self.tools.log_event(args.get('conversation_id',cid),args['event'])
        else: raise ValueError('Unsupported model tool')
        state['tool_result']={'tool':name,'result':result}
        if name=='search_listings': state['search_results']=result
        self.storage.event(cid,'TOOL_RESULT',{'tool':name,'result':result})
        return state
    def finalize(self,state):
        state['turn']=state.get('turn',0)+1
        messages=state.get('recent_messages',[])
        if len(messages)>10:
            state['summary']='Earlier context: '+' | '.join(f"{x['sender']}: {x['text']}" for x in messages[:-5])[-1200:]
            state['recent_messages']=messages[-5:]
        self.storage.save_state(state['input']['conversation_id'],{k:v for k,v in state.items() if k!='input'})
        state['events']=self.storage.events(state['input']['conversation_id'])
        return state
    def invoke(self,message):
        m=MessageInput.model_validate(message).model_dump(mode='json')
        cid=m['conversation_id']; old=self.storage.load_state(cid) or {'conversation_id':cid,'lead_stage':'searching','participants':{'buyer':'buyer-'+cid,'seller':'seller-'+cid},'turn':0}
        old['input']=m
        return self.graph.invoke(old,config={'configurable':{'thread_id':cid},'recursion_limit':12})

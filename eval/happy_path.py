"""Deterministic full chat-to-booking smoke path using Runtime.invoke."""
import json, os, sys, tempfile
from datetime import datetime, timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT)); os.environ['MARKETPLACE_OFFLINE']='1'
from marketplace.graph import Runtime
from marketplace.storage import Storage

class DemoModel:
    """Script the one information-rich viewing proposal; defer other turns to offline policy."""
    def __init__(self,runtime): self.runtime=runtime
    def __call__(self,state):
        if state.get('tool_result'):
            state['tool_request']=None
            state['last_response']=self.runtime._tool_response(state,state['tool_result'])
            state['last_action']={'type':'respond','reason':'Answered from executed tool result','evidence':[state['input']['message_id']]}
            return state
        if 'đề xuất lịch' in state['input']['text'].lower():
            listing=state.get('active_listing') or {}
            state['tool_request']={'name':'book_appointment','args':{'listing_id':listing['listing_id'],'time':'2026-12-05T10:00:00+07:00','place':'Quán cà phê A'}}
            return state
        return self.runtime._offline_agent(state)

def run():
    with tempfile.TemporaryDirectory(prefix='marketplace-happy-') as directory:
        rt=Runtime(Storage(str(Path(directory)/'happy.sqlite')),model=False,clock=lambda:datetime(2026,11,1,tzinfo=timezone.utc))
        rt.model=DemoModel(rt); cid='happy-demo'; steps=[]
        for i,msg in enumerate(json.loads(line) for line in (ROOT/'eval/synthetic_happy_path.jsonl').read_text().splitlines()):
            state=rt.invoke({'conversation_id':cid,'message_id':f'happy-{i+1}','sender':msg['sender'],'text':msg['text'],'channel_id':rt.get_state(cid).get('channel_id') if rt.get_state(cid) else None})
            steps.append({'step':i+1,'lead_stage':state.get('lead_stage'),'active_listing':(state.get('active_listing') or {}).get('listing_id'),'tool_result':state.get('tool_result'),'response':state.get('last_response')})
        final=rt.get_state(cid)
        first_results=steps[0]['tool_result']['result']
        result={'mode':'offline-scripted-model','steps':steps,'search_listing_ids':[x['listing_id'] for x in first_results],'search_brands':sorted({x['brand'] for x in first_results}),'booking_id':final.get('booking_id'),'channel_id':final.get('channel_id'),'lead_stage':final.get('lead_stage'),'booking_rows':rt.storage.count('bookings'),'event_count':len(rt.storage.events(cid))}
        result['passed']=bool(result['booking_id'] and result['channel_id'] and result['booking_rows']==1 and result['lead_stage']=='booked' and result['search_brands']==['Honda'] and steps[5]['lead_stage']=='viewing_awaiting_confirmation')
        (ROOT/'eval/happy_path_results.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
        print(json.dumps(result,ensure_ascii=False,indent=2))
        return result
if __name__=='__main__':
    if not run()['passed']: sys.exit(1)

"""Deterministic backend smoke with a clearly labeled test double."""
import json, sys, tempfile
from datetime import datetime, timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT))
from marketplace.graph import Runtime
from marketplace.storage import Storage
from tests.doubles import DeterministicConversationDouble

def run():
    with tempfile.TemporaryDirectory(prefix='marketplace-happy-') as directory:
        rt=Runtime(Storage(str(Path(directory)/'happy.sqlite')),model=DeterministicConversationDouble(),clock=lambda:datetime(2026,11,1,tzinfo=timezone.utc))
        cid='happy-demo'; steps=[]
        for i,msg in enumerate(json.loads(line) for line in (ROOT/'eval/synthetic_happy_path.jsonl').read_text().splitlines()):
            prior=rt.get_state(cid)
            state=rt.invoke({'conversation_id':cid,'message_id':f'happy-{i+1}','sender':msg['sender'],'text':msg['text'],'channel_id':prior.get('channel_id') if prior else None})
            steps.append({'step':i+1,'lead_stage':state.get('lead_stage'),'active_listing':(state.get('active_listing') or {}).get('listing_id'),'tool_result':state.get('tool_result'),'response':state.get('last_response')})
        final=rt.get_state(cid)
        first_results=steps[0]['tool_result']['result']
        result={'mode':'deterministic-test-double','steps':steps,'search_listing_ids':[x['listing_id'] for x in first_results],'search_brands':sorted({x['brand'] for x in first_results}),'booking_id':final.get('booking_id'),'channel_id':final.get('channel_id'),'lead_stage':final.get('lead_stage'),'booking_rows':rt.storage.count('bookings'),'event_count':len(rt.storage.events(cid))}
        result['passed']=bool(result['booking_id'] and result['channel_id'] and result['booking_rows']==1 and result['lead_stage']=='booked' and result['search_brands']==['Honda'] and steps[5]['lead_stage']=='viewing_awaiting_confirmation')
        (ROOT/'eval/happy_path_results.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
        print(json.dumps(result,ensure_ascii=False,indent=2))
        rt.close()
        return result
if __name__=='__main__':
    if not run()['passed']: sys.exit(1)

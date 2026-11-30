"""Long memory/restart smoke using either the production DeepSeek adapter or a labeled double."""
import argparse, json, os, sys, tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT))
from marketplace.deepseek import DeepSeekAgent, load_env_file
from marketplace.graph import Runtime
from marketplace.storage import Storage
from tests.doubles import DeterministicConversationDouble


class CountingLiveAgent(DeepSeekAgent):
    def __init__(self):
        super().__init__(); self.summary_compactions=0
    def compact_summary(self,previous,messages,state):
        self.summary_compactions+=1
        return super().compact_summary(previous,messages,state)


class CountingOfflineDouble(DeterministicConversationDouble):
    def __init__(self):
        super().__init__(); self.summary_compactions=0
    def compact_summary(self,previous,messages,state):
        self.summary_compactions+=1
        return super().compact_summary(previous,messages,state)


def run(mode='offline'):
    load_env_file(str(ROOT/'.env'))
    if mode=='live' and not os.getenv('DEEPSEEK_API_KEY'):
        raise RuntimeError('DEEPSEEK_API_KEY missing for live memory smoke')
    previous_window=os.environ.get('MEMORY_RECENT_WINDOW')
    os.environ['MEMORY_RECENT_WINDOW']='4'
    model=CountingOfflineDouble() if mode=='offline' else CountingLiveAgent()
    cid='memory-smoke-'+mode
    steps=[
        ('m1','buyer','Mình tìm xe Honda ở TP HCM, ngân sách tối đa 26 triệu.'),
        ('m2','buyer','Mình nâng ngân sách tối đa lên 28 triệu nhé.'),
        ('m3','buyer','Mình chọn Lead đời 2019 trong danh sách.'),
        ('m4','buyer','Mình đồng ý mở chat marketplace cho tin này.'),
        ('m5','seller','Mình đồng ý dùng chat marketplace cho tin này.'),
        ('m6','buyer','Mình đề xuất lịch xem xe ngày 5/12/2026 lúc 10 giờ tại Quán cà phê A.'),
        ('m7','buyer','Mình không xác nhận lịch này.'),
    ]
    clock=lambda:datetime(2026,11,1,tzinfo=timezone.utc)
    with tempfile.TemporaryDirectory(prefix='hai-banh-memory-') as directory:
        db_path=str(Path(directory)/'memory.sqlite')
        runtime=Runtime(Storage(db_path),model=model,clock=clock)
        state=None; proposal_seeded_by_harness=False; observed_steps=[]
        try:
            for mid,role,text in steps:
                current=runtime.get_state(cid) or {}
                state=runtime.invoke({'conversation_id':cid,'message_id':mid,'sender':role,'text':text,'channel_id':current.get('channel_id')})
                observed_steps.append({'message_id':mid,'stage':state.get('lead_stage'),'action':(state.get('last_action') or {}).get('type'),'tool':(state.get('tool_result') or {}).get('tool'),'tool_status':(state.get('tool_result') or {}).get('status'),'model_status':state.get('model_status')})
                if mid=='m6' and not state.get('pending_proposal') and state.get('channel_id') and state.get('active_listing'):
                    listing_id=state['active_listing']['listing_id']
                    proposal=runtime.tools.set_proposal(cid,listing_id,'2026-12-05T10:00:00+07:00','Quán cà phê A','m6')
                    runtime.graph.update_state(runtime.config(cid),{'pending_proposal':proposal,'pending_confirmations':runtime._confirmation_state(cid),'lead_stage':'viewing_proposed'})
                    proposal_seeded_by_harness=True
            if state.get('summary_status')=='failed':
                current=runtime.get_state(cid) or state
                state=runtime.invoke({'conversation_id':cid,'message_id':'m8-summary-retry','sender':'buyer','text':'Mình bổ sung thêm một câu hỏi về tin đang xem.','channel_id':current.get('channel_id')})
                observed_steps.append({'message_id':'m8-summary-retry','stage':state.get('lead_stage'),'action':(state.get('last_action') or {}).get('type'),'tool':(state.get('tool_result') or {}).get('tool'),'tool_status':(state.get('tool_result') or {}).get('status'),'model_status':state.get('model_status')})
            before=runtime.get_state(cid) or state
            raw_old=runtime.storage.message_by_id(cid,'m1')
            event_count=len(runtime.storage.events(cid))
            live_metrics=getattr(model,'metrics',{})
            runtime.close()
            runtime=Runtime(Storage(db_path),model=model,clock=clock)
            resumed=runtime.get_state(cid) or {}
            context=runtime.build_model_context(resumed)
            result={
                'mode':'live-deepseek' if mode=='live' else 'offline-deterministic-test-double',
                'model':getattr(model,'model','deterministic-test-double-v1'),
                'prompt_version':getattr(__import__('marketplace.deepseek',fromlist=['PROMPT_VERSION']),'PROMPT_VERSION'),
                'summary_compactions':model.summary_compactions,
                'proposal_seeded_by_harness':proposal_seeded_by_harness,
                'steps':observed_steps,
                'summary_status':resumed.get('summary_status'),
                'summary_error':resumed.get('summary_error'),
                'budget_vnd':(resumed.get('constraints') or {}).get('buyer_budget_vnd'),
                'budget_source_message_id':((resumed.get('facts') or {}).get('buyer_budget_cap') or {}).get('source_message_id'),
                'listing_id':(resumed.get('active_listing') or {}).get('listing_id'),
                'seller_id':(resumed.get('active_listing') or {}).get('seller_id'),
                'channel_id_present':bool(resumed.get('channel_id')),
                'proposal_listing_id':(resumed.get('pending_proposal') or {}).get('listing_id'),
                'proposal_id':(resumed.get('pending_proposal') or {}).get('proposal_id'),
                'latest_confirmation_status':((resumed.get('pending_confirmations') or {}).get('buyer') or {}).get('status'),
                'old_message_retrievable':bool(raw_old and raw_old.get('message_id')=='m1'),
                'raw_event_count':event_count,
                'recent_message_count':len(resumed.get('recent_messages',[])),
                'context_has_structured_memory':bool(context.get('structured_memory')),
                'context_has_summary':bool('rolling_summary' in context),
                'context_has_recent_messages':bool(context.get('recent_conversation')),
                'provider_calls':live_metrics.get('calls',0),
                'latency_ms':live_metrics.get('latency_ms',0),
                'prompt_tokens':live_metrics.get('prompt_tokens',0),
                'completion_tokens':live_metrics.get('completion_tokens',0),
            }
            result['passed']=bool(
                result['summary_compactions']>=2 and result['summary_status']=='ready' and
                result['budget_vnd']==28_000_000 and result['budget_source_message_id']=='m2' and
                result['listing_id']=='LEAD19' and result['proposal_listing_id']=='LEAD19' and
                result['latest_confirmation_status']=='refused' and result['old_message_retrievable'] and
                result['context_has_structured_memory'] and result['context_has_summary'] and result['context_has_recent_messages']
            )
            (ROOT/'eval'/f'memory_smoke_{mode}_results.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
            print(json.dumps(result,ensure_ascii=False,indent=2))
            return result
        finally:
            runtime.close()
            if previous_window is None: os.environ.pop('MEMORY_RECENT_WINDOW',None)
            else: os.environ['MEMORY_RECENT_WINDOW']=previous_window


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--mode',choices=['offline','live'],default='offline');args=parser.parse_args()
    try:
        if not run(args.mode)['passed']: sys.exit(2)
    except Exception as exc:
        print(json.dumps({'mode':args.mode,'error':type(exc).__name__}))
        sys.exit(1)

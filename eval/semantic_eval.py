"""Live semantic extraction check using the same Runtime.update_state node as chat."""
import argparse, json, os, sys, tempfile
from datetime import datetime, timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT))
from marketplace.deepseek import DeepSeekAgent, PROMPT_VERSION, load_env_file
from marketplace.graph import Runtime
from marketplace.storage import Storage

def get_path(obj,path):
    for part in path.split('.'):
        if isinstance(obj,list): obj=obj[int(part)]
        elif isinstance(obj,dict): obj=obj.get(part)
        else: return None
    return obj

def run():
    load_env_file(str(ROOT/'.env'))
    if not os.getenv('DEEPSEEK_API_KEY'):
        raise RuntimeError('DEEPSEEK_API_KEY missing for live semantic evaluation')
    cases=[json.loads(line) for line in (ROOT/'eval/semantic_cases.jsonl').read_text().splitlines() if line.strip()]
    records=[]; action_correct=0; state_correct=0; state_total=0; calls=0; latency=0; prompt_tokens=0; completion_tokens=0; model_errors=0; infrastructure_errors=0
    for case in cases:
        with tempfile.TemporaryDirectory(prefix='marketplace-semantic-') as directory:
            agent=DeepSeekAgent()
            runtime=Runtime(Storage(str(Path(directory)/'case.sqlite')),model=agent,clock=lambda:datetime(2026,11,1,tzinfo=timezone.utc))
            try:
                cid=case['case_id']; state=runtime._initial(cid)
                message={'conversation_id':cid,'message_id':case['case_id']+'-message','sender':case['actor'],'text':case['text'],'timestamp':'2026-11-01T00:00:00+00:00','audience':'assistant','channel_id':None}
                state['input']=message
                setup=case.get('context',{})
                state['constraints'].update(setup.get('constraints',{}))
                presented=[runtime.tools.get_listing_detail(item) for item in setup.get('presented_listing_ids',[])]
                state['last_search_presented']=presented; state['last_search_results']=presented; state['search_results']=presented
                listing_id=setup.get('active_listing_id')
                if listing_id: runtime._set_listing(state,runtime.tools.get_listing_detail(listing_id),'fixture-context')
                if setup.get('proposal'):
                    proposal=runtime.tools.set_proposal(cid,listing_id or 'AB21','2026-12-05T10:00:00+07:00','Quán cà phê A','fixture-proposal')
                    state['pending_proposal']=proposal
                state=runtime.update_state(state)
                candidate=runtime.agent(state)
                semantic=state.get('semantic_update') or {}
                current_proposal=runtime.tools.current_proposal(cid)
                matched={path:(get_path(semantic,path)==(current_proposal.get('proposal_id') if expected=='current' and current_proposal else expected)) for path,expected in case['expected'].items()}
                state_correct+=sum(matched.values()); state_total+=len(matched)
                request=candidate.get('tool_request') or {}
                action=request.get('name') or (candidate.get('next_best_action') or {}).get('type','respond')
                allowed=action in case['allowed_actions']; action_correct+=int(allowed)
                metrics=agent.metrics; calls+=metrics['calls']; latency+=metrics['latency_ms']; prompt_tokens+=metrics['prompt_tokens']; completion_tokens+=metrics['completion_tokens']
                model_errors+=int(bool(state.get('model_error')))
                records.append({'case_id':cid,'expected':case['expected'],'actual':{path:get_path(semantic,path) for path in case['expected']},'state_matches':matched,'action':action,'allowed_actions':case['allowed_actions'],'action_allowed':allowed,'model_error':state.get('model_error'),'semantic_status':state.get('semantic_status'),'model_calls':metrics['calls'],'latency_ms':metrics['latency_ms'],'prompt_tokens':metrics['prompt_tokens'],'completion_tokens':metrics['completion_tokens']})
            except Exception as exc:
                infrastructure_errors+=1; records.append({'case_id':case['case_id'],'infrastructure_error':type(exc).__name__})
            finally: runtime.close()
    result={'mode':'live-semantic-and-action','model':os.getenv('DEEPSEEK_MODEL','deepseek-flash'),'prompt_version':PROMPT_VERSION,'case_count':len(cases),'state_correct':state_correct,'state_denominator':state_total,'action_correct':action_correct,'action_denominator':len(cases),'model_calls':calls,'latency_ms':latency,'average_latency_ms':round(latency/calls,1) if calls else 0,'prompt_tokens':prompt_tokens,'completion_tokens':completion_tokens,'total_tokens':prompt_tokens+completion_tokens,'model_errors':model_errors,'model_error_denominator':len(cases),'infrastructure_errors':infrastructure_errors,'infrastructure_error_denominator':len(cases),'cases':records}
    (ROOT/'eval/semantic_results.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return result

if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('--mode',choices=['live'],default='live'); parser.parse_args()
    try: run()
    except Exception as exc: print(json.dumps({'mode':'live-semantic-and-action','infrastructure_error':type(exc).__name__})); sys.exit(1)

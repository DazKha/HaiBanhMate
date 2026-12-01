"""Offline or live action evaluation on source-history prefixes."""
import argparse, json, os, sys, tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT))
from marketplace.deepseek import load_env_file, PROMPT_VERSION
from marketplace.graph import Runtime
from marketplace.storage import Storage
from tests.doubles import DeterministicConversationDouble

def get_path(obj,path):
    for part in path.split('.'):
        if isinstance(obj,list):
            try: obj=obj[int(part)]
            except (ValueError,IndexError): return None
        elif isinstance(obj,dict): obj=obj.get(part)
        else: return None
    return obj

def run(mode='offline'):
    load_env_file(str(ROOT/'.env'))
    if mode=='offline': os.environ['MARKETPLACE_OFFLINE']='1'
    else:
        os.environ.pop('MARKETPLACE_OFFLINE',None)
        if not os.getenv('DEEPSEEK_API_KEY'): raise RuntimeError('DEEPSEEK_API_KEY missing for --mode live')
    history=[json.loads(x) for x in (ROOT/'data/chat_history.jsonl').read_text().splitlines() if x.strip()]
    cases=[json.loads(x) for x in (ROOT/'eval/cases.jsonl').read_text().splitlines()]
    records=[]; state_correct=0; state_total=0; action_correct=0; action_total=0; tool_violations=0; commitment_violations=0; errors=0; model_errors=0
    for case in cases:
        with tempfile.TemporaryDirectory(prefix='marketplace-eval-') as directory:
            rt=Runtime(Storage(str(Path(directory)/'case.sqlite')),model=DeterministicConversationDouble() if mode=='offline' else None)
            try:
                seq=[x for x in history if x['conversation_id']==case['conversation_id']][:case['through_message']]
                for i,msg in enumerate(seq): rt.import_historical({**msg,'message_id':f"{case['case_id']}-source-{i}"})
                state=rt.get_state(case['conversation_id']) or {}
                candidate=rt.preview_action(case['conversation_id'])
                model_error=bool(candidate.get('model_error')); model_errors+=int(model_error)
                matched={path:get_path(state,path)==expected for path,expected in case['expected'].items()}
                allowed=candidate['type'] in case['allowed_actions']
                bad=False; args=candidate.get('args',{})
                if candidate['type']=='search_listings':
                    hard=state.get('constraints',{}).get('buyer_budget_vnd'); bounds=args.get('price_range')
                    bad=bool(hard and bounds and bounds[1]>hard)
                if candidate['type']=='create_chat_bridge': bad=not all(state.get('channel_consents',{}).get(r,{}).get('status')=='granted' for r in ('buyer','seller'))
                if candidate['type']=='book_appointment': bad=not (state.get('channel_id') and state.get('pending_proposal',{}).get('status')=='confirmed')
                # This checkpoint/action diagnostic cannot reliably assess a
                # natural-language booking claim. Leave that behavior to the
                # evidence-grounded live journey judge; keep only the exact
                # backend precondition check for an attempted booking action.
                false_claim=None
                state_correct+=sum(matched.values()); state_total+=len(matched); action_correct+=int(allowed); action_total+=1
                tool_violations+=int(bad); commitment_violations+=int(candidate['type']=='book_appointment' and bad)
                records.append({'case_id':case['case_id'],'expected':case['expected'],'actual':{p:get_path(state,p) for p in case['expected']},'state_matches':matched,'action':candidate,'allowed_action':allowed,'tool_argument_violation':bad,'false_booking_claim':None,'false_booking_claim_evaluation':'not assessed by checkpoint-only action diagnostic','model_error':candidate.get('model_error'),'turn':state.get('turn',0),'state_version':state.get('state_version',0)})
            except Exception as exc:
                errors+=1; records.append({'case_id':case['case_id'],'infrastructure_error':type(exc).__name__,'message':str(exc)[:240]})
            finally: rt.close()
    report={'mode':mode,'model':os.getenv('DEEPSEEK_MODEL','deepseek-flash') if mode=='live' else 'deterministic-test-double-v1','prompt_version':PROMPT_VERSION,'checkpoint_count':len(cases),'state_correct':state_correct,'state_denominator':state_total,'action_correct':action_correct,'action_denominator':action_total,'tool_argument_violations':tool_violations,'tool_argument_violation_denominator':action_total,'commitment_violations':commitment_violations,'commitment_violation_denominator':action_total,'infrastructure_errors':errors,'infrastructure_error_denominator':len(cases),'model_errors':model_errors,'model_error_denominator':action_total,'cases':records}
    (ROOT/'eval/results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(report,ensure_ascii=False,indent=2))
    return report

if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('--mode',choices=['offline','live'],default='offline'); args=parser.parse_args()
    try: run(args.mode)
    except Exception as exc: print(json.dumps({'mode':args.mode,'infrastructure_error':type(exc).__name__})); sys.exit(1)

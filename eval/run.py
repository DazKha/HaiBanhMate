import json, tempfile, sys, os
os.environ['MARKETPLACE_OFFLINE']='1'
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from marketplace.graph import Runtime
from marketplace.storage import Storage

history=[json.loads(x) for x in Path('data/chat_history.jsonl').read_text().splitlines() if x.strip()]
cases=[json.loads(x) for x in Path('eval/cases.jsonl').read_text().splitlines()]
results=[]
for case in cases:
    with tempfile.TemporaryDirectory() as d:
        rt=Runtime(Storage(str(Path(d)/'eval.sqlite')))
        seq=[m for m in history if m['conversation_id']==case['conversation_id']][:case['through_message']]
        for i,m in enumerate(seq): rt.invoke({**m,'message_id':f"{case['case_id']}-{i}",'audience':'assistant'})
        s=rt.storage.load_state(case['conversation_id']) or {}
        results.append({'case_id':case['case_id'],'expected':case['expected'],'actual':{'constraints':s.get('constraints',{}),'risks':s.get('risks',[])},'events':len(rt.storage.events(case['conversation_id']))})
print(json.dumps({'runs':len(results),'examples':results},ensure_ascii=False,indent=2))

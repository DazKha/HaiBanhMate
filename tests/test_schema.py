from tests.doubles import DeterministicConversationDouble
import json
from pathlib import Path
from jsonschema import validate
from marketplace.graph import Runtime
from marketplace.storage import Storage
from marketplace.deepseek import FUNCTIONS
from marketplace.schemas import SemanticUpdate


def test_exported_state_schema_validates_real_checkpoint(tmp_path):
    runtime=Runtime(Storage(str(tmp_path/'schema.db')),model=DeterministicConversationDouble())
    state=runtime.invoke({'conversation_id':'schema','message_id':'m1','sender':'buyer','text':'Ngân sách tối đa 23,5 triệu'})
    schema=json.loads(Path('schemas/state_schema.json').read_text())
    validate(state,schema)
    semantic_schema=json.loads(Path('schemas/semantic_update_schema.json').read_text())
    validate(state['semantic_update'],semantic_schema)
    SemanticUpdate.model_validate(state['semantic_update'])


def test_exports_have_all_five_code_defined_tools():
    exported=json.loads(Path('schemas/tool_schemas.json').read_text())
    expected={tool['function']['name'] for tool in FUNCTIONS}
    assert expected=={'search_listings','get_listing_detail','create_chat_bridge','book_appointment','log_event'}
    assert {tool['function']['name'] for tool in exported}==expected

"""Regenerate public JSON schemas from the Pydantic/TypedDict definitions."""
import json, sys
from pathlib import Path
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from pydantic import TypeAdapter
from marketplace.schemas import LeadState, SemanticUpdate, tool_definitions
(root/'schemas/state_schema.json').write_text(json.dumps(TypeAdapter(LeadState).json_schema(),ensure_ascii=False,indent=2)+'\n')
(root/'schemas/semantic_update_schema.json').write_text(json.dumps(SemanticUpdate.model_json_schema(),ensure_ascii=False,indent=2)+'\n')
(root/'schemas/tool_schemas.json').write_text(json.dumps(tool_definitions(),ensure_ascii=False,indent=2)+'\n')

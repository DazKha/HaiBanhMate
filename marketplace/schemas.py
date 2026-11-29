from datetime import datetime
from typing import TypedDict
from pydantic import BaseModel, Field, ConfigDict

class MessageInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    conversation_id:str
    message_id:str
    sender:str
    text:str
    timestamp:datetime=Field(default_factory=datetime.now)
    audience:str='assistant'
    channel_id:str|None=None

class Fact(BaseModel):
    value:object
    source_message_id:str
    owner:str|None=None
    status:str='reported'

class SearchQuery(BaseModel):
    brand:list[str]=Field(default_factory=list)
    model:str|None=None
    year_range:tuple[int,int]|None=None
    price_range:tuple[int,int]|None=None
    location:str|None=None
    keywords:list[str]=Field(default_factory=list)

class ListingDetailArgs(BaseModel): listing_id:str
class BridgeArgs(BaseModel): listing_id:str
class BookingArgs(BaseModel): listing_id:str; time:str; place:str
class EventArgs(BaseModel): event_type:str; reason:str; listing_id:str|None=None; evidence:list[str]=Field(default_factory=list)

class LeadState(TypedDict,total=False):
    conversation_id:str; participants:dict; lead_stage:str; constraints:dict; active_listing:dict|None
    open_questions:list[str]; risks:list[dict]; channel_consents:dict; channel_preferences:dict
    pending_proposal:dict|None; pending_confirmations:dict; next_best_action:dict|None
    summary:str; recent_messages:list[dict]; facts:dict; last_response:str; events:list[dict]
    input:dict; tool_request:dict|None; search_results:list[dict]; turn:int; state_version:int
    model_error:str|None; tool_result:dict|None; model_tool_call_id:str|None; tool_rounds:int
    last_search_results:list[dict]; channel_id:str; booking_id:str; last_action:dict; last_audience:str
    model_tool_call:dict|None

TOOL_MODELS={
 'search_listings':SearchQuery,
 'get_listing_detail':ListingDetailArgs,
 'create_chat_bridge':BridgeArgs,
 'book_appointment':BookingArgs,
 'log_event':EventArgs,
}
TOOL_DESCRIPTIONS={
 'search_listings':'Search available marketplace fixtures without relaxing buyer constraints.',
 'get_listing_detail':'Read one listing by fixture listing ID.',
 'create_chat_bridge':'Request a direct buyer/seller channel for the selected listing. Backend checks stored consent from both participants.',
 'book_appointment':'Propose or book a viewing for an ISO 8601 time with timezone and place. Backend books only after both parties confirm it.',
 'log_event':'Create a local review handoff or record an agent decision with evidence.'}
def tool_definitions():
    result=[]
    for name,model in TOOL_MODELS.items():
        schema=model.model_json_schema(); schema.pop('title',None); schema.pop('$defs',None)
        schema['additionalProperties']=False
        result.append({'type':'function','function':{'name':name,'description':TOOL_DESCRIPTIONS[name],'parameters':schema}})
    return result

from datetime import datetime
from typing import Any, Literal, TypedDict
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

class StrictModel(BaseModel):
    model_config=ConfigDict(extra='forbid')

class ConstraintUpdate(StrictModel):
    field:Literal['buyer_budget_target_vnd','buyer_budget_hard_cap_vnd','brands','min_year','location','max_odo_km']
    operation:Literal['set','remove']
    value:Any=None
    source_message_id:str
    evidence_text:str
    object_scope:Literal['buyer_search_constraints']='buyer_search_constraints'

class PriceMention(StrictModel):
    kind:Literal['budget_target','hard_cap','seller_ask','listing_price','unknown']
    amount_vnd:int|None=None
    listing_id:str|None=None
    model_signal:str|None=None
    year_signal:int|None=None
    source_message_id:str
    evidence_text:str

class OfferInstruction(StrictModel):
    status:Literal['authorized','considering','relay_existing','confirm_relay','withdrawn']
    amount_vnd:int|None=None
    listing_id:str|None=None
    source_message_id:str
    evidence_text:str
    amount_source_message_id:str|None=None
    candidate_id:str|None=None
    question_message_id:str|None=None

class PendingOfferCandidate(StrictModel):
    candidate_id:str
    version:int
    listing_id:str
    seller_id:str
    amount_vnd:int
    source_message_id:str
    evidence_text:str
    question_message_id:str|None=None

class OfferResponse(StrictModel):
    status:Literal['unchanged','accepted','declined','countered','acknowledged','reaffirmed','unclear']='unchanged'
    amount_vnd:int|None=None
    listing_id:str|None=None
    source_message_id:str|None=None
    evidence_text:str=''

class BuyerOfferResponse(StrictModel):
    status:Literal['unchanged','accepted_counter','declined_counter']='unchanged'
    amount_vnd:int|None=None
    listing_id:str|None=None
    source_message_id:str|None=None
    evidence_text:str=''

class ListingReference(StrictModel):
    kind:Literal['none','explicit_id','model_year','model','ordinal','rejected','ambiguous']='none'
    listing_id:str|None=None
    model_signal:str|None=None
    year_signal:int|None=None
    ordinal:int|None=None
    source_message_id:str|None=None
    evidence_text:str=''

class ScopedSignal(StrictModel):
    status:Literal['unchanged','affirmative','negative','deferred','conditional','unclear']='unchanged'
    object_scope:Literal['marketplace_chat','viewing_proposal','intermediary','personal_contact']
    proposal_id:str|None=None
    condition:str|None=None
    source_message_id:str|None=None
    evidence_text:str=''

class ProposalChange(StrictModel):
    operation:Literal['propose','change','repeat','unclear']
    time:str|None=None
    place:str|None=None
    status:Literal['unchanged','affirmative','negative','conditional','unclear']='conditional'
    source_message_id:str
    evidence_text:str

class RiskUpdate(StrictModel):
    kind:Literal['paperwork_review','availability','other']
    status:Literal['reported','unclear','resolved']='reported'
    paperwork_status:Literal['pending','ready','unknown']|None=None
    listing_id:str|None=None
    model_signal:str|None=None
    year_signal:int|None=None
    source_message_id:str
    evidence_text:str

class Uncertainty(StrictModel):
    question:str
    object_scope:str
    source_message_id:str|None=None
    evidence_text:str=''

class VerificationRequest(StrictModel):
    topic:Literal['availability','paperwork','price','condition','ownership','other']
    listing_id:str|None=None
    model_signal:str|None=None
    year_signal:int|None=None
    source_message_id:str
    evidence_text:str

class CoordinationResponse(StrictModel):
    """Model-matched reply to one durable coordination request."""
    task_id:str|None=None
    status:Literal['answered','partial','declined','ambiguous','unrelated']
    source_message_id:str
    evidence_text:str

class PersonalContactRequest(StrictModel):
    status:Literal['unchanged','requested']='unchanged'
    source_message_id:str|None=None
    evidence_text:str=''

class SemanticUpdate(StrictModel):
    """LLM-proposed interpretation; every durable change is validated by Runtime."""
    intents:list[Literal['search_listings','select_listing','listing_detail','connect','viewing','price','change_budget','paperwork','pause','other']]
    constraint_updates:list[ConstraintUpdate]
    price_mentions:list[PriceMention]
    listing_reference:ListingReference
    channel_consent:ScopedSignal
    viewing_confirmation:ScopedSignal
    intermediary_preference:ScopedSignal
    personal_contact:ScopedSignal
    personal_contact_request:PersonalContactRequest=Field(default_factory=PersonalContactRequest)
    proposal_change:ProposalChange|None
    risk_updates:list[RiskUpdate]
    verification_requests:list[VerificationRequest]
    coordination_responses:list[CoordinationResponse]=Field(default_factory=list)
    uncertainties:list[Uncertainty]
    offer_instruction:OfferInstruction|None=None
    offer_response:OfferResponse=Field(default_factory=OfferResponse)
    buyer_offer_response:BuyerOfferResponse=Field(default_factory=BuyerOfferResponse)

class RollingSummary(StrictModel):
    summary:str

class ResponseConsistency(StrictModel):
    consistent:bool
    unsupported_claims:list[str]=Field(default_factory=list)

class LeadState(TypedDict,total=False):
    conversation_id:str; participants:dict; lead_stage:str; constraints:dict; active_listing:dict|None
    open_questions:list[str]; risks:list[dict]; channel_consents:dict; channel_preferences:dict
    pending_proposal:dict|None; pending_confirmations:dict; next_best_action:dict|None
    summary:str; summary_state_basis:dict|None; summary_included_message_ids:list[str]
    recent_messages:list[dict]; facts:dict; last_response:str; events:list[dict]
    input:dict; tool_request:dict|None; search_results:list[dict]; turn:int; state_version:int
    model_error:str|None; tool_result:dict|None; model_tool_call_id:str|None; tool_rounds:int
    storage_error:str|None
    last_search_results:list[dict]; channel_id:str|None; booking_id:str|None; last_action:dict; last_audience:str
    model_tool_call:dict|None
    channel_context:dict; previous_channels:list[dict]; historical_bookings:list[dict]
    channel_consent_response:dict|None; confirmation_response:dict|None
    channel_consent_signal_ignored:dict|None
    proposal_updated_this_turn:bool; stale_channel_message:bool; booking_listing_id:str|None
    booking_status:str
    semantic_update:dict; semantic_status:str; semantic_error:str|None
    action_receipts:dict; proposal_application:dict|None; response_consistency:dict|None
    duplicate_turn:bool
    semantic_repair_used:bool; semantic_repair_status:str; semantic_repair_error:str|None
    viewing_confirmation_context:dict
    semantic_extraction_context:dict
    model_status:str; model_usage:dict; last_search_presented:list[dict]
    demo_context_source:str
    next_best_action:dict|None
    listing_selection:dict; summary_status:str; summary_error:str; verification_requests:list[dict]
    last_relayed_offer:dict|None; offer_result:dict|None; offer_to_relay:dict|None; offer_messages:list[dict]
    offer_response_result:dict|None; pending_offer_candidate:dict|None; offer_candidate_this_turn:dict|None
    buyer_offer_response_result:dict|None
    coordination_messages:list[dict]; coordination_result:dict|None; coordination_responses:list[dict]
    coordination_response_results:list[dict]; coordination_outbound_this_turn:list[dict]
    personal_contact_request_result:dict|None
    connection_request:dict|None; open_channel_ready:bool; booking_action_ready:bool
    deterministic_response:bool; current_offer:dict|None; current_price_agreement:dict|None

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
        schema.setdefault('properties',{})['decision_reason']={'type':'string','description':'Short reason this action is the next best action.'}
        schema['properties']['evidence']={'type':'array','items':{'type':'string'},'description':'Message or state evidence IDs supporting this action.'}
        schema['additionalProperties']=False
        result.append({'type':'function','function':{'name':name,'description':TOOL_DESCRIPTIONS[name],'parameters':schema}})
    return result

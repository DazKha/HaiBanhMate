from typing import TypedDict, NotRequired
from pydantic import BaseModel, Field
from datetime import datetime

class MessageInput(BaseModel):
    conversation_id: str
    message_id: str
    sender: str
    text: str
    timestamp: datetime = Field(default_factory=datetime.now)
    audience: str = 'assistant'
    channel_id: str | None = None

class Fact(BaseModel):
    value: object
    source_message_id: str
    status: str = 'reported'

class LeadState(TypedDict, total=False):
    conversation_id: str
    participants: dict
    lead_stage: str
    constraints: dict
    active_listing: dict | None
    open_questions: list[str]
    risks: list[dict]
    pending_confirmations: dict
    next_best_action: str
    summary: str
    recent_messages: list[dict]
    facts: dict
    last_response: str
    events: list[dict]
    input: dict
    tool_request: dict
    search_results: list[dict]
    turn: int
    model_error: str
    tool_result: dict
    model_tool_call_id: str

class SearchQuery(BaseModel):
    brand: list[str] = []
    model: str | None = None
    year_range: tuple[int,int] | None = None
    price_range: tuple[int,int] | None = None
    location: str | None = None
    keywords: list[str] = []

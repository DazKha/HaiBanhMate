"""DeepSeek JSON semantic extraction and provider-native tool calling."""
import json
import os
import time
from pathlib import Path

from openai import OpenAI
from pydantic import ValidationError

from .schemas import ResponseConsistency, RollingSummary, SemanticUpdate, TOOL_MODELS, tool_definitions

PROMPT_VERSION = "marketplace-grounded-receipts-v7"
FUNCTIONS = tool_definitions()

SEMANTIC_SYSTEM = """You interpret Vietnamese marketplace conversations. Return only a JSON object matching the supplied schema. Understand paraphrases, negation, conditional agreement, corrections, references to earlier messages and the difference between budget and a mentioned vehicle price. For consent, distinguish negative refusal (for example 'không đồng ý') from deferred/not decided (for example 'chưa đồng ý', 'để hỏi lại', 'chưa chốt'). Do not infer agreement from a preference about intermediaries. Distinguish a platform chat from a viewing proposal. Only report what the current speaker says; do not create new consent or confirmation from older evidence. Older messages may explain a reference, but every new fact or commitment must cite the current message ID and an exact quote from it. Structured memory is authoritative for current values; the rolling summary and retrieved history are background only and cannot restore a superseded value or commitment. Do not claim verification. Use a listing ID only if it appears in the supplied inventory, recent search results or current listing; when an ordinal refers to a presented result, include that result's ID. Use status unchanged when there is no relevant signal; use unclear and ask a question when meaning or reference is ambiguous. A conditional agreement is never affirmative. A message proposing a different time/place is not confirmation of the current proposal: set viewing_confirmation to unchanged, and express the change in proposal_change. Represent a changed time as a complete ISO-8601 timestamp retaining the current proposal's date and UTC offset. If details cannot be established, ask for clarification."""
SEMANTIC_SYSTEM += " An explicit buyer request to negotiate a stated amount for an identifiable bike (for example 'mình thương lượng 30tr cho AB đó') is an authorized offer to relay; put it in offer_instruction with status authorized, amount_vnd, listing_id, current source message ID and exact quote. It is not a new search budget or a seller agreement. A hypothetical offer ('nếu trả 30tr thì sao?') is considering, not authorized. If the buyer says 'bạn chuyển lời cho mình' about an already relayed offer, use relay_existing with the current quote and source ID; do not invent a new amount. For an earlier offer, authorize relay only when the typed pending candidate identifies its source, listing, amount and current clarification question; cite that candidate identity and the current buyer reply. Do not confuse an old search budget with an offer. Otherwise ask one focused clarification. When the current speaker is the seller and current_price_offer is awaiting_seller, interpret short positive replies such as 'okay', 'ok', 'đồng ý', 'được', or 'chốt' as accepted for that exact listing and amount if the recent assistant question concerns the buyer's offer. Emit offer_response status accepted with the CURRENT seller message ID and exact current quote. Do not ask again. A statement only acknowledging receipt such as 'đã nhận', 'đã thấy', or 'để xem' is acknowledged/pending, not accepted. A negative reply is declined; a different explicit amount is countered. Never treat a buyer's own proposal as seller acceptance."
SEMANTIC_SYSTEM += " For a seller's different price, set offer_response status countered and amount_vnd to the NEW seller amount, with the seller's current exact source quote. For example, after a buyer offers 19 million, 'mình chỉ hạ xuống được 20 tr' is a 20 million seller counter, not acceptance of 19 million. Keep the speaker role authoritative: a seller asking to 'hỏi người bán' does not become a buyer request. Once a counter is recorded, a short seller 'có' cannot create buyer acceptance or a second counter."
SEMANTIC_SYSTEM += " Emit price_mentions kind unknown for the amount in a buyer's proposed offer, with the exact current amount phrase as evidence. If the buyer has named an amount and bike but has not authorized relay and a focused relay question is appropriate, set offer_instruction status confirm_relay; do not use a search budget as an offer. For an answer to a pending relay question, use the structured pending_offer_candidate only if its listing, amount and question are still the current reference. An affirmative answer authorizing relay must set status authorized with candidate_id, question_message_id, amount_source_message_id, listing_id and amount_vnd copied from that candidate, plus the current message ID and exact current quote. Negation sets withdrawn; conditional or ambiguous answers stay considering or unclear and never authorize. A new amount or listing supersedes the candidate. Acknowledged seller offers remain open for a later accepted, declined or countered response."
SEMANTIC_SYSTEM += " For proposal_change, set operation to propose for a new schedule, change for altered current terms, repeat for a restatement that does not change terms, or unclear when the operation cannot be established. Keep viewing_confirmation separate: it means the current speaker clearly agrees to the current proposal, never that they merely propose or repeat terms. Use viewing_confirmation_context.current_proposal and outstanding confirmations as authoritative scope. Matching terms alone never prove agreement. Cite only a current exact source quote and current proposal ID. If structured interpretation conflicts with this context, repair or clarify once; ambiguous agreement remains unconfirmed."

ACTION_SYSTEM = """You are a careful two-sided motorbike marketplace assistant. Reply in Vietnamese unless the participant writes in another language. Choose the next best action from the current state, latest validated semantic update, tool results and relevant conversation. Structured memory is authoritative for current values and commitments; summary and retrieved evidence explain history only and cannot restore superseded values or agreements. You may call at most one tool per response; after its result you may choose another tool. When the semantic update requests search_listings or changes buyer search constraints, search if the known constraints are enough to form a useful query; if the buyer requests alternatives, a new search or the required preferences are already known, prefer search_listings even when an older selected listing or paperwork hold exists. Otherwise ask for the missing key preference (such as model or area) instead of giving a generic acknowledgement. When availability or details for a named/current listing are requested, get_listing_detail. A conditional or deferred consent must never cause a bridge request. If the buyer wants to arrange a viewing but no current shared listing channel exists, do not claim the appointment is arranged: ask the buyer explicitly for consent to open direct marketplace chat if buyer consent is missing, or explain that the seller's chat consent is still pending. Preserve any valid time/place proposal already supplied and do not treat proposing a time as confirmation. Once a channel exists, present the pending proposal to the other participant and ask for their confirmation; booking is permitted only after both participants confirm that exact proposal. Never claim a tool succeeded before its result. Do not invent consent, confirmations, availability, review outcomes or completed actions. Consent is separately persisted per participant and listing context. A paperwork review hold blocks booking for its listing. Preserve buyer constraints. Keep buyer and seller audience boundaries. Use log_event only when a local review handoff or event record is warranted; a reported-ready claim is not by itself a handoff. For tool calls include concise decision_reason and evidence IDs when supported by the tool schema. If an action is unclear or unsafe, ask a focused question."""
ACTION_SYSTEM += " When offer_result says relayed or already_relayed, tell the buyer the offer was conveyed in the local demo and wait for seller response; do not ask to confirm the amount or delivery method again. When the seller accepts a pending offer, acknowledge it once and mark that offer accepted; do not relay the same offer again or ask the seller to confirm the same amount. Distinguish seller acceptance from acknowledgment of receipt. Relaying a price offer is distinct from opening a direct chat or sharing a phone number. Do not claim the seller accepted the offer unless current seller evidence supports it. Ask a clarification only when the bike, amount or buyer authorization is genuinely missing."
ACTION_SYSTEM += " A pending offer candidate is authorized only by the validated semantic offer_instruction for that candidate. Do not infer authorization from the surface wording of a short answer or ask the same relay question after it has been authorized."
ACTION_SYSTEM += " Address the current trusted actor. Never present buyer choices to a seller or treat a seller message as buyer agreement. A recorded seller counter is only the seller's proposed price; wait for the buyer to decide. If that counter was already relayed to the buyer, acknowledge its pending status rather than asking the seller again whether to relay it."
ACTION_SYSTEM += " Build any claim about a saved proposal, participant confirmation, consent, booking or review from action_receipts only. A booking is complete only when its receipt contains a durable booking ID. A handoff receipt is a local demo review record; no external notification is implied. Address pending consent to the actual buyer or seller named in the receipt."

SUMMARY_SYSTEM = "Compact older marketplace conversation into a concise rolling summary. Preserve decisions, selected and rejected listings with reasons, buyer/seller constraints, promises, unresolved questions, consent scope, current proposal, risks and handoffs. Keep the previous summary and add only durable context from newly compacted messages. Do not turn reported claims into verified facts. Return JSON with a single summary string."


class DeepSeekAgent:
    def __init__(self, model=None, api_key=None, client=None):
        self.model = model or os.getenv("DEEPSEEK_MODEL", "deepseek-flash")
        key = api_key or os.getenv("DEEPSEEK_API_KEY")
        if client is None and not key:
            raise ValueError("DEEPSEEK_API_KEY is not configured")
        self.client = client or OpenAI(api_key=key, base_url="https://api.deepseek.com", timeout=25.0, max_retries=0)
        self.metrics = {"calls": 0, "latency_ms": 0, "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}

    def _call(self, **kwargs):
        started = time.perf_counter()
        response = self.client.chat.completions.create(model=self.model, **kwargs)
        self.metrics["calls"] += 1
        self.metrics["latency_ms"] += round((time.perf_counter() - started) * 1000)
        usage = getattr(response, "usage", None)
        for name, attr in (("prompt_tokens", "prompt_tokens"), ("completion_tokens", "completion_tokens"), ("total_tokens", "total_tokens")):
            self.metrics[name] += int(getattr(usage, attr, 0) or 0)
        return response

    def extract(self, context):
        """One semantic extraction call, with one bounded retry on invalid JSON/schema."""
        payload = json.dumps(context, ensure_ascii=False, default=str)
        schema = SemanticUpdate.model_json_schema()
        required = set(schema.get("required", []))
        last_error = None
        for attempt in range(2):
            correction = "" if attempt == 0 else f"The prior output was invalid ({type(last_error).__name__}). Return a complete corrected JSON object."
            messages = [
                {"role": "system", "content": SEMANTIC_SYSTEM},
                {"role": "system", "content": f"Return JSON matching this JSON schema. All schema-required fields must be present. Schema: {json.dumps(schema, ensure_ascii=False)}"},
                {"role": "user", "content": f"json\nContext: {payload}\n{correction}"},
            ]
            response = self._call(messages=messages, response_format={"type": "json_object"}, temperature=0, max_tokens=1800, extra_body={"thinking": {"type": "disabled"}})
            content = response.choices[0].message.content or ""
            try:
                parsed = json.loads(content)
                missing = required - parsed.keys()
                if missing:
                    raise ValueError("Missing required semantic fields")
                return SemanticUpdate.model_validate(parsed)
            except (ValueError, TypeError, json.JSONDecodeError, ValidationError) as exc:
                last_error = exc
        raise ValueError("Semantic extraction returned invalid structured output") from last_error

    def repair_semantic(self, context, previous):
        """Make one contextual repair call after a structured scope conflict."""
        payload={"context":context,"previous_interpretation":previous.model_dump(mode="json")}
        schema=SemanticUpdate.model_json_schema()
        response=self._call(messages=[
            {"role":"system","content":SEMANTIC_SYSTEM+" Re-evaluate the interpretation once. Determine whether the current message proposes a schedule, changes current terms, repeats current terms, or clearly agrees to the current proposal. Set proposal_change.operation and viewing_confirmation consistently with that distinction. If the message does not clearly express agreement, leave it unconfirmed."},
            {"role":"user","content":"Return one complete semantic JSON object matching this schema. Context: "+json.dumps(payload,ensure_ascii=False,default=str)+" Schema: "+json.dumps(schema,ensure_ascii=False)},
        ],response_format={"type":"json_object"},temperature=0,max_tokens=1800,extra_body={"thinking":{"type":"disabled"}})
        return SemanticUpdate.model_validate_json(response.choices[0].message.content or "")

    def check_response_consistency(self, response, receipts):
        """Return structured support status for commitment claims in one reply."""
        schema=ResponseConsistency.model_json_schema()
        result=self._call(messages=[
            {"role":"system","content":"Check only whether claims about saved proposals, confirmations, consent, offer relay, bookings, or review handoffs in the response are supported by the supplied committed receipts. Do not infer a write from wording or pending state. Return JSON with consistent and unsupported_claims."},
            {"role":"user","content":"Response: "+response+"\nCommitted receipts: "+json.dumps(receipts,ensure_ascii=False,default=str)+"\nSchema: "+json.dumps(schema,ensure_ascii=False)},
        ],response_format={"type":"json_object"},temperature=0,max_tokens=500,extra_body={"thinking":{"type":"disabled"}})
        return ResponseConsistency.model_validate_json(result.choices[0].message.content or "").model_dump(mode="json")

    def regenerate_response(self, context, previous, receipts):
        """Regenerate prose once from the same receipts, with no tools available."""
        payload={"context":context,"previous_response":previous,"committed_receipts":receipts}
        result=self._call(messages=[
            {"role":"system","content":"Write one concise user-facing response using only the supplied committed receipts. Correct unsupported commitment claims. Do not select, request, or execute a business action. A local review record is not an external handoff."},
            {"role":"user","content":json.dumps(payload,ensure_ascii=False,default=str)},
        ],temperature=0,max_tokens=700,extra_body={"thinking":{"type":"disabled"}})
        return (result.choices[0].message.content or "").strip()

    def compact_summary(self, previous, messages, state):
        payload={"previous_summary":previous,"new_messages":messages,"validated_state":state}
        for attempt in range(2):
            response=self._call(messages=[{"role":"system","content":SUMMARY_SYSTEM},{"role":"user","content":"Return json: "+json.dumps(payload,ensure_ascii=False,default=str)}],response_format={"type":"json_object"},temperature=0,max_tokens=800,extra_body={"thinking":{"type":"disabled"}})
            try:
                return RollingSummary.model_validate_json(response.choices[0].message.content or "").summary
            except (ValueError,ValidationError) as exc:
                if attempt: raise ValueError("Summary compaction returned invalid structured output") from exc
        return previous

    @staticmethod
    def _context(state):
        if state.get("_model_context"):
            return state["_model_context"]
        return {key: state.get(key) for key in (
            "conversation_id", "input", "participants", "lead_stage", "constraints", "facts", "active_listing",
            "risks", "open_questions", "channel_consents", "channel_preferences", "pending_proposal",
            "pending_confirmations", "summary", "recent_messages", "last_search_presented", "last_search_results",
            "search_results", "channel_id", "channel_context", "tool_result", "model_error",
            "semantic_update", "semantic_status", "verification_requests", "listing_selection", "offer_result", "last_relayed_offer", "pending_offer_candidate", "action_receipts",
        )}

    def __call__(self, state):
        current = state.get("input", {})
        context = self._context(state)
        messages = [
            {"role": "system", "content": ACTION_SYSTEM},
            {"role": "user", "content": "Current conversation context and memory: " + json.dumps(context, ensure_ascii=False, default=str)},
        ]
        if state.get("tool_result") and state.get("model_tool_call"):
            call = state["model_tool_call"]
            messages.extend([
                {"role": "assistant", "tool_calls": [{"id": call["id"], "type": "function", "function": {"name": call["name"], "arguments": json.dumps(call["arguments"], ensure_ascii=False)}}]},
                {"role": "tool", "tool_call_id": call["id"], "content": json.dumps(state["tool_result"], ensure_ascii=False, default=str)},
            ])
        response = self._call(
            messages=messages, tools=FUNCTIONS, tool_choice="auto", parallel_tool_calls=False,
            temperature=0.2, max_tokens=900, extra_body={"thinking": {"type": "disabled"}},
        )
        message = response.choices[0].message
        calls = message.tool_calls or []
        if len(calls) > 1:
            raise ValueError("Only one tool call is accepted per model round")
        if calls:
            call = calls[0]
            name = call.function.name
            if name not in TOOL_MODELS:
                raise ValueError("Unsupported model tool")
            provider_args = json.loads(call.function.arguments)
            raw_args = dict(provider_args)
            metadata = {key: raw_args.pop(key, None) for key in ("decision_reason", "evidence")}
            args = TOOL_MODELS[name].model_validate(raw_args).model_dump(mode="json", exclude_none=True)
            call_id = call.id or f"call-{state.get('turn', 0)}-{state.get('tool_rounds', 0)}"
            state["model_tool_call"] = {"id": call_id, "name": name, "arguments": provider_args}
            state["tool_request"] = {"name": name, "args": {**args, **{key: value for key, value in metadata.items() if value is not None}}}
            state["last_response"] = "Mình đang kiểm tra thông tin phù hợp."
            evidence = metadata.get("evidence") or [current.get("message_id")]
            state["next_best_action"] = {"type": name, "reason": metadata.get("decision_reason") or "Model selected a tool using current conversation context", "evidence": evidence}
        else:
            state["tool_request"] = None
            state["last_response"] = message.content or "Model returned no reply. Please try again."
            state["next_best_action"] = {"type": "respond", "reason": "Model chose a conversational response", "evidence": [current.get("message_id")]}
        return state


def load_env_file(path=".env"):
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value

# Memory strategy

HaiBanhMate keeps raw logs, structured memory and a rolling summary separately. `Runtime.build_model_context` retrieves a bounded view for both semantic extraction and action selection. LangGraph's SQLite checkpoint is the current conversation state; event and marketplace tables in the same SQLite database retain audit and action records.

| Memory | What is stored | Where and how it changes |
|---|---|---|
| Raw logs | Every buyer/seller input, assistant response with audience and channel, provider tool request and result, applied state update, handoff, feedback, and model/tool/summary error | Append-only `events` rows in SQLite. A message can be retrieved by `(conversation_id, message_id)` with `Storage.message_by_id`. Compaction never deletes these rows. Consent, proposal, confirmation, bridge and booking tables retain transactional records and history. |
| Structured memory | Current buyer constraints/preferences; separate target and hard cap; source-linked current facts; active listing and seller; search results presented; typed pending offer candidate with listing/seller/amount/source/version/question reference; open questions and unresolved risks; context-scoped consent/refusal; current proposal and confirmations; tool-owned channel/booking IDs; stage, next action and feedback references | LangGraph `SqliteSaver` checkpoint keyed by stable `conversation_id`. New validated updates replace the current value for a field; a superseded value is not kept as current state. The old source and transition remain in raw events and any related business record. |
| Rolling summary | Durable choices considered and rejected, reasons, decisions, unresolved objections/questions and older context needed for references | A `summary` field in the checkpoint, updated by DeepSeek JSON output from the prior summary, messages being compacted and selected validated facts/commitments. It is context only; structured state and transaction rows control current decisions. |

## Retrieval and compaction

`Runtime.build_model_context(state)` is used by `update_state` and `agent`. It includes the trusted current message and actor metadata, selected structured state, summary, the latest 24 recent conversation messages, the latest presented listings, and source messages referenced by current facts/commitments when those messages are outside the recent window. It reads only those cited messages from the raw log; it does not load the full event history. The current message appears once in context. A follow-up after a tool call appends the original provider `assistant.tool_calls` message and its matching `tool` result message so the provider history remains valid.

When `len(recent_messages) > MEMORY_RECENT_WINDOW` (default 10), the LLM summarizes all but the most recent `max(2, window // 2)` messages, then those old messages are removed from the checkpoint's recent window. SQLite raw messages and events remain intact. On failure, the old summary and full recent window are kept, `summary_status` becomes `failed`, and a `MODEL_ERROR` event is written; the next eligible turn retries compaction. Without an available model, compaction remains pending and recent messages are retained. Successful retry sets status to `ready` and clears the prior summary error.

The prompts identify structured memory as authoritative. Summary or retrieved old evidence can explain how a value changed, but cannot reinstate an older budget, refusal, proposal or confirmation. In particular, a new consent or proposal confirmation must cite the current actor's current message; historical evidence is never enough to create a new commitment.

A pending offer candidate is current structured memory, so compaction retains its exact amount and scope instead of reconstructing it from old conversational text. Its buyer source and assistant clarification question are cited evidence in context. A short answer is interpreted by the model and must bind to the matching candidate ID and question reference; changing the listing/amount or withdrawing supersedes that candidate. Seller acknowledgment and later decision are durable offer records, with buyer-facing local notifications retained in structured state and raw events.

## Example across a long conversation

1. Buyer says the hard cap is 26M VND. The current checkpoint stores `buyer_budget_vnd=26000000` and a source-linked `buyer_budget_cap` fact.
2. After more chat, the buyer raises the cap to 28M. The current constraint and fact are replaced with 28M and the new message ID. The 26M message remains in SQLite raw history, but it is no longer a current budget source.
3. The buyer chooses `LEAD19`; both sides grant channel consent; the buyer proposes a viewing. Later the buyer refuses that current proposal. The active listing and proposal remain scoped to `LEAD19`, while the latest confirmation state is `refused`.
4. With `MEMORY_RECENT_WINDOW=4`, the long scenario in `tests/test_memory_strategy.py` compacts the rolling summary at least twice. It verifies 28M remains current, the newer refusal and proposal/listing scope survive, the original 26M message is retrievable by ID, and the same lead continues after reopening the SQLite database. `python -m eval.memory_smoke --mode offline` records the equivalent test-double run; `--mode live` uses DeepSeek in a temporary database.

## Limits

Recent conversation is capped at 24 messages in model context, with older context available only through the summary and source IDs referenced by current structured memory. Raw logs are retained for audit, but the model does not search them semantically. The summary can omit nuance or fail; in either case, structured state and cited raw records remain authoritative, and failed compaction keeps the recent window for retry. Very old facts that have been deliberately superseded remain auditable but are not promoted into current memory.

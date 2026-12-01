# VuCar Marketplace Agent MVP

Local two-sided motorbike marketplace chat: search seeded listings, inspect a chosen bike, connect buyer and seller with separately recorded consent, and book a viewing only after both participants confirm the same proposal. Conversion uplift is a hypothesis; the historical logs contain no booking outcomes.

## Run

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # set a valid DEEPSEEK_API_KEY; keep .env private
streamlit run app.py
```

The UI lets the demo operator select buyer or seller, send role-specific messages, inspect state/events, resolve local handoffs and record feedback. After a bridge exists, the selected role can send messages to the shared simulated channel. No real marketplace messages or phone numbers are sent.

The c1, c2 and c3 demo scenarios preload their source transcript as read-only context labeled **demo history**. Each scenario selection creates a unique run ID that is kept in the URL across refreshes; **Bắt đầu lượt thử mới** creates a clean isolated run. This keeps the source fixture separate from messages added while testing and from other runs. Imported mixed-role transcript is not evidence of a shared channel.

## Verify and evaluate

```bash
python -m pytest -q
python eval/run.py --mode offline
python eval/run.py --mode live
python eval/semantic_eval.py --mode live
python eval/live_journey.py  # unseeded live seven-message journey; needs local credential
python eval/happy_path.py
python eval/memory_smoke.py --mode offline
python eval/export_schemas.py
```

`eval/run.py --mode live` evaluates each new checkpoint action with the configured DeepSeek model after importing only that checkpoint's source prefix. `eval/semantic_eval.py --mode live` evaluates 14 predeclared semantic cases and model-selected actions. Offline replay uses an explicitly labeled deterministic test double, requires no API credentials and is not a production policy. All modes call the same `Runtime` graph used by the UI. Each case gets a separate temporary SQLite database and stable graph thread ID.

The frozen HaiBanhMate Evaluation Pack is a separate, exact-transcript evaluation. Validate it with `python HaiBanhMate_Evaluation_Pack/validate_pack.py --repo "$PWD"`, run its P0 live baseline with `python -m eval.pack_runner --mode live`, and use `--mode offline` or `--mode offline_fault` for explicitly labeled double/fault checks. Per-attempt metadata, raw observations and reports are written under `eval/pack_runs/`. The specification, adapter mapping, execution results and observed playbacks are documented in [HaiBanhMate_Evaluation_Pack](HaiBanhMate_Evaluation_Pack/README.md), [report](HaiBanhMate_Evaluation_Pack/report.md), and [presentation cases](HaiBanhMate_Evaluation_Pack/presentation_cases.md). Review remains pending wherever no independent semantic reviewer scored the captured behavior.

## Architecture and persistence

`marketplace/graph.py` owns the four-node LangGraph flow: `update_state → agent → execute_tools → finalize` (the graph may loop through `agent` and `execute_tools` up to the configured per-turn bound). `Runtime.invoke` is the shared UI/test entry point. One DeepSeek JSON-mode call in `update_state` proposes a Pydantic `SemanticUpdate`; the backend validates its sources, actors, scopes and IDs before applying state. The agent then chooses a response or one of five provider-native tools. After every tool result, the model can choose another tool within the bound. Tool calls and matching results use the provider's Chat Completions format. The backend independently validates IDs, channel/consent scope, current proposal, availability, review holds, timezone, idempotency and transaction outcomes.

LangGraph's `SqliteSaver` checkpoint is the single authoritative current lead state. Its connection and the app records connection use the same SQLite file. Current facts are not duplicated in a second `leads` snapshot table. The app database separately stores raw event history and transactional consent, bridge, current proposal, confirmations, bookings, local handoffs and feedback. Stable `conversation_id` is the checkpoint `thread_id`. Use `Runtime.get_state(conversation_id)` for the current state.

The two connections serialize writes through SQLite. A semantic update starts with `BEGIN IMMEDIATE` before reading mutable business records, so a concurrent checkpoint cannot make that transaction's snapshot stale. A busy/locked transaction is rolled back and retried as a whole at most three times. Raw input is logged before semantic application; storage failures have a separate status/event from model failures. This is a small local SQLite design, not a multi-process throughput guarantee.

Consent records are scoped to `(conversation_id, buyer_id, seller_id, listing_id)`; the active `channel_id` carries the same context. Switching listings detaches the old channel, clears the active proposal/confirmations and loads consent for the newly selected seller/listing. Existing bridge and booking rows remain in history. A completed booking is shown under historical bookings when the lead moves to another listing; it is not cancelled. Legacy SQLite consent rows do not contain enough information to infer a safe scope, so they are retained in `consents_legacy` and require fresh scoped consent. On first state read, a checkpoint channel without matching scoped consent is detached; its bridge remains in history.

## Memory strategy

The app keeps three forms of memory: append-only raw SQLite events for messages/actions/results/errors; current source-linked structured facts and commitments in the LangGraph SQLite checkpoint and transactional tables; and an LLM rolling summary for older decisions and unresolved context. `Runtime.build_model_context` combines trusted current input, structured memory, summary, recent messages and cited source messages from raw logs without loading the whole event history. Current structured values override history, so an earlier budget or consent cannot replace a newer one. Summary compaction keeps raw logs intact; failures retain the old summary and full recent window for retry. See [docs/memory-strategy.md](docs/memory-strategy.md) for storage fields, retrieval behavior, two-compaction/restart checks and an end-to-end 26M-to-28M example.

## Tool and booking rules

- Search filters available fixture listings and keeps current brand, model, year, place and budget criteria. Hard cap is enforced in the backend even if the model suggests a wider range. Each nonblank search keyword must match an actual listing ID, brand, model, year, location or paperwork value (AND semantics). Matching is case-insensitive, strips accents and treats `đ` as `d`; HCM/Sài Gòn/Ho Chi Minh aliases are supported. Unsupported or unknown terms yield an empty result rather than a claimed match.
- Listing selection comes from a unique fixture match, explicit result choice or successful detail result. Ambiguous references remain questions; a mention price never overwrites buyer budget.
- Bridge creation accepts only a listing ID from the model. Backend checks active listing/seller association and current buyer and seller consent rows; model-provided consent booleans are not accepted.
- Message meaning, paraphrase, negation, listing reference, consent/confirmation and next action are model decisions. There is no production regex/keyword policy fallback. Consent statuses distinguish unchanged, affirmative, negative, deferred, conditional and unclear; platform chat, intermediary preference, private contact and viewing confirmation are separate scopes. If model credentials are unavailable or structured output fails, the turn is saved and reported as unavailable/failed without applying a deterministic agent response. Pattern matching cannot guarantee perfect handling of sarcasm, contradictory context or novel language; backend scope and record checks prevent a model proposal alone from creating an unauthorized bridge or booking.
- Listing references resolve by explicit listing ID, then unique model/year/price, then an unambiguous ordinal in the latest search results. A mismatch between a named vehicle and ordinal asks the buyer to clarify and preserves the active listing. A negative selection cannot choose an item.
- Appointment proposal time must be a future ISO timestamp with timezone and must have a specific place. Confirmations are participant-role messages scoped to the current listing/time/place proposal. Changing any proposal element clears both confirmations.
- If the buyer requests a viewing before a current shared listing channel exists, the runtime keeps a valid time/place proposal and asks for explicit chat consent. It waits for consent from both participants before opening the channel; the pending proposal still needs confirmation from both before booking.
- Booking checks channel ownership, channel listing, retained channel consent, listing availability, unresolved paperwork handoffs and matching confirmations. Bridge/booking keys are stable and SQLite-unique. A retry returns an existing record; if a commit was followed by a lost response, the graph reconciles before reporting a failure.
- A fixture with unresolved paperwork has a pending local review hold. The Streamlit inspector simulates review resolution; no external staff workflow is implemented.
- Feedback records the turn, state version, action, correction and reported outcome.
- A buyer's explicit, source-linked price proposal for a known available listing is relayed once as a private seller-facing message in this local demo. The proposal is stored in the `offers` table with a unique conversation/listing/amount key, so a repeat “chuyển lời” can be acknowledged without asking for the price or delivery method again. It does not change the buyer's search budget, imply seller acceptance, open a shared channel or share contact details. The seller sees the simulated message by choosing the seller role; no external message is sent. A hypothetical price or an unidentifiable listing still needs clarification.
- The model classifies a seller reply as acknowledgment, acceptance, decline or counteroffer. An acknowledgment leaves the offer open for a later decision. A counter is a separate seller proposal, not buyer agreement. Applicable responses create one private buyer-facing local-demo notification per offer/status. Neither acceptance nor acknowledgment completes a sale, opens a bridge or confirms a viewing.
- If the assistant asks whether to relay one identified buyer offer, it stores a typed candidate with listing, seller, amount, source, version and question reference. The model may interpret a contextual short answer as authorization only for that current candidate; backend scope/evidence checks still apply. A listing/amount change or withdrawal invalidates or supersedes it. The candidate survives checkpoint restart and summary compaction. Search budgets never supply a missing offer amount.

Fixture facts not present in the source chat are labeled in `data/metadata.json` and `data/listings.json`. Historical mixed-role logs are treated as local operator context; their presence does not establish a shared channel or consent. See `docs/decision-log.md` for implementation decisions and `eval/report.md` for observed counts, examples and limitations.

## Secrets and limits

Set `DEEPSEEK_API_KEY` and optionally `DEEPSEEK_MODEL=deepseek-flash` in `.env`. `.env` and SQLite databases are ignored by Git. Provider credentials, network, JSON-mode validity and tool-call compatibility can fail; the app reports model unavailable/turn failed and does not silently fall back to keyword logic. Tool limits can leave a clearly marked pending action. The seeded data, role selector, direct channel, local review and booking are simulated. Payments, legal verification, external messaging, staff notification, authentication, cancellation and rescheduling are outside this MVP. The current tested environment uses Python 3.13.5, LangGraph 1.2.24, langgraph-checkpoint-sqlite 3.1.3, Pydantic 2.14.4, OpenAI SDK 2.54.0, Streamlit 1.67.0, pytest 8.4.2 and jsonschema 4.26.0.

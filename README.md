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

## Verify and evaluate

```bash
python -m pytest -q
python eval/run.py --mode offline
python eval/run.py --mode live
python eval/semantic_eval.py --mode live
python eval/happy_path.py
python eval/export_schemas.py
```

`eval/run.py --mode live` evaluates each new checkpoint action with the configured DeepSeek model after importing only that checkpoint's source prefix. `eval/semantic_eval.py --mode live` evaluates 14 predeclared semantic cases and model-selected actions. Offline replay uses an explicitly labeled deterministic test double, requires no API credentials and is not a production policy. All modes call the same `Runtime` graph used by the UI. Each case gets a separate temporary SQLite database and stable graph thread ID.

## Architecture and persistence

`marketplace/graph.py` owns the four-node LangGraph flow: `update_state → agent → execute_tools → finalize` (the graph may loop through `agent` and `execute_tools` up to the configured per-turn bound). `Runtime.invoke` is the shared UI/test entry point. One DeepSeek JSON-mode call in `update_state` proposes a Pydantic `SemanticUpdate`; the backend validates its sources, actors, scopes and IDs before applying state. The agent then chooses a response or one of five provider-native tools. After every tool result, the model can choose another tool within the bound. Tool calls and matching results use the provider's Chat Completions format. The backend independently validates IDs, channel/consent scope, current proposal, availability, review holds, timezone, idempotency and transaction outcomes.

LangGraph's `SqliteSaver` checkpoint is the single authoritative current lead state. Its connection and the app records connection use the same SQLite file. Current facts are not duplicated in a second `leads` snapshot table. The app database separately stores raw event history and transactional consent, bridge, current proposal, confirmations, bookings, local handoffs and feedback. Stable `conversation_id` is the checkpoint `thread_id`. Use `Runtime.get_state(conversation_id)` for the current state.

Consent records are scoped to `(conversation_id, buyer_id, seller_id, listing_id)`; the active `channel_id` carries the same context. Switching listings detaches the old channel, clears the active proposal/confirmations and loads consent for the newly selected seller/listing. Existing bridge and booking rows remain in history. A completed booking is shown under historical bookings when the lead moves to another listing; it is not cancelled. Legacy SQLite consent rows do not contain enough information to infer a safe scope, so they are retained in `consents_legacy` and require fresh scoped consent. On first state read, a checkpoint channel without matching scoped consent is detached; its bridge remains in history.

State keeps source-linked facts, budget target vs. hard cap, current listing, separate seller ask, channel consent/refusal, next action (`type`, reason, evidence), lead stage, pending proposal/confirmations and `state_version`. The raw event log retains input and assistant response/audience/channel across summary compaction. Older turns are compacted by the same LLM from the previous rolling summary and newly compacted messages; a failed summary call retains existing summary and full recent messages. Run with `MEMORY_RECENT_WINDOW=4` to exercise compaction quickly.

## Tool and booking rules

- Search filters available fixture listings and keeps current brand, model, year, place and budget criteria. Hard cap is enforced in the backend even if the model suggests a wider range.
- Listing selection comes from a unique fixture match, explicit result choice or successful detail result. Ambiguous references remain questions; a mention price never overwrites buyer budget.
- Bridge creation accepts only a listing ID from the model. Backend checks active listing/seller association and current buyer and seller consent rows; model-provided consent booleans are not accepted.
- Message meaning, paraphrase, negation, listing reference, consent/confirmation and next action are model decisions. There is no production regex/keyword policy fallback. Consent statuses distinguish unchanged, affirmative, negative, deferred, conditional and unclear; platform chat, intermediary preference, private contact and viewing confirmation are separate scopes. If model credentials are unavailable or structured output fails, the turn is saved and reported as unavailable/failed without applying a deterministic agent response. Pattern matching cannot guarantee perfect handling of sarcasm, contradictory context or novel language; backend scope and record checks prevent a model proposal alone from creating an unauthorized bridge or booking.
- Listing references resolve by explicit listing ID, then unique model/year/price, then an unambiguous ordinal in the latest search results. A mismatch between a named vehicle and ordinal asks the buyer to clarify and preserves the active listing. A negative selection cannot choose an item.
- Appointment proposal time must be a future ISO timestamp with timezone and must have a specific place. Confirmations are participant-role messages scoped to the current listing/time/place proposal. Changing any proposal element clears both confirmations.
- Booking checks channel ownership, channel listing, retained channel consent, listing availability, unresolved paperwork handoffs and matching confirmations. Bridge/booking keys are stable and SQLite-unique. A retry returns an existing record; if a commit was followed by a lost response, the graph reconciles before reporting a failure.
- A fixture with unresolved paperwork has a pending local review hold. The Streamlit inspector simulates review resolution; no external staff workflow is implemented.
- Feedback records the turn, state version, action, correction and reported outcome.

Fixture facts not present in the source chat are labeled in `data/metadata.json` and `data/listings.json`. Historical mixed-role logs are treated as local operator context; their presence does not establish a shared channel or consent. See `docs/decision-log.md` for implementation decisions and `eval/report.md` for observed counts, examples and limitations.

## Secrets and limits

Set `DEEPSEEK_API_KEY` and optionally `DEEPSEEK_MODEL=deepseek-flash` in `.env`. `.env` and SQLite databases are ignored by Git. Provider credentials, network, JSON-mode validity and tool-call compatibility can fail; the app reports model unavailable/turn failed and does not silently fall back to keyword logic. Tool limits can leave a clearly marked pending action. The seeded data, role selector, direct channel, local review and booking are simulated. Payments, legal verification, external messaging, staff notification, authentication, cancellation and rescheduling are outside this MVP.

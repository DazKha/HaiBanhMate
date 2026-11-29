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
python eval/happy_path.py
python eval/export_schemas.py
```

`eval/run.py --mode live` evaluates each new checkpoint action with the configured DeepSeek model after importing only that checkpoint's source prefix. Offline is deterministic and requires no API credentials. Both modes call the same `Runtime` state normalizer and action policy used by the UI. Each checkpoint gets a separate temporary SQLite database and stable graph thread ID.

## Architecture and persistence

`marketplace/graph.py` owns the four-node LangGraph flow: `update_state → agent → execute_tools → agent/finalize`. `Runtime.invoke` is the shared UI/test entry point. DeepSeek uses the OpenAI-compatible Chat Completions API and code-defined JSON schemas for exactly five tools. At most one tool call is accepted per model turn; calls and results are paired as provider tool messages before the follow-up model response. The backend validates every request independently of model output.

LangGraph's `SqliteSaver` checkpoint is the single authoritative current lead state. Its connection and the app records connection use the same SQLite file. Current facts are not duplicated in a second `leads` snapshot table. The app database separately stores raw event history and transactional consent, bridge, current proposal, confirmations, bookings, local handoffs and feedback. Stable `conversation_id` is the checkpoint `thread_id`. Use `Runtime.get_state(conversation_id)` for the current state.

State keeps source-linked facts, budget target vs. hard cap, current listing, separate seller ask, channel consent/refusal, next action (`type`, reason, evidence), lead stage, pending proposal/confirmations and `state_version`. The raw event log retains input and assistant response/audience/channel across summary compaction. Rolling summary appends newly compacted history to the prior summary. Run with `MEMORY_RECENT_WINDOW=4` to exercise compaction quickly.

## Tool and booking rules

- Search filters available fixture listings and keeps current brand, model, year, place and budget criteria. Hard cap is enforced in the backend even if the model suggests a wider range.
- Listing selection comes from a unique fixture match, explicit result choice or successful detail result. Ambiguous references remain questions; a mention price never overwrites buyer budget.
- Bridge creation accepts only a listing ID from the model. Backend checks active listing/seller association and current buyer and seller consent rows; model-provided consent booleans are not accepted.
- Appointment proposal time must be a future ISO timestamp with timezone and must have a specific place. Confirmations are participant-role messages scoped to the current listing/time/place proposal. Changing any proposal element clears both confirmations.
- Booking checks channel ownership, channel listing, retained channel consent, listing availability, unresolved paperwork handoffs and matching confirmations. Bridge/booking keys are stable and SQLite-unique. A retry returns an existing record; if a commit was followed by a lost response, the graph reconciles before reporting a failure.
- A fixture with unresolved paperwork has a pending local review hold. The Streamlit inspector simulates review resolution; no external staff workflow is implemented.
- Feedback records the turn, state version, action, correction and reported outcome.

Fixture facts not present in the source chat are labeled in `data/metadata.json` and `data/listings.json`. Historical mixed-role logs are treated as local operator context; their presence does not establish a shared channel or consent. See `docs/decision-log.md` for implementation decisions and `eval/report.md` for observed counts, examples and limitations.

## Secrets and limits

Set `DEEPSEEK_API_KEY` and optionally `DEEPSEEK_MODEL=deepseek-flash` in `.env`. `.env` and SQLite databases are ignored by Git. If credentials or network fail, the turn falls back to local deterministic policy and shows a sanitized model error. The seeded data, role selector, direct channel, local review and booking are simulated. Payments, legal verification, external messaging, staff notification, authentication, cancellation and rescheduling are outside this MVP.

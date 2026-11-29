# VuCar Marketplace Agent MVP

A local prototype for helping motorbike buyers find a listing, handle objections, establish a consented buyer–seller chat, and coordinate a viewing. Conversion improvement is a hypothesis; the included historical conversations do not establish outcomes.

## Run locally

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

Model configuration: set `DEEPSEEK_API_KEY` and `DEEPSEEK_MODEL=deepseek-flash` in `.env` (see `.env.example`). With a key present, the graph uses DeepSeek Chat Completions through its OpenAI-compatible API and supports model-selected search, listing detail and local handoff tools. When no key is configured, it uses the deterministic offline fallback. Model/network errors are recorded on the lead and the offline fallback keeps the chat usable. SQLite files and secrets are local and ignored by Git.

Replay the eight historical prefixes and run deterministic checks:

```bash
python -m pytest -q
python eval/run.py
```

## Architecture and memory

`marketplace/graph.py` defines a LangGraph four-node flow: `update_state → agent → execute_tools → agent/finalize`. The same `Runtime.invoke` entry point serves Streamlit and replay. Current facts and stages are stored as a structured JSON lead snapshot in SQLite; the `events` table preserves raw messages, tool calls/results and handoffs; a rolling summary keeps older context when the recent message window is compacted. Graph thread IDs equal conversation IDs. Listing fixtures live in `data/listings.json`; bridge and booking records are durable SQLite rows.

The five mock tools and their exported request schemas are in `marketplace/tools.py` and `schemas/tool_schemas.json`. The state shape is defined in `marketplace/schemas.py` and exported to `schemas/state_schema.json`. App identities, direct messages and booking are simulated. No external messages are sent, and no private phone number is shared.

## Policies and limits

- Budget is buyer-owned; seller ask is separate. Facts cite a source message and remain reported unless verified by fixture.
- Listing search filters available fixtures and does not silently relax price or other provided constraints.
- A bridge requires listing/seller match and both participants' channel consent. Repeating the same bridge request reuses its channel.
- A booking requires the same listing/time/place proposal confirmed by buyer and seller. Duplicate retries return the existing booking.
- A paperwork concern creates a durable local handoff. In this demo, a listing with unresolved paperwork review must not be booked; external staff review is not implemented.
- Historical mixed-role transcripts are visible to the local demo operator only. Their presence does not prove channel visibility or consent. See `data/metadata.json`.

Payments, deposits, legal verification, real messaging, external staff notification, cancellation/rescheduling, concurrent negotiations and production authentication are out of scope. The current offline policy is intentionally small; it is not legal, safety or marketplace eligibility advice.

## Evaluation status

`eval/cases.jsonl` labels eight prefixes from the original 17 messages; `eval/run.py` isolates each case in a temporary SQLite database. The current report is a deterministic state-extraction smoke run, not a measured model action-quality benchmark. A configured live OpenAI adapter and live-model run remain pending. See `eval/report.md` and `docs/decision-log.md` for actual observed counts and limits.

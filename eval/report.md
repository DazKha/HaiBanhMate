# Evaluation report

Run date: 2026-11-29. Python 3.13.5; LangGraph 1.2.24, Pydantic 2.14.4 (installed in the local `.venv`). Prompt version: deterministic `marketplace.graph.Runtime.agent` policy v0 (no LLM prompt). This is an offline fixture/state replay, not a live-model benchmark.

## Eight historical prefixes

`python eval/run.py` replayed all eight prefixes in isolated temporary databases. Expected-state checks: **7/8 met** for the fields the report currently extracts. The c1-m7 seller ask is present in raw event/fact state but the initial report omitted facts, so the actual extractor reported it missing; this is an evaluation-reporting defect, not evidence that the raw fact was lost. Allowed-action accuracy and model commitment violations were **not measured** because the offline policy does not produce a typed action record for every case. No historical transcript establishes a successful tool call or participant consent.

| Checkpoint | Expected | Observed | Interpretation |
|---|---|---|---|
| c1 m1 | 25M budget | 25M reported | Parsed target and kept source-linked fact |
| c1 m5 | 26M cap | 26M; Honda/Yamaha; year >=2020 | Latest budget overwrote earlier target |
| c1 m7 | 32M seller ask | 32M in source-linked facts | Ask remains distinct from buyer cap; evaluation projection needs correction |
| c2 m2 | paperwork review pending | pending with seller message ID | Correctly treated as reported risk |
| c2 m3 | paperwork review pending | pending | Buyer concern retained as open question |
| c2 m5 | review remains pending | pending, duplicate evidence entries | Correct hold signal; risk deduplication is a follow-up |
| c3 m2 | direct preference | raw message retained; no structured preference field | Next change: add seller channel preference extraction |
| c3 m5 | no phone consent | no consent field; agent policy response protects phone data | Next change: persist explicit consent/refusal state |

The run produced 8 case records and 46 events across isolated cases. These small historical samples support inspection only. The system did not establish an actual booking from these conversations.

## Regression checks

`python -m pytest -q`: **5 passed**. Checks cover hard-budget filtering, bridge consent and idempotency, matching two-party proposal confirmation, duplicate booking, lead-state restart persistence, and sold-listing exclusion. The suite does not yet cover failed-tool injection, timezone validation, changed-proposal invalidation, or an end-to-end synthetic booking replay.

## Iteration

The first replay attempt exposed a LangGraph loop: a completed search request remained in graph state, so routing repeated indefinitely. The tool node now clears `tool_request` before returning. Replay then completed all eight cases. A state-contract issue also surfaced because graph keys were not declared in the TypedDict; the contract now includes graph input, tool request and result fields.

## Pending verification

No OpenAI API key was supplied, and the current MVP's action policy is deterministic; a real OpenAI structured-output/tool-calling adapter and live-model run remain unimplemented. The Streamlit health endpoint smoke check returned `ok`; a full browser interaction and synthetic happy-path booking have not been tested. Do not present the current report as proof of LLM behavior or completed booking journey.

## Live DeepSeek smoke run (2026-11-29)

After the project `.env` was made available, a direct `deepseek-flash` request returned successfully. The first graph smoke run revealed DeepSeek returning an inline `<tool_call>` marker with provider-specific argument names; the adapter now requests non-thinking mode, parses that marker defensively, maps `brands`/`max_price_vnd` into the local search schema, and disables further tool calls after a result. A fresh live graph run completed with no model error, made one `search_listings` tool call for Honda/HCM/26M, returned `VISION20` (23.5M) and `LEAD19` (21M), and generated a Vietnamese response based on those results. It ran against a temporary database; no demo lead data was written.

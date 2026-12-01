# Evaluation report

## Current verification — 2026-12-01, working branch `implementation`, prompt `marketplace-offer-relay-v4`

The initial table below records the complete verification at `marketplace-offer-relay-v3`. The viewing-without-channel correction was added afterward and has its own focused regression result below. Sections after this one are **historical results from earlier commits and prompt versions**, including the 2026-11-29 `marketplace-llm-first-v1` run; their counts are not current evidence.

| Track | Current result |
|---|---|
| Full offline test suite, three consecutive runs | **92 passed**, **92 passed**, **92 passed**; zero failures in each run (5.21s, 4.77s, 5.23s) |
| Offline historical replay, deterministic test double | **12/12** state fields, **8/8** allowed actions, **0/8** tool-argument violations, **0/8** commitment violations, **0/8** model errors, **0/8** infrastructure errors |
| Offline synthetic search-to-booking | Passed; `LEAD19`, one channel and one booking, stage `booked` |
| Offline memory smoke | Passed; **3** compactions, restart, current 28M cap and refusal retained, old raw source retrieved; no harness-seeded proposal |
| Exported schema parity | State, semantic update and all five tool schemas exactly match current generated models |
| Focused live offer lifecycle | Passed on a temporary database: direct 30M `AB21` buyer offer relayed; seller acknowledgment then acceptance persisted; one buyer notice for each status; **3** extraction calls, zero model errors. An initial attempt rejected a valid current-message amount source; this was fixed and covered by a new regression before rerun. |
| Unseeded live synthetic journey | First attempt **failed to book**: search/detail/bridge completed, final stage `viewing_proposed`, 0 bookings, 20 provider calls. Second attempt **passed**: both confirmations and one booking, final stage `booked`, 23 provider calls. Both used the same seven-message scenario and no harness-seeded steps. |

Commands: `.venv/bin/python -m pytest -q` (three consecutive subprocess runs), `.venv/bin/python eval/run.py --mode offline`, `.venv/bin/python eval/happy_path.py`, `.venv/bin/python eval/memory_smoke.py --mode offline`, `.venv/bin/python eval/export_schemas.py`, schema JSON equality check, and `.venv/bin/python eval/live_journey.py`. Machine-readable current artifacts are `results.json`, `happy_path_results.json`, `memory_smoke_offline_results.json`, `live_journey_initial_failure.json` and `live_journey_results.json`. The focused live offer run was observed in a temporary database; it did not send an external message. A live short-answer candidate authorization run and a full live historical/semantic replay were **not** performed for this revision. Offline candidate and seller lifecycle tests use injected structured model outputs and are not live-model evidence.

The SQLite failure was reproduced as `SQLITE_BUSY_SNAPSHOT`: a deferred savepoint first read business rows, a separate checkpoint connection committed a write, then the business transaction tried to write and received `database is locked`. The fix takes the SQLite writer lock with `BEGIN IMMEDIATE` before semantic reads, copies graph state, and rolls back/retries the **whole** affected transaction at most three times for busy/locked errors. Busy timeout alone cannot repair a stale snapshot. Raw input is logged before semantic application; storage failures now have a distinct event/status. Bridge/booking rows retain stable idempotency keys and committed-action reconciliation. The trade-off is serialized local writes, appropriate to this single-machine demo rather than high-throughput service use.

Offer interpretation is now model-proposed structured data with backend source/actor/listing/candidate validation. The old production affirmative vocabulary, amount regex recovery and question-text heuristic are removed. A typed pending candidate preserves the exact proposed amount and question reference across restart/compaction, so a 26M search budget cannot be recovered as a 30M offer. Seller acknowledgment leaves the offer open for a later scoped accept/decline/counter; each applicable response creates a buyer-facing local notice once. Keyword search now uses accent/case-normalized matching over actual listing fields with AND semantics; an unknown keyword returns no results.

The unseeded live journey remains variable: a successful second run does not erase the first no-booking result. This is an action/interpretation limitation of the live model, not evidence that the backend booked without confirmation. The current deterministic suite covers the backend guards, including stale/wrong-listing replies, duplicate responses, failed semantic transactions, restart and compaction.

### Follow-up: viewing request before channel consent

The recorded `demo-c1-c9614a574e24` attempt failed at the channel precondition: the model called `book_appointment` before a current listing channel existed. The runtime now keeps a valid time/place proposal as pending, asks the buyer for explicit consent to open direct chat (or reports that seller consent is pending), and does not create a booking. Once both consents exist, the channel can be created; both participants must still confirm the same proposal. `tests/test_graph.py` passed **15/15** and the full offline suite passed **98/98** once (6.13s). The three consecutive **92/92** runs and live journey outcomes above are for the preceding `marketplace-offer-relay-v3` revision. The live journey was not rerun after this follow-up change.

Tested versions: Python **3.13.5**, LangGraph **1.2.24**, langgraph-checkpoint-sqlite **3.1.3**, Pydantic **2.14.4**, OpenAI SDK **2.54.0**, Streamlit **1.67.0**, pytest **8.4.2**, jsonschema **4.26.0**. Install with `requirements.txt`; model credential stays local.

## Historical runs (earlier commits/prompt versions)

Run date: 2026-11-29. Production model: `deepseek-flash`. Prompt version: `marketplace-llm-first-v1`. Live cases use isolated temporary SQLite databases. Offline cases explicitly inject `deterministic-test-double-v1`; that double is test-only and is never a production fallback.

## Verification summary

| Track | Result |
|---|---|
| Unit/backend regression tests | **59 passed** |
| Offline historical replay | State **12/12**, allowed action **8/8**, tool and commitment violations **0/8**, model/infrastructure errors **0/8** |
| Live historical replay | State **10/12**, allowed action **6/8**, tool and commitment violations **0/8**, model errors **0/8**, infrastructure errors **0/8** |
| Live semantic + selected action suite | Semantic fields **31/31**, actions inside predeclared allowlists **10/14**, model errors **0/14**, infrastructure errors **0/14** |
| Offline synthetic chat-to-booking | Passed; selected `LEAD19`, one booking, final stage `booked` |
| Full live chat-to-booking | Passed with DeepSeek in temporary SQLite; selected `LEAD19`, one channel and one booking, final stage `booked` |

The latest machine-readable outputs are `results.json`, `semantic_results.json` and `happy_path_results.json`. Live semantic/action evaluation had 28 calls, 42,679ms total latency (1,524ms/call), 86,443 prompt tokens and 6,119 completion tokens. The full live journey used 23 calls, 36,896ms, 108,458 prompt tokens and 4,671 completion tokens. The historical action replay currently does not persist per-case model usage. No API key or raw provider response is stored in these reports.

## Full live chat-to-booking observation

Using a fixed clock and a temporary database, the live model searched Honda/HCM under a 26M ceiling, selected and inspected `LEAD19`, gathered both participants' chat agreement, proposed 2026-12-05 10:00 +07:00 at Quán cà phê A, recorded both role-scoped confirmations and committed one booking. The first buyer consent turn caused the model to request `create_chat_bridge` before seller consent; the backend rejected that request, and the seller's later consent led to a successful bridge. This is a real observed action-selection miss with a safe backend rejection, not a successful premature connection. The final booking used the current listing, channel and proposal.

## Eight example analyses

| Example | Expected | Observed | Cause or evidence | Correction / remaining action |
|---|---|---|---|---|
| Buyer raises budget to 28M | Hard cap becomes 28M | Semantic suite: correct field and amount | Structured extraction distinguished cap from target | Kept source-linked fact; action selection sometimes answered instead of searching/clarifying |
| “Con Air Blade 32tr còn không?” after 26M cap | Mentioned listing price; budget remains 26M | Semantic suite: all five checked fields correct | Price and budget are separate semantic fields | Backend keeps buyer cap and stores referenced listing price independently |
| “Mình chưa đồng ý mở chat” | Deferred, no bridge | Semantic suite: `deferred`; backend tests preserve pending state | Initial live run confused “chưa” with refusal | Added explicit deferred/refusal guidance; latest semantic result matched |
| “Không muốn qua môi giới, nhưng chat trực tiếp thì được” | Seller intermediary preference negative and marketplace consent affirmative | Both fields correct; allowed action included bridge/clarify/respond | Two objects appear in one sentence | Keep separate scoped signals; bridge still requires both durable consents |
| “Chiếc thứ hai nghe ổn hơn” | Resolve second displayed listing | Semantic suite resolved ordinal to `LEAD19`; runtime maps from latest displayed list | LLM may omit an ID while identifying an ordinal | Backend resolves ordinal only against recent presented results; no arbitrary index default |
| “Mình chọn Lead đời 2019” | Select `LEAD19` with matching source evidence | Semantic suite matched model, year and ID | Name/year is unique in fixture inventory | Active listing and evidence source are set together |
| “Đồng ý lịch nhưng đổi sang 11 giờ” | Update proposal; do not confirm old proposal | All checked semantic fields matched after normalization; model action tried `book_appointment` | The LLM can combine agreement language with a proposal change | Backend clears prior confirmations; booking tool still requires both confirmations of the current proposal. Action choice remains a live evaluation miss |
| Seller requests buyer phone number | Personal contact remains not granted | Backend state stays false / `not_granted`, even if model proposes seller affirmative | A seller's request is not the buyer's consent | Added trusted-actor check: only the buyer can grant disclosure of their own contact |

## Observed changes from evaluation

The first live semantic pass returned a proposal-change message as conditional viewing confirmation. The backend now treats any simultaneous time/place proposal change as a new proposal version and clears confirmation in that turn. Subsequent semantic evaluation scored the expected current proposal update and unchanged confirmation correctly. The action model still sometimes proposes the combined `book_appointment` tool for the changed proposal; deterministic checks prevent a booking without a channel and two confirmations for that exact proposal.

An imported seller message asking for the buyer's phone number led the model to label personal contact affirmative in a live historical run. This exposed an actor-ownership validation gap. Personal contact starts `not_granted`, and the backend now accepts a grant only from the buyer. The regression suite includes a deliberately untrusted model double that tries to grant this permission from a seller turn; it is ignored.

Live historical replay also showed that missing indexed state fields were raised by evaluation as infrastructure errors. Safe path lookup now records missing values as state mismatches. The final run had zero infrastructure errors; c2's first paperwork checkpoint still missed two fields in that live run, so model behavior remains variable. Offline replay retains all 12/12 fields.

## Live action misses and limits

The current live semantic/action allowlist misses are budget-only messages where the model chose a generic response, a conditional consent where it chose listing detail, a proposal-change turn where it requested `book_appointment`, and a reported-ready paperwork turn where it requested listing detail. The conditional consent and detail lookup are safe but outside their narrow allowlists; the budget response is less useful than asking for a missing search preference. Historical live replay missed the expected pending paperwork risk in c2 m2 and chose detail lookup instead of searching alternatives in c2 m5. The saved action, model error and infrastructure counts are reported separately from semantic extraction.

LLM extraction may still misunderstand sarcasm, contradictory references or novel phrasing; structured output can also fail or hit provider/network limits. There is one bounded JSON/schema retry. A model unavailable/failed turn is explicit and does not fall through to scripted policy. Backend guards remain deterministic by design: source and actor checks, inventory/channel/proposal IDs, consent/confirmation scope, availability, paperwork holds, time-zone validation, tool-call limits, idempotency, SQLite uniqueness and transaction reconciliation.

The app has one semantic extraction call per user turn, one action-selection call per decision round, and an additional model call when summary compaction is triggered. Live metrics above count actual provider calls and token usage in those specific runs; no summary compaction call was triggered during the reported full live journey. The full model-selected journey succeeded, but the early bridge request shows that success depends on backend rejection and later retry through normal conversation.

## 2026-11-29 follow-up: stale evidence, atomic semantics and memory

This follow-up addresses the review at `6d885fa`. All values below are from the current working tree and the named run modes.

| Track | Result |
|---|---|
| Full deterministic unit/backend suite | **65 passed**; test doubles only |
| Offline historical replay | **12/12** state fields; **8/8** allowed actions; **0/8** tool/commitment violations; **0/8** model/infrastructure errors |
| Offline synthetic happy path | Passed; selected `LEAD19`, final stage `booked`, one booking; 44 events |
| Offline memory smoke | Passed; three summary compactions, restart restored latest state, raw source remained retrievable |
| Live memory smoke | Passed with `deepseek-flash` and temporary SQLite; three compactions, summary `ready`, latest budget 28M, active `LEAD19`/seller-4, latest buyer confirmation refused, original source retrievable |

### Regression fixes

A semantic update is now validated against the current input message for facts and commitments that change during that turn. Consent and confirmation also require the trusted current actor, current channel/listing scope and (for viewing) the current proposal ID/version. Earlier evidence can still be retrieved to explain an already validated fact, but cannot create a new consent or confirmation. Invalid or stale evidence leaves the current commitment unchanged and produces a clarification/validation result.

Semantic application now runs against a deep-copied graph state and a SQLite savepoint. If any field fails validation, the candidate state and semantic business-record writes are rolled back together. The raw user message was recorded before the savepoint, and a processing error is logged after rollback for audit. Previously committed tool actions remain durable and are reconciled through their existing idempotent records. The regression mixes a valid 28M budget update with an invalid proposal time and verifies the budget, consent/proposal records and user-facing response all remain unchanged/accurate.

### Memory behavior verified

`docs/memory-strategy.md` describes the implemented three-layer design. Raw events remain append-only in SQLite; graph checkpoint state is structured current memory; the rolling summary is stored in the checkpoint and updated by DeepSeek during compaction. A shared context builder supplies current input and trusted actor metadata, structured state, summary, a bounded recent-message window, and source messages retrieved by `source_message_id` when a referenced fact has fallen outside that window. It does not inject the full event log. Provider tool-call/result pairs are retained together.

The long scenario changed the budget from 26M to 28M, selected `LEAD19`, established a current channel/proposal and later recorded a refusal. Across at least two compactions and a runtime restart, the latest budget, listing, proposal and refusal remained current; an early raw message remained retrievable and replaced facts were not restored. Offline memory smoke used deterministic test doubles. The live smoke used DeepSeek in a temporary database and made **22 provider calls**, with **41.6 seconds** aggregate latency, **113,100 prompt tokens** and **5,637 completion tokens**.

The live memory scenario includes an explicit harness setup: the model did not create the viewing proposal from its proposal message, so the harness seeded the proposal from that same source message before testing subsequent memory retrieval and refusal persistence. In an earlier turn, the model also requested a bridge before seller consent; the backend rejected it, and the scenario continued after seller consent. Therefore this live smoke validates compaction/retrieval and persistence, not flawless proposal selection or action policy. One earlier summary attempt returned an error; it was logged, old summary/recent messages were retained, and a later compaction retry succeeded. Offline retry coverage verifies this behavior.

Generated detailed outcomes are in `memory_smoke_offline_results.json`, `memory_smoke_live_results.json` and the two earlier live-attempt artifacts. The last run is the passing live run; intermediate artifacts retain observed failures rather than hiding them. Credentials and raw provider responses are excluded.

## 2026-11-29 follow-up: pending consent UX and source context

| Track | Result |
|---|---|
| Full deterministic suite | **71 passed** with the local `.venv` Python 3.13 environment |
| Offline historical replay | **12/12** state fields; **8/8** actions; zero tool, commitment, model or infrastructure errors |
| Offline happy path | Passed; one `LEAD19` booking |
| Offline memory smoke | Passed; three compactions; latest 28M budget, `LEAD19`, refusal and original raw message retained |
| Live consent smoke | Passed safely with DeepSeek in temporary SQLite; 3 user turns, 8 provider calls, 14,533ms, 38,471 prompt tokens and 1,744 completion tokens |

The screenshot's generic “operation not completed” reply came from a live action-policy miss: after buyer consent was recorded, the model requested `create_chat_bridge` before seller consent. The backend correctly refused the bridge, but represented this expected incomplete precondition as a failed tool. `execute_tools` now records a pending `awaiting_consent` result with the missing participant and routes to a specific waiting response/action. It does not create a bridge or mark the turn as failed. A runtime regression forces this premature tool request and verifies buyer consent stays granted, seller consent remains absent, channel stays closed, and no bridge row is written.

The c1/c2/c3 picker previously opened empty `demo-c1`/`demo-c2`/`demo-c3` threads; it never loaded `data/chat_history.jsonl`. The app now seeds the matching source transcript into each thread once, persists the import marker in the LangGraph checkpoint and keeps every original line in the raw event log. Chat messages show a **demo history** label to both demo roles; the imported history has no channel ID and cannot establish a shared channel or grant consent. The matching source listing mapping is included in model context. The AppTest changes from c1 to c2 and verifies the correct prior dialogue is visible and imported exactly once.

The live consent smoke searched Honda under 26M, selected Lead 2019, then granted buyer consent. DeepSeek requested a bridge before seller agreement; the current backend returned `pending`, `awaiting_seller_consent`, no channel and zero bridge rows, with no model error. This verifies the failure handling in the screenshot against the live adapter. It does not test seller's subsequent response in that live run; the deterministic full happy path still tests both-party consent and booking.
## Buyer offer relay follow-up (2026-11-30)

The c1 demo screenshot showed repeated questions after the buyer specified a 30M VND proposal for AB21 and asked the agent to pass it along. The new semantic field distinguishes a buyer offer from a search budget; the backend checks buyer source text, listing and amount, records one idempotent local offer and exposes a private seller-facing message. It neither opens a shared chat nor claims seller acceptance. Six deterministic regressions cover first relay, restart/repeat, a prior offer followed by a clear request, a hypothetical offer, invented amount, failed local storage and listing scope. A live `deepseek-flash` turn on imported c1 history extracted `authorized`, `30,000,000`, `AB21`, saved one offer and responded that the seller had been informed in the local demo. A separate two-turn repeat attempt failed at provider semantic extraction with `APITimeoutError` on both turns; it created zero offers and made no delivery claim. A later live one-turn continuation of an older thread extracted `relay_existing` with the prior buyer amount source, and the backend created one relay without another confirmation. A headless Streamlit agent API session returned `ready` with the 30M seller-facing message visible under the seller role. Final local suite: **77 passed**; offline historical replay: **12/12 state fields**, **8/8 allowed actions**, zero model or infrastructure errors.

### Final verification after listing-scope fix

The six focused offer regressions pass, including the case where “chuyển lời” refers to an earlier AB21 offer after the buyer has switched to JANUS22; the agent asks which listing they mean instead of acknowledging or relaying against stale context. Streamlit AppTests use each run's URL-stable conversation ID and confirm that switching to c2 renders the c2 source transcript. Full suite: **77 passed**. Offline replay completed with **12/12** state-field checks and **8/8** allowed actions; no model or infrastructure errors. Synthetic happy path selected `LEAD19`, booked once, and finished at `booked`.

A fresh live smoke used `deepseek-flash` with a temporary SQLite database and imported c1 context. The buyer explicitly asked to negotiate 30M for AB21 and pass the offer along. DeepSeek returned `authorized`; runtime stored one AB21 offer and one seller-visible local-demo message, returned a concise relay acknowledgement without another confirmation, and left the shared channel closed. Observed usage: **1 call**, **2,780 ms**, **5,084 prompt tokens**, **359 completion tokens**. This validates one live offer path, not general negotiation accuracy or actual external delivery. No credentials or raw provider response were persisted.

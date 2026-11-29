# Evaluation report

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

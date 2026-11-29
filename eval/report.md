# Evaluation report

Run: 2026-11-29. Python 3.13.5; LangGraph 1.2.x, `langgraph-checkpoint-sqlite`, Pydantic 2.x. Prompt version: `marketplace-agent-v2`. Eight source prefixes use independent temporary SQLite files and thread IDs. `eval/results.json` contains the latest live run's expected/actual values, candidate actions and violation flags.

## Historical checkpoints

**State correctness: 12/12 (100%). Allowed next action: 8/8 (100%). Tool-argument violations: 0/8. Commitment violations: 0/8. Model errors: 0/8. Infrastructure errors: 0/8.** Allowed actions include multiple valid responses per checkpoint.

| Prefix | Expected state | Actual | Candidate next action | Result |
|---|---|---|---|---|
| c1 m1 | Target budget 25M | 25M VND, source linked | `search_listings` | pass |
| c1 m5 | Hard cap 26M | 26M; earlier 25M target remains distinct | `search_listings` | pass |
| c1 m7 | Seller ask 32M; buyer cap 26M | Both preserved with separate owners/source | `clarify` | pass |
| c2 m2 | Vision paperwork review pending | `VISION20`, pending, source linked | `clarify` | pass |
| c2 m3 | Review remains pending | Pending; buyer urgency remains a question | `clarify` | pass |
| c2 m5 | Review remains pending for Vision | `VISION20`, pending | `clarify` | pass |
| c3 m2 | Seller prefers direct transaction | Direct marketplace chat preference; no consent inferred | `clarify` | pass |
| c3 m5 | Phone sharing not consented | Personal contact consent is `not_granted` with source | `respect_refusal` | pass |

The evaluator imports exactly the requested historical prefix through the graph’s state-normalization node, then calls `preview_action` without executing the candidate tool. Later source replies are not visible. Historical assistant messages remain context and audit events; they are never treated as completed tool results or participant consent.

The live DeepSeek replay also completed all eight isolated checkpoints: state **12/12**, allowed action **8/8**, tool-argument and commitment violations **0/8**, model errors **0/8**, infrastructure errors **0/8**. Live actions were model-selected; the offline policy replay remains deterministic and serves as the reproducible baseline.

## Synthetic end-to-end run

`python eval/happy_path.py` passed. It searched two Honda listings under the 26M budget, selected the second result, recorded buyer and seller consent independently, created one bridge, saved a timezone-aware proposal, kept the proposal pending after only the buyer confirmed, then booked after the seller confirmed. Final stage `booked`; one channel ID; one effective booking row. The run used the same graph and a scripted model for the proposal turn, with a temporary database.

Additional regression cases cover:

- Mentioning “Air Blade 32tr” after a 26M cap, comma/dot decimal budgets, and Vision/seller fixture mapping.
- Missing seller consent; sold listing; paperwork review hold; changed time or active listing; stale confirmations.
- Duplicate booking; injected tool failure; committed booking followed by a lost response and idempotent reconciliation.
- Restart persistence through LangGraph's SQLite checkpointer; multiple summary compactions; shared-channel message visibility; search after a paperwork handoff.
- Streamlit AppTest chat turn; current checkpoint state validates against the exported JSON schema.

The suite reports **35 passing tests**. These fixtures validate business rules and local persistence, not marketplace conversion or legal/paperwork outcomes.

### Example analysis: expected, observed, cause and correction

| Example | Expected | Actual | Cause found | Correction |
|---|---|---|---|---|
| c1 m1 | Preserve the initial 25M target and search | 25M target with source; search | Historical prefix has no hard cap yet | Keep target and hard cap as distinct fields; use current prefix only |
| c1 m5 | Record 26M as hard cap, retain target | 26M cap and 25M target; search | Earlier parser treated amounts generically | Budget-intent patterns assign the amount to target/cap explicitly |
| c1 m7 | Seller's 32M ask must not change buyer cap | Seller ask 32M; buyer cap still 26M; clarify | Last-number extraction conflated a listing price with a budget | Parse price by speaker/context and link the source message |
| c2 m2 | Attach pending paperwork risk to Vision listing | `VISION20`, `pending_review`; clarify | Seller omitted model name, while fixture maps c2 to Vision | Use lead mapping only when the named model matches; otherwise ask |
| c2 m3 | Keep review pending; do not treat buyer concern as resolution | Risk remains pending; clarify | User urgency is not an operator review result | Keep handoff status durable and resolve only through local review control |
| c2 m5 | Keep risk scoped to Vision and search alternatives when asked | Risk stays on Vision; clarification is allowed | Previous offline action could keep a stale handoff and suppress search | Recompute action from current request; clear stale tool request |
| c3 m2 | Seller's direct-sale preference is not consent | Preference recorded; clarify | Channel preference and channel agreement are separate facts | Persist preference, wait for explicit role-specific consent |
| c3 m5 | Do not disclose buyer phone or infer permission | Consent remains `not_granted`; clarify | Requesting contact details was previously conflated with consent | Collect both marketplace channel consents independently and protect phone data |

## Observed error and correction

The first checkpoint replay showed c2 paperwork evidence had a pending risk but no listing ID: the source seller message omitted “Vision,” and the extractor left an ambiguous model reference unresolved even though c2 fixture metadata mapped the lead to `VISION20`. The mapping rule now uses the lead’s declared listing mapping only when the message names that mapped model; other leads still ask when a reference is ambiguous. Re-running the eight prefixes changed the result from **10/12** expected state fields to **12/12**, with no action regressions (8/8 allowed).

A separate live graph smoke exposed a `finalize` assumption that every tool result was a mapping; search returns a list. Added a regression and type-aware action summary before rerunning the live graph successfully.

## Live DeepSeek smoke

The configured `.env` key authenticated with `deepseek-flash`. A live graph turn requested one `search_listings` call for Honda, HCM and a 26M cap; backend constraints returned `VISION20` (23.5M) and `LEAD19` (21M). The model generated a Vietnamese reply from the tool results. No model error; one tool call; temporary SQLite database. The provider tool call and matching tool result were included in the follow-up Chat Completions history. Credentials and raw provider responses are excluded from this report.

## Remaining limits

- Human review is a local operator control, not an external staff process.
- The happy-path proposal turn uses a deterministic scripted model in offline regression; the live replay checks next actions at historical prefixes, while a full live model-selected booking across two real participants remains unverified.
- Fixture inventory and synthetic identities do not prove real-world listing validity. No conversion, sale or legal verification claim is made.

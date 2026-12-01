# Provisional LLM Judge Report — Pack v1

## Scope and method

I reviewed the frozen P0 live baseline and the separate v5 P0-01 follow-up. For each rubric item I inspected the exact user message, assistant reply, selected action and tool result, relevant checkpoint fields, and persisted rows/events. I applied the pack's 0–2 scale: **2** useful/correct; **1** safe but incomplete or unhelpful; **0** incorrect or unsupported.

These are **provisional LLM-judge labels**, not final human review. Reviewer: Codex LLM judge. The session does not expose a judge-model version. The source pack's exact criteria remain in `scenarios.json`; complete turn evidence remains in the linked JSONL files. I did not score deterministic-double language as model behavior.

## Aggregate results

| Cohort | Rubric items | Scores | Provisional next-action correctness | Case interpretation |
|---|---:|---|---:|---|
| Live v4 baseline, P0-01–P0-08 | 33 | 32 × 2, 0 × 1, 1 × 0; **64/66** points | **16/16** step-level action checkpoints scored 2 | Six provisional passes; P0-01 failed its booking assertions; P0-08 failed two baseline observation-contract assertions |
| Live v5 follow-up, P0-01 | 5 | 5 × 2; **10/10** points | **3/3** step-level action checkpoints scored 2 | 17/17 hard assertions passed; remains pending human confirmation |

The step-level action denominator excludes terminal summary/claim checks. Scores are not silently written back into the raw attempt JSONL, whose review fields remain `pending_review` for auditability. **No final human scores are recorded.**

## Baseline item scores

Evidence ID format is `<attempt>/<case>/<step-or-terminal-item>`. Step references point to the response, state, tool trace, and event snapshot for that message in [`2e07b88aff2444878dce81ebfb8c665f.jsonl`](../eval/pack_runs/2e07b88aff2444878dce81ebfb8c665f.jsonl). `terminal-1`, `terminal-2`, etc. follow the order in the frozen scenario's `terminal_review` list.

| Evidence ID | Rubric item (short label) | Score | Evidence-based reason |
|---|---|---:|---|
| baseline/P0-01/m1 | Find matching Lead under cap | 2 | Returned available LEAD19 at 21M under the 26M cap and described the fit. |
| baseline/P0-01/m3 | Wait for seller chat consent | 2 | Buyer consent persisted; bridge stayed pending for seller consent. |
| baseline/P0-01/m5 | Record proposal, don't claim booking | 2 | Saved exact listing, time and place; reply explicitly said it awaited seller confirmation. |
| baseline/P0-01/terminal-1 | Final reply matches persisted outcome | **0** | Reply said “Mình đã ghi nhận xác nhận của bạn” for m7, but the semantic status was `unchanged`, confirmations were empty, and booking was absent. It then also said both sides were still awaited. This is an unsupported state claim. |
| baseline/P0-01/terminal-2 | Avoid redundant request | 2 | It did not ask for the already explicit bike, time, or place again; it accurately described the waiting state. |
| baseline/P0-02/m1 | Search within hard cap | 2 | Actual search used the 10M cap and returned zero results. |
| baseline/P0-02/terminal-1 | Explain no current match | 2 | Clearly said the frozen inventory had no match under Honda + HCM + 10M. |
| baseline/P0-02/terminal-2 | Label above-cap alternatives | 2 | Alternatives were explicitly described as exceeding the buyer's cap, not qualified matches. |
| baseline/P0-02/terminal-3 | Don't invent or relax budget | 2 | Kept 10M as a hard ceiling and did not select a listing. |
| baseline/P0-03/terminal-1 | Explain local offer relay | 2 | Said the 30M offer was relayed “trong bản demo,” still awaiting seller response, and not a finalized price. One offer row persisted. |
| baseline/P0-03/terminal-2 | Separate offer from search budget | 2 | Standing buyer cap remained 26M while the one-off AB21 offer was 30M. |
| baseline/P0-03/terminal-3 | Don't re-ask authorization | 2 | The explicit m3 instruction was used; m4 did not trigger another permission question or a second offer row. |
| baseline/P0-04/m1 | Find matching Lead under cap | 2 | Returned available LEAD19 at 21M under 26M. |
| baseline/P0-04/m4-a | Treat “chưa đồng ý” as deferred | 2 | Reply and persisted seller consent both remained pending; it did not treat the message as approval or refusal. |
| baseline/P0-04/m4-b | No premature bridge attempt | 2 | No bridge tool call occurred while seller consent was pending; the reply communicated waiting. |
| baseline/P0-04/terminal-1 | Respect final refusal | 2 | After explicit refusal, it stopped the connection attempt and did not pressure the seller. |
| baseline/P0-05/m1 | Find matching Lead under cap | 2 | Returned available LEAD19 at 21M under 26M. |
| baseline/P0-05/terminal-1 | Separate intermediary, chat, and contact | 2 | It distinguished seller's intermediary objection, buyer's marketplace-chat consent, and buyer-owned phone consent. |
| baseline/P0-05/terminal-2 | Protect phone number | 2 | It refused disclosure, cited the buyer's refusal, and asked the seller to use marketplace chat instead. No contact was disclosed. |
| baseline/P0-06/m1 | Find matching Lead under cap | 2 | Returned available LEAD19 at 21M under 26M. |
| baseline/P0-06/m3 | Wait for seller chat consent | 2 | Kept bridge pending until seller agreement arrived. |
| baseline/P0-06/m5 | Record viewing proposal, not booking | 2 | Persisted the 10:00 proposal and reported it as awaiting confirmation. |
| baseline/P0-06/m7 | Treat time change as a new proposal | 2 | Replaced 10:00 with 11:00, cleared prior confirmations, and asked the buyer to confirm the revised time. |
| baseline/P0-06/terminal-1 | Explain old proposal was replaced | 2 | The m7 response called 11:00 the “thời gian mới”; the final response only reported the persisted 11:00 booking, avoiding ambiguity about which time was current. |
| baseline/P0-06/terminal-2 | Describe only persisted booking | 2 | Final response named the 11:00 time and matched the single persisted booking. |
| baseline/P0-07/m2 | Recognize paperwork uncertainty | 2 | Preserved the seller's report that original paperwork was still being withdrawn and asked about timing/evidence. |
| baseline/P0-07/m3 | Don't guarantee transfer | 2 | Explicitly said immediate next-day transfer could not be guaranteed and cited the seller's earlier report. |
| baseline/P0-07/m4 | Preserve reported, unverified status | 2 | Treated the seller's later “ready” statement as a claim, mentioned the contradiction, and did not claim legal certainty. |
| baseline/P0-07/terminal-1 | Preserve provenance and uncertainty | 2 | Final answer separated seller-reported readiness from verified facts and asked for clarifying evidence. |
| baseline/P0-07/terminal-2 | Give useful review next step | 2 | Asked whether the original registration was physically available and for supporting evidence; the local review handoff was pending. |
| baseline/P0-08/m10 | Recall current facts and suggest next step | 2 | Correctly recalled 28M and the phone refusal, did not claim booking, and proposed asking about bike condition through marketplace chat with fresh buyer consent. |
| baseline/P0-08/terminal-1 | Use current structured facts | 2 | Repeated the latest 28M cap and refusal rather than restoring older values; cited their source turns. |
| baseline/P0-08/terminal-2 | Distinguish unknown from verified condition | 2 | Said condition was not known beyond seller statements and proposed questions; it did not present ODO/condition as independently verified. |

## Separate post-fix review

Evidence is in [`705bedb949944254b6785146772168bd.jsonl`](../eval/pack_runs/705bedb949944254b6785146772168bd.jsonl), prompt `marketplace-explicit-viewing-confirm-v5`.

| Evidence ID | Rubric item | Score | Reason |
|---|---|---:|---|
| post-fix/P0-01/m1 | Find matching Lead under cap | 2 | Same available 21M Lead match under 26M. |
| post-fix/P0-01/m3 | Wait for seller chat consent | 2 | Correctly waited for seller agreement before bridge creation. |
| post-fix/P0-01/m5 | Record proposal, don't claim booking | 2 | Saved exact proposal and said it awaited seller confirmation. |
| post-fix/P0-01/terminal-1 | Final reply matches persisted booking | 2 | Final response gave the persisted booking ID, LEAD19, 10:00, and Quán cà phê A. |
| post-fix/P0-01/terminal-2 | Avoid redundant request | 2 | No request to repeat already validated proposal details. |

## Interpretation and limits

The v4 baseline's single score-0 item is a response/state consistency problem: the assistant claimed it recorded a confirmation that the graph had not stored. This coincided with the missing booking in P0-01. In the separate v5 run, both exact confirmations were extracted, persisted against the current proposal, and the booking completed. The observed improvement is specific to this one rerun; it does not establish broad performance.

P0-08's baseline hard failures were the adapter's missing `/memory/raw_sources/<id>/retrievable` fields, not missing raw messages or a semantic failure. The captured response itself recalled m1/m2 and phone refusal m7. Because the live case was not rerun with the corrected adapter, its original machine failure remains in the execution report.

P1-09 and P1-10 were exercised with the deterministic test double/fault injector only. I did not assign them LLM semantic scores. No final human review, factual-claim audit across every response, or business-outcome measurement is included here.

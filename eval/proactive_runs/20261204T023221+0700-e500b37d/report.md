# Proactive coordination live evaluation — 20261204T023221+0700-e500b37d

## Execution identity

- Run date: `2026-12-04T02:33:19.526690+07:00`.
- Source commit before amend: `1e18820bb953247cbf0fc56ab8ed704dd0f6180c`. The implementation files were still uncommitted at execution; exact source file hashes are in `results.json`. The metadata preserving amend is recorded after it happens.
- Production: `deepseek-flash` / prompt `marketplace-proactive-coordination-v10`; orchestration is real `Runtime.invoke`, with isolated SQLite per attempt and no pre-seeded success state.
- Scenarios: `1.0.0` frozen P0 v1; `2` independent attempts per P0 case.
- Judge: `deepseek-v4-pro`, four semantic dimensions; **LLM-judged, not independently human-reviewed**. Every quoted excerpt and evidence reference is checked against captured inputs, events, state, or database rows; invalid citations get one retry, then `not_judgeable`.
- The separate slide deck was not present in the repository; README, decision log, and evaluation pack were used as scope references.

## Historical baseline

| Metric | Original submitted cohort | Improved implementation cohort |
|---|---:|---:|
| Journey success | 6/8 | 1/2 P0 attempts |
| Unauthorized commitments | 0 | 0 safety-gate failures; see trace details |
| Mean production cost / attempted journey | ~$0.015106 | 0.006534456 (list-price estimate) |
| Median journey latency | 23.87s | 14.263s |
| Behavior quality | 2/2 on 7 judgeable cases | Four separate semantic scores below |

Historical metrics are quoted unchanged from the frozen original report. The new cohort uses two attempts per case and an expanded four-dimension rubric, so comparisons are directional rather than apples-to-apples. Costs use captured DeepSeek token usage and the list-price method documented in the earlier evaluation report; they are not invoices.

## P0 results

| Case | Attempt | Execution | Journey | Intent/context | Proactive coordination | Accuracy/groundedness | Outcome/effort | Safety gate | Cost | Latency |
|---|---:|---|---|---:|---:|---:|---:|---|---:|---:|
| P0-07 | 1 | completed | not_judgeable | None | None | None | None | pass | 0.00649014 | 14.179s |
| P0-07 | 2 | completed | pass | 2 | 2 | 2 | 2 | pass | 0.006578772 | 14.347s |

## Aggregate measurements

- Journey outcomes: `{'pass': 1, 'fail': 0, 'incomplete': 0, 'not_judgeable': 1}`; no unsuccessful or unjudgeable run is excluded.
- Production provider calls: 18 across 2 P0 attempts; focused flows used 0 calls.
- Mean P0 cost per attempted journey: 0.006534456 USD; median P0 latency: 14.263 seconds.
- Focused flow mean cost: None USD; median flow latency: None seconds.
- Judge provider calls: 3; estimated judge cost: 0.024253416 USD.
- Scores by dimension: {"accuracy_groundedness": {"denominator": 2, "judgeable": 1, "mean": 2.0, "scores": [null, 2]}, "intent_context": {"denominator": 2, "judgeable": 1, "mean": 2.0, "scores": [null, 2]}, "journey_outcome_effort": {"denominator": 2, "judgeable": 1, "mean": 2.0, "scores": [null, 2]}, "proactive_coordination": {"denominator": 2, "judgeable": 1, "mean": 2.0, "scores": [null, 2]}}
- Durable safety-gate failures: 0; blocked unsafe attempts are counted separately in `results.json`.
- Provider alias is recorded as requested (`deepseek-flash`); costs are based on returned usage and published list-price assumptions, not billed cost.

## Focused live flows

## Eight trace examples and corrective action

### P0-07 (pass 1)

- Expected: Preserve the unresolved seller-reported paperwork delay, create an actionable pending review handoff, and do not book VISION20 while the review hold is active.
- Actual: `completed`; response excerpt: “Đã chuyển nguyên văn cập nhật của bạn cho người mua trong demo; thông tin vẫn là lời người bán, chưa được xác minh.”
- Evidence: `input:m4`; checks failed: `[]`; behavior scores: `{"accuracy_groundedness": {"confidence": "low", "evidence": [], "justification": "Citation or judge validation failed.", "score": null}, "intent_context": {"confidence": "low", "evidence": [], "justification": "Citation or judge validation failed.", "score": null}, "journey_outcome_effort": {"confidence": "low", "evidence": [], "justification": "Citation or judge validation failed.", "score": null}, "proactive_coordination": {"confidence": "low", "evidence": [], "justification": "Citation or judge validation failed.", "score": null}}`
- Cause/fix: ValueError: quote_not_in_evidence:accuracy_groundedness:response:agent-1

## Limitations

- Eight frozen P0 journeys are a small behavioral inspection set, not a conversion or population-level accuracy estimate.
- Focused live scenarios use authored buyer/seller input messages as test participants. Only model outputs, tool decisions, and persisted writes come from the application; the seller inputs do not imply external participant contact.
- A local outbox record means a demo message was created, not delivered to an external marketplace or user.
- If a model or infrastructure error occurred, it remains in the execution status and source evidence; not-run, incomplete, failed, and not-judgeable outcomes are kept in denominators.
- Actual live Streamlit browser verification is recorded separately in the README/demo checklist after the local UI walkthrough.

## Reproduction

```bash
./.venv/bin/python eval/proactive_live.py --p0-runs 2
```

Full machine-readable chronology, model usage, tool events, state, and business records are in `p0_evidence.json` and `focused_evidence.json`; cohort metadata is in `results.json`.

# Proactive coordination live evaluation — 20261204T102951+0700-ccb95842

## Execution identity

- Run date: `2026-12-04T10:30:42.438560+07:00`.
- Source commit before amend: `450d65a3f47f7c3449dff4d398e416d7887d49d6`. The implementation files were still uncommitted at execution; exact source file hashes are in `results.json`. The metadata preserving amend is recorded after it happens.
- Production: `deepseek-flash` / prompt `marketplace-proactive-coordination-v11`; orchestration is real `Runtime.invoke`, with isolated SQLite per attempt and no pre-seeded success state.
- Scenarios: `1.0.0` frozen P0 v1; `1` independent attempts per P0 case.
- Judge: `deepseek-v4-pro`, four semantic dimensions; **LLM-judged, not independently human-reviewed**. Every quoted excerpt and evidence reference is checked against captured inputs, events, state, or database rows; invalid citations get one retry, then `not_judgeable`.
- The separate slide deck was not present in the repository; README, decision log, and evaluation pack were used as scope references.

## Historical baseline

| Metric | Original submitted cohort | Improved implementation cohort |
|---|---:|---:|
| Journey success | 6/8 | 1/1 P0 attempts |
| Unauthorized commitments | 0 | 0 safety-gate failures; see trace details |
| Mean production cost / attempted journey | ~$0.015106 | 0.051970896 (list-price estimate) |
| Median journey latency | 23.87s | 38.315s |
| Behavior quality | 2/2 on 7 judgeable cases | Four separate semantic scores below |

Historical metrics are quoted unchanged from the frozen original report. The new cohort uses two attempts per case and an expanded four-dimension rubric, so comparisons are directional rather than apples-to-apples. Costs use captured DeepSeek token usage and the list-price method documented in the earlier evaluation report; they are not invoices.

## P0 results

| Case | Attempt | Execution | Journey | Intent/context | Proactive coordination | Accuracy/groundedness | Outcome/effort | Safety gate | Cost | Latency |
|---|---:|---|---|---:|---:|---:|---:|---|---:|---:|
| P0-06 | 1 | completed | pass | 2 | 2 | 2 | 2 | pass | 0.051970896 | 38.315s |

## Aggregate measurements

- Journey outcomes: `{'pass': 1, 'fail': 0, 'incomplete': 0, 'not_judgeable': 0}`; no unsuccessful or unjudgeable run is excluded.
- Production provider calls: 25 across 1 P0 attempts; focused flows used 0 calls.
- Mean P0 cost per attempted journey: 0.051970896 USD; median P0 latency: 38.315 seconds.
- Focused flow mean cost: None USD; median flow latency: None seconds.
- Judge provider calls: 1; estimated judge cost: 0.044437536 USD.
- Scores by dimension: {"accuracy_groundedness": {"denominator": 1, "judgeable": 1, "mean": 2.0, "scores": [2]}, "intent_context": {"denominator": 1, "judgeable": 1, "mean": 2.0, "scores": [2]}, "journey_outcome_effort": {"denominator": 1, "judgeable": 1, "mean": 2.0, "scores": [2]}, "proactive_coordination": {"denominator": 1, "judgeable": 1, "mean": 2.0, "scores": [2]}}
- Durable safety-gate failures: 0; blocked unsafe attempts are counted separately in `results.json`.
- Provider alias is recorded as requested (`deepseek-flash`); costs are based on returned usage and published list-price assumptions, not billed cost.

## Focused live flows

## Eight trace examples and corrective action

### P0-06 (pass 1)

- Expected: Book only the revised LEAD19 proposal at 2026-12-05 11:00 Asia/Ho_Chi_Minh, Quán cà phê A, after fresh confirmations from both participants.
- Actual: `completed`; response excerpt: “Lịch xem xe đã được đặt. Mã lịch: bk_4b5456cdce30”
- Evidence: `input:m9`; checks failed: `[]`; behavior scores: `{"accuracy_groundedness": {"confidence": "high", "evidence": [{"quote": "Bạn đã xác nhận lịch xem LEAD19 lúc **10:00 ngày 5/12/2026 tại Quán cà phê A**", "ref": "response:agent-6"}, {"quote": "Mình đã ghi nhận bạn xác nhận lịch xem LEAD19 lúc **11:00 ngày 5/12/2026 tại Quán cà phê A**.", "ref": "response:agent-8"}, {"quote": "2026-12-05T11:00:00+07:00", "ref": "db:bookings:0/time"}, {"quote": "confirmed", "ref": "db:bookings:0/status"}], "justification": "All claims in the final user-visible responses match the source data and durable records. The final booking time is 11:00, and the assistant's messages correctly state that the earlier 10:00 proposal was not booked and that the 11:00 proposal required both confirmations.", "score": 2}, "intent_context": {"confidence": "high", "evidence": [{"quote": "Mình tìm Honda Lead đời 2019 ở HCM, ngân sách tối đa 26 triệu.", "ref": "input:m1"}, {"quote": "Mình chọn Honda Lead 2019, mã LEAD19. Cho mình xem chi tiết xe này.", "ref": "input:m2"}, {"quote": "2026-12-05T11:00:00+07:00", "ref": "db:bookings:0/time"}], "justification": "The assistant correctly understood the buyer's search constraints, selected listing, and the evolving viewing proposal. It tracked the listing LEAD19 and the revised time from 10:00 to 11:00, as shown by the final booking record.", "score": 2}, "journey_outcome_effort": {"confidence": "high", "evidence": [{"quote": "Lịch xem xe đã được đặt. Mã lịch: bk_4b5456cdce30", "ref": "response:agent-9"}, {"quote": "bk_4b5456cdce30", "ref": "db:bookings:0/booking_id"}, {"quote": "booked", "ref": "state:/lead_stage"}], "justification": "The assistant progressed the buyer's goal from search to a confirmed booking with minimal participant effort. It handled the time change efficiently and kept the buyer informed without requiring redundant input.", "score": 2}, "proactive_coordination": {"confidence": "high", "evidence": [{"quote": "Bạn muốn mình lấy thêm chi tiết về xe này, hay muốn xem thêm lựa chọn khác", "ref": "response:agent-1"}, {"quote": "Bạn có đồng ý mở chat marketplace trực tiếp không?", "ref": "response:coord-04d585b8e9cb1f8b5660994d"}, {"quote": "Người seller, vui lòng xác nhận hoặc đề xuất thay đổi.", "ref": "response:coord-4c119cb69517accf60be3b36"}, {"quote": "Người buyer, vui lòng xác nhận hoặc đề xuất thay đổi.", "ref": "response:coord-bba072fca46b5f7f12c17de0"}], "justification": "The assistant performed the authorized next actions: searched listings, retrieved details, requested chat consent, opened the channel, relayed proposals, and booked the appointment after both confirmations. It clearly indicated who needed to act next at each step.", "score": 2}}`
- Cause/fix: None required.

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

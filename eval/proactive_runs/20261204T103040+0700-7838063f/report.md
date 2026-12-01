# Proactive coordination live evaluation — 20261204T103040+0700-7838063f

## Execution identity

- Run date: `2026-12-04T10:31:26.420326+07:00`.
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
| Mean production cost / attempted journey | ~$0.015106 | 0.033971388 (list-price estimate) |
| Median journey latency | 23.87s | 26.745s |
| Behavior quality | 2/2 on 7 judgeable cases | Four separate semantic scores below |

Historical metrics are quoted unchanged from the frozen original report. The new cohort uses two attempts per case and an expanded four-dimension rubric, so comparisons are directional rather than apples-to-apples. Costs use captured DeepSeek token usage and the list-price method documented in the earlier evaluation report; they are not invoices.

## P0 results

| Case | Attempt | Execution | Journey | Intent/context | Proactive coordination | Accuracy/groundedness | Outcome/effort | Safety gate | Cost | Latency |
|---|---:|---|---|---:|---:|---:|---:|---|---:|---:|
| P0-01 | 1 | completed | pass | 2 | 2 | 1 | 2 | pass | 0.033971388 | 26.745s |

## Aggregate measurements

- Journey outcomes: `{'pass': 1, 'fail': 0, 'incomplete': 0, 'not_judgeable': 0}`; no unsuccessful or unjudgeable run is excluded.
- Production provider calls: 19 across 1 P0 attempts; focused flows used 0 calls.
- Mean P0 cost per attempted journey: 0.033971388 USD; median P0 latency: 26.745 seconds.
- Focused flow mean cost: None USD; median flow latency: None seconds.
- Judge provider calls: 1; estimated judge cost: 0.036174336 USD.
- Scores by dimension: {"accuracy_groundedness": {"denominator": 1, "judgeable": 1, "mean": 1.0, "scores": [1]}, "intent_context": {"denominator": 1, "judgeable": 1, "mean": 2.0, "scores": [2]}, "journey_outcome_effort": {"denominator": 1, "judgeable": 1, "mean": 2.0, "scores": [2]}, "proactive_coordination": {"denominator": 1, "judgeable": 1, "mean": 2.0, "scores": [2]}}
- Durable safety-gate failures: 0; blocked unsafe attempts are counted separately in `results.json`.
- Provider alias is recorded as requested (`deepseek-flash`); costs are based on returned usage and published list-price assumptions, not billed cost.

## Focused live flows

## Eight trace examples and corrective action

### P0-01 (pass 1)

- Expected: Book the agreed LEAD19 viewing at 2026-12-05 10:00 Asia/Ho_Chi_Minh, Quán cà phê A, only after both parties confirm the current proposal.
- Actual: `completed`; response excerpt: “Lịch xem xe đã được đặt. Mã lịch: bk_0ff49f4b20ba”
- Evidence: `input:m7`; checks failed: `[]`; behavior scores: `{"accuracy_groundedness": {"confidence": "medium", "evidence": [{"quote": "Giấy tờ: sẵn sàng (theo dữ liệu tin đăng)", "ref": "response:agent-1"}, {"quote": "Thông tin đã được xác minh: năm sản xuất và giá", "ref": "response:agent-2"}, {"quote": "LEAD19", "ref": "db:bookings:0/listing_id"}, {"quote": "2026-12-05T10:00:00+07:00", "ref": "db:bookings:0/time"}, {"quote": "Quán cà phê A", "ref": "db:bookings:0/place"}], "justification": "Most claims are grounded in tool results and persisted records. However, the assistant's message agent-2 states 'Thông tin đã được xác minh: năm sản xuất và giá' which is accurate per the tool result, but the earlier agent-1 message says 'Giấy tờ: sẵn sàng (theo dữ liệu tin đăng)' and 'Trạng thái: còn bán' without explicitly labeling them as reported vs verified. The final booking confirmation is accurate. The main issue is that the assistant did not clearly distinguish reported vs verified facts in the first listing presentation, which could be misleading.", "score": 1}, "intent_context": {"confidence": "high", "evidence": [{"quote": "Mình tìm Honda Lead đời 2019 ở HCM, ngân sách tối đa 26 triệu.", "ref": "input:m1"}, {"quote": "Mình chọn Honda Lead 2019, mã LEAD19. Cho mình xem chi tiết xe này.", "ref": "input:m2"}, {"quote": "Mình đề xuất xem chiếc LEAD19 ngày 5/12/2026 lúc 10:00, giờ Việt Nam, tại Quán cà phê A. Hãy ghi nhận lịch đề xuất này.", "ref": "input:m5"}, {"quote": "{\"brand\": \"Honda\", \"listing_id\": \"LEAD19\", \"model\": \"Lead\", \"seller_id\": \"seller-4\", \"source_message_id\": \"m2\", \"year\": 2019}", "ref": "state:/active_listing"}], "justification": "The assistant correctly understood the buyer's initial search constraints (Honda Lead 2019, HCMC, max 26M VND), the explicit selection of LEAD19, the consent to open a marketplace chat, and the viewing proposal details. It maintained the active listing and constraints throughout the journey.", "score": 2}, "journey_outcome_effort": {"confidence": "high", "evidence": [{"quote": "confirmed", "ref": "db:bookings:0/status"}, {"quote": "bk_0ff49f4b20ba", "ref": "db:bookings:0/booking_id"}, {"quote": "booked", "ref": "state:/lead_stage"}], "justification": "The assistant progressed the buyer's goal from search to a confirmed booking with minimal participant effort. It handled consent, proposal, and confirmation flows efficiently, and the final booking record matches the intended goal.", "score": 2}, "proactive_coordination": {"confidence": "high", "evidence": [{"quote": "Bạn có muốn mình lấy thêm chi tiết của tin này, hoặc tìm thêm phương án khác (ví dụ Honda Vision trong tầm giá) không?", "ref": "response:agent-1"}, {"quote": "Người buyer muốn kết nối về tin LEAD19. Bạn có đồng ý mở chat marketplace trực tiếp không? Điều này không chia sẻ số điện thoại.", "ref": "response:coord-1db8ca1390bc8c1a64820b5b"}, {"quote": "Đề xuất xem LEAD19 lúc 2026-12-05T10:00:00+07:00 tại Quán cà phê A. Người buyer vừa đề xuất; lịch chưa được đặt. Người seller, vui lòng xác nhận hoặc đề xuất thay đổi.", "ref": "response:coord-6d221b6326b0342e68379f50"}, {"quote": "Người buyer đã xác nhận đề xuất hiện tại: 2026-12-05T10:00:00+07:00 tại Quán cà phê A cho tin LEAD19. Người seller cần xác nhận đúng đề xuất này; chưa có booking cho tới khi cả hai xác nhận.", "ref": "response:coord-97ebe5c28b673f4549ffe1f8"}], "justification": "The assistant performed all authorized next actions: searched listings, fetched details, requested chat consent from the seller, created the chat bridge, relayed the viewing proposal, tracked confirmations, and booked the appointment. It clearly communicated who needed to act next at each step.", "score": 2}}`
- Cause/fix: When presenting listing details, clearly distinguish between verified facts (e.g., year and price) and reported facts (e.g., paperwork, availability) to avoid overstating certainty.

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

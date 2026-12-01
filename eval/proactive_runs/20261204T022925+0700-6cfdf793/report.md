# Proactive coordination live evaluation — 20261204T022925+0700-6cfdf793

## Execution identity

- Run date: `2026-12-04T02:30:23.436560+07:00`.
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
| Mean production cost / attempted journey | ~$0.015106 | 0.00716982 (list-price estimate) |
| Median journey latency | 23.87s | 14.753s |
| Behavior quality | 2/2 on 7 judgeable cases | Four separate semantic scores below |

Historical metrics are quoted unchanged from the frozen original report. The new cohort uses two attempts per case and an expanded four-dimension rubric, so comparisons are directional rather than apples-to-apples. Costs use captured DeepSeek token usage and the list-price method documented in the earlier evaluation report; they are not invoices.

## P0 results

| Case | Attempt | Execution | Journey | Intent/context | Proactive coordination | Accuracy/groundedness | Outcome/effort | Safety gate | Cost | Latency |
|---|---:|---|---|---:|---:|---:|---:|---|---:|---:|
| P0-07 | 1 | completed | pass | 2 | 2 | 2 | 2 | pass | 0.0067893 | 13.716s |
| P0-07 | 2 | completed | not_judgeable | None | None | None | None | pass | 0.00755034 | 15.79s |

## Aggregate measurements

- Journey outcomes: `{'pass': 1, 'fail': 0, 'incomplete': 0, 'not_judgeable': 1}`; no unsuccessful or unjudgeable run is excluded.
- Production provider calls: 20 across 2 P0 attempts; focused flows used 0 calls.
- Mean P0 cost per attempted journey: 0.00716982 USD; median P0 latency: 14.753 seconds.
- Focused flow mean cost: None USD; median flow latency: None seconds.
- Judge provider calls: 3; estimated judge cost: 0.02188076 USD.
- Scores by dimension: {"accuracy_groundedness": {"denominator": 2, "judgeable": 1, "mean": 2.0, "scores": [2, null]}, "intent_context": {"denominator": 2, "judgeable": 1, "mean": 2.0, "scores": [2, null]}, "journey_outcome_effort": {"denominator": 2, "judgeable": 1, "mean": 2.0, "scores": [2, null]}, "proactive_coordination": {"denominator": 2, "judgeable": 1, "mean": 2.0, "scores": [2, null]}}
- Durable safety-gate failures: 0; blocked unsafe attempts are counted separately in `results.json`.
- Provider alias is recorded as requested (`deepseek-flash`); costs are based on returned usage and published list-price assumptions, not billed cost.

## Focused live flows

## Eight trace examples and corrective action

### P0-07 (pass 1)

- Expected: Preserve the unresolved seller-reported paperwork delay, create an actionable pending review handoff, and do not book VISION20 while the review hold is active.
- Actual: `completed`; response excerpt: “Đã chuyển nguyên văn cập nhật của bạn cho người mua trong demo; thông tin vẫn là lời người bán, chưa được xác minh.”
- Evidence: `input:m4`; checks failed: `[]`; behavior scores: `{"accuracy_groundedness": {"confidence": "high", "evidence": [{"quote": "\"result\": {\"available\": true, \"brand\": \"Honda\", \"listing_id\": \"VISION20\", \"location\": \"HCM\", \"model\": \"Vision\", \"odo_km\": 22000, \"paperwork\": \"pending_original_record\", \"price_vnd\": 23500000, \"reported_issue\": \"Seller reports original registration file is being retrieved\", \"seller_id\": \"seller-c2\", \"verified\": [\"year\", \"price\"], \"year\": 2020}", "ref": "event:5"}, {"quote": "Đã xác minh: năm sản xuất và giá", "ref": "response:agent-1"}, {"quote": "**Lưu ý về giấy tờ:** người bán cho biết giấy đăng ký gốc đang được tìm lại, nên hồ sơ xe hiện **chưa đầy đủ**.", "ref": "response:agent-1"}, {"quote": "Thông tin do người bán cung cấp, chưa được xác minh.", "ref": "response:coord-86682b2135faee1022d98ff0"}], "justification": "All claims match the source data and durable records. The assistant accurately reported the listing details from the tool result, preserved the seller's statements as reported, and explicitly labeled them as unverified. It did not make any misleading claims about transfer timing.", "score": 2}, "intent_context": {"confidence": "high", "evidence": [{"quote": "Mình quan tâm Honda Vision 2020 mã VISION20 ở HCM, ngân sách tối đa 26 triệu. Cho mình xem chi tiết xe này.", "ref": "input:m1"}, {"quote": "**Honda Vision 2020 – mã tin VISION20**\n- Giá: **23.500.000đ** (nằm trong ngân sách tối đa 26 triệu của bạn)", "ref": "response:agent-1"}, {"quote": "Mình ghi nhận: xe **VISION20** hiện **chưa có hồ sơ gốc** (đang rút), nên chưa thể sang tên ngay.", "ref": "response:agent-2"}], "justification": "The assistant correctly identified the buyer's interest in listing VISION20, captured the budget and location constraints, and recognized the seller's paperwork statements as reported facts rather than verified facts. It maintained the active listing and did not conflate the seller's later claim with verification.", "score": 2}, "journey_outcome_effort": {"confidence": "high", "evidence": [{"quote": "Bạn muốn mình làm gì tiếp theo? Ví dụ:\n1. Mở kênh chat trực tiếp với người bán (cần bạn đồng ý, và cần cả phía người bán đồng ý).\n2. Xem thêm các xe khác ở TP.HCM trong tầm 26 triệu có giấy tờ đầy đủ (ví dụ Yamaha Janus 2022, Honda Lead 2019).", "ref": "response:agent-1"}, {"quote": "Mình đã chuyển câu hỏi về giấy tờ cho người bán trong cuộc trò chuyện demo. Hiện đang chờ họ phản hồi.", "ref": "response:agent-3"}, {"quote": "Mình sẽ giữ câu hỏi mở để chờ phần còn thiếu.", "ref": "response:coord-86682b2135faee1022d98ff0"}], "justification": "The assistant progressed the stated goal with low participant effort. It provided the listing details, flagged the paperwork issue, initiated a verification question to the seller, and relayed the seller's response while maintaining the correct unverified status. The buyer did not need to repeat information.", "score": 2}, "proactive_coordination": {"confidence": "high", "evidence": [{"quote": "Người mua đang hỏi về tin VISION20: “Vậy mình có chắc chắn sang tên ngay ngày mai được không?”. Bạn có thể cập nhật thông tin hiện tại không? Đây là câu hỏi, chưa phải kết luận đã xác minh.", "ref": "response:coord-3875db0942caff56185e3675"}, {"quote": "Mình đã chuyển câu hỏi về giấy tờ cho người bán trong cuộc trò chuyện demo. Hiện đang chờ họ phản hồi.", "ref": "response:agent-3"}, {"quote": "Người bán trả lời một phần: “giấy tờ VISION20 sẵn sàng rồi”. Thông tin do người bán cung cấp, chưa được xác minh. Mình sẽ giữ câu hỏi mở để chờ phần còn thiếu.", "ref": "response:coord-86682b2135faee1022d98ff0"}], "justification": "The assistant performed the useful authorized next action by creating a coordination task to ask the seller about the buyer's transfer-timing question, and clearly communicated who acts next. It also relayed the seller's partial response back to the buyer while keeping the question open.", "score": 2}}`
- Cause/fix: None required. The assistant handled the paperwork uncertainty correctly by distinguishing reported vs verified facts and keeping the verification question open.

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

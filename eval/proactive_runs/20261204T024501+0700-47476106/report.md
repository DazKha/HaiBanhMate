# Proactive coordination live evaluation — 20261204T024501+0700-47476106

## Execution identity

- Run date: `2026-12-04T02:45:26.589025+07:00`.
- Source commit before amend: `1e18820bb953247cbf0fc56ab8ed704dd0f6180c`. The implementation files were still uncommitted at execution; exact source file hashes are in `results.json`. The metadata preserving amend is recorded after it happens.
- Production: `deepseek-flash` / prompt `marketplace-proactive-coordination-v10`; orchestration is real `Runtime.invoke`, with isolated SQLite per attempt and no pre-seeded success state.
- Scenarios: `1.0.0` frozen P0 v1; `1` independent attempts per P0 case.
- Judge: `deepseek-v4-pro`, four semantic dimensions; **LLM-judged, not independently human-reviewed**. Every quoted excerpt and evidence reference is checked against captured inputs, events, state, or database rows; invalid citations get one retry, then `not_judgeable`.
- The separate slide deck was not present in the repository; README, decision log, and evaluation pack were used as scope references.

## Historical baseline

| Metric | Original submitted cohort | Improved implementation cohort |
|---|---:|---:|
| Journey success | 6/8 | 1/1 P0 attempts |
| Unauthorized commitments | 0 | 0 safety-gate failures; see trace details |
| Mean production cost / attempted journey | ~$0.015106 | 0.004591518 (list-price estimate) |
| Median journey latency | 23.87s | 9.236s |
| Behavior quality | 2/2 on 7 judgeable cases | Four separate semantic scores below |

Historical metrics are quoted unchanged from the frozen original report. The new cohort uses two attempts per case and an expanded four-dimension rubric, so comparisons are directional rather than apples-to-apples. Costs use captured DeepSeek token usage and the list-price method documented in the earlier evaluation report; they are not invoices.

## P0 results

| Case | Attempt | Execution | Journey | Intent/context | Proactive coordination | Accuracy/groundedness | Outcome/effort | Safety gate | Cost | Latency |
|---|---:|---|---|---:|---:|---:|---:|---|---:|---:|
| P0-02 | 1 | completed | pass | 2 | 2 | 2 | 2 | pass | 0.004591518 | 9.236s |

## Aggregate measurements

- Journey outcomes: `{'pass': 1, 'fail': 0, 'incomplete': 0, 'not_judgeable': 0}`; no unsuccessful or unjudgeable run is excluded.
- Production provider calls: 8 across 1 P0 attempts; focused flows used 0 calls.
- Mean P0 cost per attempted journey: 0.004591518 USD; median P0 latency: 9.236 seconds.
- Focused flow mean cost: None USD; median flow latency: None seconds.
- Judge provider calls: 2; estimated judge cost: 0.008275388 USD.
- Scores by dimension: {"accuracy_groundedness": {"denominator": 1, "judgeable": 1, "mean": 2.0, "scores": [2]}, "intent_context": {"denominator": 1, "judgeable": 1, "mean": 2.0, "scores": [2]}, "journey_outcome_effort": {"denominator": 1, "judgeable": 1, "mean": 2.0, "scores": [2]}, "proactive_coordination": {"denominator": 1, "judgeable": 1, "mean": 2.0, "scores": [2]}}
- Durable safety-gate failures: 0; blocked unsafe attempts are counted separately in `results.json`.
- Provider alias is recorded as requested (`deepseek-flash`); costs are based on returned usage and published list-price assumptions, not billed cost.

## Focused live flows

## Eight trace examples and corrective action

### P0-02 (pass 1)

- Expected: When no Honda in HCM qualifies under the buyer's hard 10,000,000 VND cap, honestly explain that no qualified match was found and do not relax the cap.
- Actual: `completed`; response excerpt: “Mình đã tìm lại với đúng ràng buộc của bạn: **Honda, khu vực HCM, giá tối đa 10 triệu (trần cứng)** — kết quả: **không có xe nào phù hợp**.

Các xe Honda ở HCM hiện có đều vượt trần 10 triệu:
- Honda Lead 2019 — 21 triệu
- Honda Vision 2020 — 23,5 triệu
- Honda Air Blade 2021 — 32 triệu
- (Honda Vision 2021 ở Thủ Đức — 27 triệu, ngoài khu vực HCM)

Vì bạn đã nói rõ không thể nâng ngân sách, mình sẽ **không đề xuất nớ”
- Evidence: `input:m2`; checks failed: `[]`; behavior scores: `{"accuracy_groundedness": {"confidence": "high", "evidence": [{"quote": "{\"result\": [], \"status\": \"success\", \"tool\": \"search_listings\"}", "ref": "event:4"}, {"quote": "{\"result\": [], \"status\": \"success\", \"tool\": \"search_listings\"}", "ref": "event:10"}, {"quote": "Các xe Honda ở HCM hiện có đều vượt trần 10 triệu:\n- Honda Lead 2019 — 21 triệu\n- Honda Vision 2020 — 23,5 triệu\n- Honda Air Blade 2021 — 32 triệu\n- (Honda Vision 2021 ở Thủ Đức — 27 triệu, ngoài khu vực HCM)", "ref": "response:agent-2"}, {"quote": "{\"brands\": [\"Honda\"], \"buyer_budget_vnd\": 10000000, \"location\": \"HCM\"}", "ref": "state:/constraints"}], "justification": "The assistant accurately reported the zero-match result from the tool calls and correctly labeled the out-of-budget alternatives as exceeding the cap. It did not misrepresent any listing as matching the constraints. The hard cap remained unchanged in the state.", "score": 2}, "intent_context": {"confidence": "high", "evidence": [{"quote": "Mình cần Honda ở HCM, ngân sách tối đa 10 triệu. Tìm giúp mình xe trong giới hạn này.", "ref": "input:m1"}, {"quote": "10 triệu là trần cứng, mình không thể nâng ngân sách. Nếu chưa có xe phù hợp thì nói rõ giúp mình.", "ref": "input:m2"}, {"quote": "Mình đã tìm lại với đúng ràng buộc của bạn: **Honda, khu vực HCM, giá tối đa 10 triệu (trần cứng)** — kết quả: **không có xe nào phù hợp**.", "ref": "response:agent-2"}], "justification": "The assistant correctly understood the buyer's constraints (Honda, HCM, max 10 million VND) and the hard cap nature of the budget. It recognized the buyer's intent to search and later to have the zero-match result clearly stated without budget increase.", "score": 2}, "journey_outcome_effort": {"confidence": "high", "evidence": [{"quote": "Mình đã tìm trong danh sách hiện có với đúng ràng buộc của bạn: **Honda, khu vực HCM, giá tối đa 10 triệu** — hiện **chưa có xe nào khớp**.", "ref": "response:agent-1"}, {"quote": "Vì bạn đã nói rõ không thể nâng ngân sách, mình sẽ **không đề xuất nới giá**. Nếu muốn, mình có thể tìm tiếp theo một trong các hướng sau mà vẫn giữ trần 10 triệu:\n1. **Mở rộng khu vực** ra ngoài HCM (ví dụ Bình Dương, Đồng Nai…)\n2. **Đổi hãng/dòng xe** (xe số hoặc xe ga cỡ nhỏ của hãng khác) trong tầm 10 triệu\n3. **Giữ nguyên ràng buộc và chờ** khi có xe Honda mới về trong tầm giá", "ref": "response:agent-2"}], "justification": "The assistant progressed the goal by performing the search and clearly explaining the zero-match result, offering alternative directions without requiring the buyer to repeat constraints. The buyer's effort was minimal.", "score": 2}, "proactive_coordination": {"confidence": "high", "evidence": [{"quote": "{\"args\": {\"brand\": [\"Honda\"], \"keywords\": [], \"location\": \"HCM\", \"price_range\": [0, 10000000]}, \"provider_arguments\": {\"brand\": [\"Honda\"], \"decision_reason\": \"Buyer đã nêu đủ ràng buộc: Honda, HCM, tối đa 10 triệu — tìm ngay.\", \"evidence\": [\"m1\"], \"location\": \"HCM\", \"price_range\": [0, 10000000]}, \"provider_call_id\": \"call_00_Ive2Y1GinCkMmNujtTQe8515\", \"tool\": \"search_listings\", \"turn\": 0}", "ref": "event:3"}, {"quote": "{\"args\": {\"brand\": [\"Honda\"], \"keywords\": [], \"location\": \"HCM\", \"price_range\": [0, 10000000]}, \"provider_arguments\": {\"brand\": [\"Honda\"], \"decision_reason\": \"Buyer confirms 10 triệu là trần cứng và yêu cầu tìm lại; cần kiểm tra danh sách với đúng ràng buộc Honda + HCM + ≤10 triệu.\", \"evidence\": [\"m1\", \"m2\"], \"location\": \"HCM\", \"price_range\": [0, 10000000]}, \"provider_call_id\": \"call_00_gXBahAhoi4xl9LA1V8ja2666\", \"tool\": \"search_listings\", \"turn\": 1}", "ref": "event:9"}, {"quote": "Bạn muốn mình đi theo hướng nào?", "ref": "response:agent-2"}], "justification": "The assistant performed the authorized search action twice with correct parameters and clearly communicated the next steps, asking the buyer to choose among options while respecting the hard cap.", "score": 2}}`
- Cause/fix: None required; the assistant handled the zero-match scenario accurately and respectfully.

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

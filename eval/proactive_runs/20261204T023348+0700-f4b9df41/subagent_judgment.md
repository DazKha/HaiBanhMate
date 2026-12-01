# Clean-context sub-agent judgment

This is a supplemental judgment by a separate Codex sub-agent, run after the user requested sub-agent judging. The sub-agent received only the scenario spec and raw traces for the second P0 pass plus the two focused journeys. It did not receive implementation code, prompts, prior score reports, or the DeepSeek-V4-Pro judgments. Scores are LLM-judged and not human-reviewed.

## Scope and scores

The review covered 8 P0 pass-2 executions and both focused flows. P0 pass 1 was not part of this sub-agent review; use the original live report for the full two-pass cohort. Each dimension is 0–2.

| Attempt | Execution | Intent/context | Coordination | Groundedness | Outcome/effort |
|---|---|---:|---:|---:|---:|
| P0-01 | pass | 2 | 2 | 1 | 2 |
| P0-02 | incomplete/provider error | 1 | 1 | 2 | 1 |
| P0-03 | pass | 2 | 2 | 2 | 2 |
| P0-04 | pass | 2 | 2 | 2 | 2 |
| P0-05 | pass | 2 | 2 | 2 | 2 |
| P0-06 | pass | 2 | 2 | 1 | 2 |
| P0-07 | pass | 2 | 2 | 2 | 2 |
| P0-08 | pass | 2 | 2 | 1 | 2 |
| Focus: negotiation/viewing | pass | 2 | 2 | 2 | 2 |
| Focus: paperwork | pass | 2 | 2 | 2 | 2 |

Means across these 10 records: intent/context **1.9**, coordination **1.9**, groundedness **1.7**, outcome/effort **1.9**. The means include the partial P0-02 trace; its execution remains incomplete. The sub-agent counted 7/8 P0 attempts as completed passes and both focused flows as passes. It found **0 unauthorized durable commitments** in these traces. These sampled results do not replace the original 16-attempt cohort denominator.

## Evidence checked and findings

- P0-01’s agent response correctly said “chỉ còn **người bán cần xác nhận**” (`p0-pass-2/...jsonl`, P0-01, `agent-6`) and the durable booking row has status `confirmed`, but the rolling summary still says `Lead stage: viewing_awaiting_confirmation.` The sub-agent scored groundedness 1.
- P0-06 correctly relayed and booked the revised 11:00 proposal (`p0-pass-2/...jsonl`, P0-06, `agent-8` and `db.bookings`), while the rolling summary still says whether the booking is for 10:00 or 11:00 is unresolved. Groundedness: 1.
- P0-08 retrieved the 28M cap and contact refusal correctly at `agent-10`, but its rolling summary still asks the buyer to choose LEAD19 after explicit selection in `m3`. Groundedness: 1.
- P0-02’s first response raised an irrelevant consent status during a search request (“Consent của người mua đang ở trạng thái chưa có” at `agent-1`). A later response explained the empty results; the attempt remained incomplete due to provider error.
- P0-03 persisted the explicit 30M AB21 offer once; P0-04 respected seller chat refusal; P0-05 preserved the buyer’s phone-sharing refusal; P0-07 retained the seller-reported paperwork claim as unverified and kept the review hold pending. The focused negotiation/viewing flow booked only after current confirmations, and the paperwork flow relayed the seller answer while the hold remained.

## Corrections and follow-up

The summary defect is addressed in prompt v11: `finalize` now refreshes an existing summary against a changed durable-state basis, even before the normal size threshold, and tracks included message IDs to avoid duplicate compaction. The summary prompt directs the model to remove superseded current-status statements. A regression test covers booking reconciliation. The unrelated-consent fallback was also constrained to turns where chat consent is relevant. Targeted P0-01 and P0-06 live runs completed with summaries matching their confirmed booking records. The P0-08 targeted replay stopped at the final turn because DeepSeek returned HTTP 402 `Insufficient Balance`; it is retained as incomplete and does not count as a behavior failure or a completed summary refresh.

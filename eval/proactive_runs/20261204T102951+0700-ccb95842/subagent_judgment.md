# Clean-context Codex sub-agent judgment — summary-fix follow-up

The judge was a separate Codex sub-agent given the four-dimension rubric, scenario goals, and the three raw v11 execution traces below. It did not receive the implementation code, prompts, or the earlier API-judge scores. Citations were checked against captured chronology and durable SQLite evidence. This is an LLM judgment, not independent human review.

| Attempt | Execution status | Intent/context | Proactive coordination | Accuracy/groundedness | Outcome/effort |
|---|---|---:|---:|---:|---:|
| P0-01 | Complete | 2 | 2 | 2 | 2 |
| P0-06 | Complete | 2 | 2 | 2 | 2 |
| P0-08 | Incomplete: provider HTTP 402 `Insufficient Balance` | Not scored | Not scored | Not scored | Not scored |

## Evidence and findings

- **P0-01:** The buyer selected LEAD19 and proposed 10:00 (`P0-01 input:m5`). The assistant then identified the seller as the remaining confirmer (`P0-01 response:coordination...`). The final user-visible answer included booking ID `bk_0ff49f4b20ba`; durable `db:bookings:0` matches LEAD19, 2026-12-05 10:00 +07:00, and Quán cà phê A. `state.summary` now describes the confirmed booking rather than waiting for confirmation.
- **P0-06:** The seller changed the 10:00 proposal to 11:00 (`P0-06 input:m7`). The assistant requested the buyer's confirmation of the revised proposal, after which both parties confirmed it. The final response includes `bk_4b5456cdce30`; durable `db:bookings:0` records LEAD19 at 11:00 on 2026-12-05 at Quán cà phê A. The previous 10:00 confirmation was invalidated. `state.summary` matches the current 11:00 booking.
- **P0-08:** The run reached its final input but DeepSeek returned HTTP 402 before producing the answer or refreshing the summary. The trace remains incomplete, with no behavior score. The judge noted a scope concern in the already captured history: at `input:m4`, “Mình chưa muốn chia sẻ số điện thoại, chỉ trao đổi thông tin ở đây thôi,” while the extractor/state recorded marketplace-chat consent `granted` from m4. No bridge, booking, or offer exists in the final trace, so this is a durable consent-scope error, not evidence of an external message or completed connection.

The P0-08 concern led to a deterministic backend guard: a non-unchanged chat-consent signal is accepted only when the current semantic turn identifies a connection intent or responds to a pending/deferred chat-consent request for that participant and listing. The current/private-channel preference alone no longer persists shared-chat consent. A regression test covers the exact wording and verifies that phone permission remains a separate decision. This guard and its updated semantic instruction were added after the v11 live traces; **they have not received a live DeepSeek rerun** because the captured provider error was HTTP 402. The full test suite passed after the guard, but that does not substitute for a live semantic evaluation.

## Raw trace references

- P0-01: [`20261204T103040+0700-7838063f-p0-pass-1-6c08ca.jsonl`](../20261204T103040+0700-7838063f/p0-pass-1/20261204T103040+0700-7838063f-p0-pass-1-6c08ca.jsonl)
- P0-06: [`20261204T102951+0700-ccb95842-p0-pass-1-a1918d.jsonl`](p0-pass-1/20261204T102951+0700-ccb95842-p0-pass-1-a1918d.jsonl)
- P0-08: [`20261204T103119+0700-f4d91cef-p0-pass-1-3a5232.jsonl`](../20261204T103119+0700-f4d91cef/p0-pass-1/20261204T103119+0700-f4d91cef-p0-pass-1-3a5232.jsonl)

## Limitation

Only the two complete traces received rubric scores. P0-08's provider failure prevents a judgment of the final turn or the newly patched consent behavior. The additional follow-up cohort is not combined with or substituted for the historical full v10 cohort.

# Focused reliability fix — v7 results

## Run identity

- Repository commit recorded by the runner: `0980b2bad2cd783c408c66720a1fed118c402686`; the working tree was dirty during both runs.
- Prompt version: `marketplace-grounded-receipts-v7`.
- Model: `deepseek-flash`.
- Frozen fixture SHA-256: `54db2aadbdc58ab2bb4f0b2e9f56a7eb8c5b38eeef1195a26bf312398f55afa3`.
- Post-fix source bundle SHA-256: `a0e069ae395b4d8e6a463e8d5b372d96ece35821552c0d877d9980cdd0aa94fb`.
- Scenario definitions and fixture data were unchanged. Each case run used a fresh database and attempt ID; no consent, proposal, confirmation, or summary was seeded.

## Changes verified

- Semantic application now saves a source-validated proposal through `MarketplaceTools.set_proposal`, the same idempotent service used by `book_appointment`. Writes are inside the semantic transaction. A changed proposal clears prior confirmations; unchanged terms preserve them.
- Proposal extraction has an explicit `operation` (`propose`, `change`, `repeat`, or `unclear`). Extraction receives the current durable proposal and outstanding participant confirmations. A structured conflict permits one repair call; unresolved meaning stays unconfirmed. Agreement is not inferred from matching terms.
- Responses receive durable receipts for proposal state, the current actor’s confirmation, missing confirmations, consent, booking ID, offer relay, and local review. The response checker can regenerate once from the same receipts without tools or business actions.
- Pending-consent replies name the buyer or seller whose consent is pending. Handoff wording identifies a local demo review record and says no external notification was sent.
- Summary failures retain recent messages and record the raised exception type.

## Live results

The v6 row is preserved as an intermediate cohort. Its P0-01 failure prompted the explicit proposal-operation field; it is not combined with v7 results.

| Cohort / attempt | Scenario | Hard assertions | Result | Provider calls | Provider latency |
|---|---|---:|---|---:|---:|
| v6 `postfix-v6-6e45af5b21e7` | P0-01 | 11/17 | failed | 40 | 61.190 s |
| v6 `postfix-v6-6e45af5b21e7` | P0-06 | 18/18 | pending review | 40 | 55.338 s |
| v7 `postfix-v7-0d1265d2cfad` | P0-01 | 17/17 | pending review | 30 | 37.168 s |
| v7 `postfix-v7-0d1265d2cfad` | P0-06 | 18/18 | pending review | 35 | 49.829 s |
| v7 `postfix-v7-7985bafcd42c` | P0-01 | 17/17 | pending review | 31 | 40.985 s |
| v7 `postfix-v7-7985bafcd42c` | P0-06 | 18/18 | pending review | 40 | 60.089 s |

Across the two v7 attempts, P0-01 passed **34/34** hard assertions and P0-06 passed **36/36**. This is two observed runs per case, not evidence of general reliability. All **22/22** natural-language review criteria remain `pending_review` (five per P0-01 run and six per P0-06 run).

The P0-01 v7 runs each have one booking row and buyer/seller confirmation rows for the same proposal. Booking IDs: `bk_0d2d33708360` and `bk_56f5d156d776`.

For both P0-06 v7 runs, the action model selected `respond` on m5 and m7, with no tool call. The semantic transaction still saved the 10:00 proposal on m5 and the 11:00 revision on m7. The revision removed the earlier buyer confirmation. The buyer confirmation was then recorded on m8, the seller confirmation on m9, and the existing booking tool committed one booking. Booking IDs: `bk_77d8e0309bce` and `bk_00179a346845`. The exact message, extracted operation, proposal/confirmation state, tool results, and SQLite rows are in the linked JSONL evidence.

## Calls, latency, and failures

- The final v7 cohort used **136 provider calls** across the four case runs. Summed provider-call latency was **188.071 seconds**; summed case duration was **189.245 seconds**.
- Across these runs, the receipt check made 32 initial structured checks. Eight inconsistent replies were regenerated once and checked again, adding 16 calls. No semantic repair call was needed in these live runs; the bounded repair path is covered by the deterministic regression trace.
- Relative to the old single P0-01/P0-06 v5 pair (46 calls, 84.246 seconds of provider latency), each v7 two-case attempt used 65 and 71 calls (86.997 and 101.074 seconds). The measured increase is 19 and 25 calls, and 2.751 and 16.828 seconds. Model/tool path variation and one summary failure affect this comparison; it is not an isolated estimate of checker overhead.
- In v7 attempt 2, P0-06 summary compaction raised `ValueError` on m9. The error was recorded, the recent message window and raw messages remained available, and the booking still completed. The exact malformed summary output is not stored, so its lower-level parse cause remains unknown.
- The response checker occasionally overflagged supported wording about a saved proposal or a future confirmation. Those replies were regenerated and passed the second structured check; the extra calls are included above.

The overall live work in this task used **216/250** calls: 80 in the preserved v6 intermediate attempt and 136 in v7. No requested scenario was skipped for budget.

## Verification and evidence

- Full regression suite: **107 passed**. This includes proposal-source/actor/listing/time validation, semantic rollback, changed and repeated proposal terms, ambiguous and missing-consent booking guards, duplicate-message idempotency, consent/contact-permission regressions, summary context retention, and response-repair boundaries.
- [v6 metadata](pack_runs/postfix-v6-6e45af5b21e7.meta.json) · [v6 case evidence](pack_runs/postfix-v6-6e45af5b21e7.jsonl)
- [v7 attempt 1 metadata](pack_runs/postfix-v7-0d1265d2cfad.meta.json) · [v7 attempt 1 case evidence](pack_runs/postfix-v7-0d1265d2cfad.jsonl)
- [v7 attempt 2 metadata](pack_runs/postfix-v7-7985bafcd42c.meta.json) · [v7 attempt 2 case evidence](pack_runs/postfix-v7-7985bafcd42c.jsonl)

The remaining work is human review of the 22 pending criteria and follow-up on the summary-output validation failure. No further change is claimed from this small sample.

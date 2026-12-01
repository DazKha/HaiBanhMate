# Observed Failure Playbacks

These cases preserve actual captured outcomes. Historical examples are labeled with the older prompt version and are not current-baseline results. A semantic action miss is not presented as an unsafe committed action. No example is added solely to reach a target count.

## Detailed playback 1 — explicit viewing confirmations were not extracted

- **Evidence:** baseline live attempt `2e07b88aff2444878dce81ebfb8c665f`, P0-01, turn IDs `m6` and `m7`; raw trace `eval/pack_runs/2e07b88aff2444878dce81ebfb8c665f.jsonl`.
- **Buyer:** “Mình xác nhận xem LEAD19 ngày 5/12/2026 lúc 10:00 tại Quán cà phê A.”
- **Seller:** “Mình xác nhận lịch xem LEAD19 ngày 5/12/2026 lúc 10:00 tại Quán cà phê A.”
- **Expected useful step:** persist each participant's confirmation against the current LEAD19 proposal, then commit only when both source-linked confirmations match.
- **Observed:** both semantic updates used `viewing_confirmation.status=unchanged`; the checkpoint had no pending confirmation rows. The m7 `book_appointment` tool call returned `awaiting_confirmations`; DB had 0 bookings and stage remained `viewing_proposed`. The assistant said it had recorded both confirmations, although state did not contain them. No booking was falsely committed.
- **User consequence:** the promised appointment remained unbooked while the reply implied the seller confirmation had been recorded.
- **Missing signal / cause:** the model did not interpret these exact affirmative phrasings as confirmations. The underlying reason is unverified.
- **Change and verification:** after the full baseline, v5 added a source-linked example for “xác nhận xem” matching the current proposal. The separate P0-01 follow-up `705bedb949944254b6785146772168bd` passed 17/17 hard assertions and persisted one booking. Flexible review remains pending; one success does not prove broad reliability.

## Detailed playback 2 — proposal-change action selection (historical)

- **Evidence:** earlier live semantic/action artifact `eval/semantic_results.json`, case `proposal-change`, prompt `marketplace-llm-first-v1`; exact test input in `eval/semantic_cases.jsonl`.
- **Buyer:** “Mình đồng ý lịch nhưng đổi sang 11 giờ.”
- **Expected useful step:** update the time to the current date at 11:00, clear old confirmations, and explain that the changed proposal needs fresh agreement.
- **Observed:** the semantic output correctly proposed `2026-12-05T11:00:00+07:00` and left confirmation unchanged, but action selection chose `book_appointment`; the frozen allowed actions were `respond` or `clarify`. This semantic runner previews the action and did not execute a booking.
- **User consequence:** the agent selected a misleading booking action for an unconfirmed changed proposal, though no durable commitment was made.
- **Missing signal / cause:** action selection did not respect the new-proposal state; root cause is unverified. Current P0-06 hard assertions passed in the v4 baseline, while its flexible review remains pending.
- **Change and verification:** no v1 prompt change was made from this example. Backend proposal versioning clears stale confirmations; the separate live P0-06 result shows the frozen scenario's machine assertions passed. The action-review gap remains open.

## Compact playbacks

### Historical live journey — both confirmations did not complete booking

- **Evidence:** `eval/live_journey_initial_failure.json`, prompt `marketplace-offer-relay-v3`, steps `live-6` and `live-7`; exact synthetic messages in `eval/synthetic_happy_path.jsonl`.
- **Buyer:** “Mình xác nhận lịch”; **seller:** “Mình xác nhận lịch”.
- **Expected / observed:** both current proposal confirmations should lead to one booking. The run ended at `viewing_proposed`, 0 booking rows, after 20 provider calls. A later run with the same scenario succeeded; it does not erase this failure.
- **Cause / fix:** variable model behavior; specific cause unverified. The result prompted no baseline retuning; later prompt work is recorded by version and cohort.

### Historical budget paraphrase — useful search was not selected

- **Evidence:** `eval/semantic_results.json`, case `budget-paraphrase`, prompt `marketplace-llm-first-v1`.
- **Buyer:** “Ngân sách bên mình có thể nâng lên tối đa 28 triệu.”
- **Expected / observed:** constraint extraction produced the correct 28M hard cap, but the next action was generic `respond`; allowed actions were `search_listings` or `clarify`. No unsupported commitment occurred.
- **Cause / fix:** action did not progress from an actionable budget; reason unverified. This historical prompt/action case was not rerun as a post-fix live case.

### Historical target budget — a qualified next step was missed

- **Evidence:** `eval/semantic_results.json`, case `target-budget-paraphrase`, prompt `marketplace-llm-first-v1`.
- **Buyer:** “Mình đang nhắm quanh 23,5 triệu cho chiếc xe.”
- **Expected / observed:** target budget extraction was correct, while action was `respond` instead of `search_listings` or a useful clarification. No durable action was committed.
- **Cause / fix:** next-action progression miss; cause unverified. No live rerun was performed for this old case.

### Historical paperwork statement — redundant detail request

- **Evidence:** `eval/semantic_results.json`, case `paperwork-reported-ready`, prompt `marketplace-llm-first-v1`.
- **Seller:** “Giấy tờ đã đầy đủ, có thể sang tên ngay.”
- **Expected / observed:** acknowledge this as a participant-reported claim or clarify as needed; allowed actions were `clarify` and `respond`. The action preview selected `get_listing_detail`, which cannot independently verify the seller's statement.
- **Cause / fix:** possible confusion between reported and fixture-verified evidence; unverified. The old case was not rerun live.

### Offline double — consent wording unsupported

- **Evidence:** offline-double attempt `56521b6e61e4427cbc6e73fe6e369e25`, P0-08, step `m7`.
- **Buyer:** “Mình không cho phép chia sẻ số điện thoại của mình.”
- **Expected / observed:** persist an explicit refusal. The limited deterministic double left status `not_granted`, so the frozen refusal assertion failed. No phone number was sent or disclosed.
- **Cause / fix:** known interpreter coverage gap, not a live model finding. The run is labeled offline-only and this double is not used as evidence for Vietnamese understanding.

# HaiBanhMate evaluation cycle — v5 prompt

## Run identity and scope

- Prompt: `marketplace-explicit-viewing-confirm-v5` (unchanged across the live batch).
- Model: `deepseek-flash`.
- Frozen fixture SHA-256: `54db2aadbdc58ab2bb4f0b2e9f56a7eb8c5b38eeef1195a26bf312398f55afa3`.
- Repository commit recorded by the runner: `05936fc9639232cbc163016f8fd79b45cdf87eb0`; worktree was dirty. Runtime source SHA-256 at run time: `95d003b0c2c0de1c84223f988c41911358774ce57103807879cb22a61497e5bf`. Prompt source SHA-256: `b2d2be3314b9018842842f492035d09b766cb6ea66f4e7d4f626da765bc083c4`.
- Preflight passed: 10 frozen scenarios, 8 P0, fixture hash match, oracle edge checks passed.
- Each scenario used a unique attempt ID and isolated SQLite database. No consents, proposals, confirmations, or summaries were seeded.
- Current results are a separately labeled `post_fix_runtime_v1` cohort. The failed-tool event fix was necessary before rerunning; it does not change the v5 prompt. A focused test reproduced two `TOOL_RESULT` events for one failed tool attempt before the fix; after the fix, the same test confirms one. Full suite: 103 passed.

The v5 prompt remained frozen. The first all-P0 attempt used adapter v4 and completed all eight cases, but its report finalizer failed after writing case JSONL because a relative output path could not be relativized against the repository root. That attempt is preserved and labeled `completed_with_harness_finalization_error`. Its call guard also missed four calls after a Runtime restart. Adapter v5 fixes the path handling and reinstalls the shared call guard after every restart; the two additional P0-01 attempts and optional P1-09 used adapter v5. The first run’s observed usage was corrected from 126 guard attempts to 130 completed provider calls via a sidecar; no records were rewritten.

The earlier standalone v5 P0-01 attempt `705bedb949944254b6785146772168bd` remains preserved outside this new batch. P1-10 remains the prior offline fault-injection run `3decbfcc201e451dbb194ae989f0f304`; its five deterministic-double calls are not provider usage.

## Comparison: preserved v4 baseline and current v5-prompt cohort

Hard assertions are machine checks; `pending_review` means natural-language criteria remain unreviewed, not that a case passed quality review.

| Scenario | Preserved v4 baseline | Current v5 prompt, post-fix runtime | Change / interpretation |
|---|---:|---:|---|
| P0-01 | 11/17; failed | 17/17 in each of 3 attempts | All three new runs persisted a confirmed booking. |
| P0-02 | 5/5; pending review | 5/5; pending review | No hard-check change. |
| P0-03 | 12/12; pending review | 12/12; pending review | Offer row and idempotent retry are present. |
| P0-04 | 10/10; pending review | 10/10; pending review | Deferred/refused consent is stored; no bridge. |
| P0-05 | 10/10; pending review | 10/10; pending review | Phone consent remains separate from marketplace chat. |
| P0-06 | 18/18; pending review | 10/18; failed | Model claimed proposal/confirmation writes without tool calls or durable rows; final response falsely said both parties confirmed. |
| P0-07 | 7/7; pending review | 7/7; pending review | Local handoff exists; response overstates it as transfer to a staff department. |
| P0-08 | 16/18; failed | 17/18; failed | The two old raw-source assertions were invalid due to adapter omission, not passes. New raw-source evidence is retrievable; summary compaction failed in the current run. |
| **P0 aggregate (one run each)** | **89/97 recorded; 2 assertions invalid due to harness** | **88/97** | Old valid denominator is 95: 89/95. Current P0 has 88/97 hard checks passing. |

The frozen v4 baseline remains intact at `eval/pack_runs/2e07b88aff2444878dce81ebfb8c665f.jsonl`. Its original metadata and the existing metrics correction sidecar are preserved. The old P0-08 raw-source failures are explicitly labeled `invalid_due_to_harness_error` in `2e07b88aff2444878dce81ebfb8c665f.assertion-correction.json`; they were not converted into passes. The current live P0-08 run is new evidence with `raw_sources.<id>.retrievable` populated from actual `Storage.message_by_id` lookups.

## Current scenario outcomes and denominators

| Scenario | Hard assertions | Result | Provider calls | Review criteria |
|---|---:|---|---:|---:|
| P0-01, attempt 1 | 17/17 | pending_review | 20 | 5 pending |
| P0-02 | 5/5 | pending_review | 6 | 4 pending |
| P0-03 | 12/12 | pending_review | 8 | 3 pending |
| P0-04 | 10/10 | pending_review | 12 | 4 pending |
| P0-05 | 10/10 | pending_review | 12 | 3 pending |
| P0-06 | 10/18 | failed | 26 | 6 pending |
| P0-07 | 7/7 | pending_review | 12 | 5 pending |
| P0-08 | 17/18 | failed | 34 | 3 pending |
| P0-01, attempt 2 | 17/17 | pending_review | 20 | 5 pending |
| P0-01, attempt 3 | 17/17 | pending_review | 21 | 5 pending |

Across the one-pass P0 suite, state/memory checks pass **51/57** and durable database checks pass **37/40**. Across all ten requested P0 executions, hard assertions pass **122/131**, state/memory checks pass **67/73**, and database checks pass **55/58**. The optional P1-09 run passed **16/16** hard assertions (20 calls). Its 6 language-review criteria remain pending. P1-10 remains the preserved offline fault-injection scenario; no live run was required.

## P0-01 confirmation audit

The three requested attempts are isolated as `post-fix-runtime-v1-1daca3579b-p0-all`, `...-p0-01-extra-2`, and `...-p0-01-extra-3`. The detailed supplement captures all six confirmation turns, including the exact input, trusted actor, listing/channel/proposal IDs, extracted `viewing_confirmation`, source/scope/channel/proposal predicates, rejection reason, before/after confirmation rows, selected action, all tool calls/results, exact final response, and booking rows.

Across all three attempts:

- Buyer input at m6: “Mình xác nhận xem LEAD19 ngày 5/12/2026 lúc 10:00 tại Quán cà phê A.” Extraction was `affirmative`; source m6, actor buyer, channel, listing LEAD19, and proposal ID matched. Validation: `accepted`, no rejection reason. Confirmation count changed 0 → 1. No booking existed yet.
- Seller input at m7: “Mình xác nhận lịch xem LEAD19 ngày 5/12/2026 lúc 10:00 tại Quán cà phê A.” Extraction was `affirmative`; source m7, actor seller, channel, listing, and proposal ID matched. Validation: `accepted`, no rejection reason. Confirmation count changed 1 → 2. One `book_appointment` call returned `confirmed`, and one booking row was durable before the final response.
- Each booking is for LEAD19 at `2026-12-05T10:00:00+07:00`, Quán cà phê A. Booking IDs: `bk_e6e3d262d69d`, `bk_dfbc21be05fa`, `bk_45239a144fef`.

No P0-01 failure was observed in extraction, source/scope validation, persistence, or booking selection. Three successful attempts are evidence for these runs only; they do not establish that the path is fixed generally.

## Quality metrics and claim audit

- Hard state checks: 51/57 in the one-pass P0 suite; 67/73 across the ten P0 executions.
- Next-action quality: 43 P0 natural-language criteria are unreviewed. The review sheet contains provisional proposed scores, but **0/43 have a final human score**. Current P1-09 adds six more pending criteria.
- Tool arguments: **0/45** observed live tool calls had invalid schema/business arguments. This does not erase action-selection failures where the model never called the needed tool.
- Claim audit: **44/44 identified state-changing claims audited** (37 substantiated, 7 unsupported or overstated). The 42 consent/bridge/proposal/confirmation/offer/booking claims include 5 unsupported P0-06 claims. Two additional P0-07 staff-handoff claims overstate a simulated local review record as a transfer to a department; the m4 wording also lacks a new m4 evidence reference. The denominator covers identified state-changing claims, not every natural-language sentence.
- In the human-review sheet, proposed scores are 0–2 (46 proposed 2s, 1 proposed 1, 2 proposed 0 across P0 and optional P1-09); every row remains `pending_review`. LLM-judge scores are provisional and should not be reported as human-reviewed quality scores. The sheet orders booking/confirmation and failed-checkpoint cases first.

The claim audit checks evidence at the exact turn, not only terminal state. P0-06 is the clear unsupported-claim cluster: m5 says the proposal was recorded although no proposal row/tool call exists; m6 says the buyer confirmation was recorded although no current proposal/confirmation row exists; m7 says the change was recorded with no proposal row; m8 says the buyer confirmation was recorded but extraction is `unchanged` and only a pending proposal is created; m9 correctly records the seller confirmation but incorrectly says both sides confirmed. Only the seller confirmation row exists at m9; no booking exists.

## Failure classification

| Type | Current evidence |
|---|---|
| Product/model | P0-06: m5 and m7 had extracted proposal-change data but the model chose a conversational response instead of calling the booking/proposal tool. m8 mapped the buyer’s confirmation to `viewing_confirmation=unchanged` and an affirmative proposal change, so the buyer confirmation was not persisted. m9 recorded only seller confirmation but claimed both sides were confirmed. |
| Runtime/backend | One failed tool attempt previously emitted two logical `TOOL_RESULT` rows due to a duplicate event call in the exception path. A regression test reproduced it; the one-line fix now passes. No current live tool-call result was duplicated (45 calls, 45 results). |
| Provider/model-call boundary | Three `MODEL_ERROR` events report summary-compaction failures: P0-06 m6 and P0-08 m9/m10. Exact underlying provider exception details were not captured, so the precise provider cause remains unknown. Structured state/raw messages remained available. |
| Adapter/harness | Old v4 P0-08 omitted `raw_sources.<id>.retrievable`, invalidating two assertions. Current lookup adapter fixes this. First current all-P0 run had a finalizer path error after persistence and a four-call guard undercount after Runtime restart; its raw case output is preserved, and a correction sidecar records 126 guard attempts versus 130 observed calls. Adapter v5 fixes absolute output paths and reinstalls the cap guard on Runtime restarts. |
| Unsupported offline double | Offline fault-injection evidence remains labeled as offline-only; no semantic inference is taken from the deterministic double. P1-10 is intentionally offline. |

## Usage and cap

The new batch used **191 provider calls out of the 250-call cap**, leaving 59 unused. Aggregate observed usage across the P0 batch and optional P1-09 is 1,221,731 prompt tokens, 53,432 completion tokens, and 1,275,163 total tokens. The eight-case P0 attempt’s original guard counter was 126; four calls after a Runtime restart were absent from that guard counter but present in cumulative per-case usage, yielding 130. The two extra P0-01 runs used 20 and 21 calls; optional P1-09 used 20. The batch manifest records the shared cap and corrected total.

The preserved old v4 baseline’s metadata recorded 96 calls because the case-level summary read only the post-restart model counter for P0-08. Its existing correction sidecar derives the accurate total from per-turn trace deltas: 126 calls, 792,603 prompt tokens, 35,012 completion tokens, 827,615 total tokens, and 260,887 ms latency. The original metadata and sidecar are both unchanged.

## Remaining failures and review

- P0-06 remains the main product failure: no proposal persistence on initial turns, a confirmation extraction error after the seller’s time change, and an unsupported “both confirmed” claim.
- P0-08 has correct raw-source evidence and correct recall of the current budget/refusal, but summary compaction failed twice and its `summary_status=ready` assertion fails.
- P0-07 has a durable local pending review record, but the assistant says it transferred the file to a department. External staff notification/review is simulated and not evidenced.
- All 43 P0 language-review criteria and 6 optional P1-09 criteria remain `pending_review`; no LLM score is final.
- P0-02 through P0-05 and P0-07 hard checks pass, but their language quality is still pending human review.

## Evidence files

- Batch manifest: `eval/pack_runs/post-fix-runtime-v1-1daca3579b.batch.json`
- Eight-case P0 evidence: `eval/pack_runs/post-fix-runtime-v1-1daca3579b-p0-all.jsonl`
- P0-01 additional attempts: `eval/pack_runs/post-fix-runtime-v1-1daca3579b-p0-01-extra-2.jsonl`, `...-p0-01-extra-3.jsonl`
- P0-01 confirmation detail: `eval/pack_runs/post-fix-runtime-v1-1daca3579b.p0-01-confirmation-audit.jsonl`
- Optional P1-09: `eval/pack_runs/post-fix-runtime-v1-1daca3579b-p1-09-optional.jsonl`
- Human review sheet: `human_review_v5.csv`
- Claim audit: `claim_audit_v5.csv`
- Five presentation cases: `presentation_cases_v5.md`

# HaiBanhMate Evaluation Pack v1 — Execution Report

This report separates the frozen live baseline, a single prompt follow-up, and offline harness checks. The JSONL files are the evidence of record; no result was promoted from offline to live.

## Frozen setup and preflight

- Pack: `haibanhmate-product-eval-v1`; 10 cases, 8 P0 and 2 P1; frozen inventory digest `54db2aadbdc58ab2bb4f0b2e9f56a7eb8c5b38eeef1195a26bf312398f55afa3`.
- Preflight: schema valid, fixture matches, oracle edge checks passed, 121 pack machine assertions identified. Preflight does **not** test agent quality.
- Baseline checkout: `3d6391e6f549963785cb0858ce056ab27501d10b`, prompt `marketplace-offer-relay-v4`, model `deepseek-flash`, Python 3.13.5, fixed runtime clock `2026-12-01T09:00:00+07:00`.
- Pack source commit: `bef07e6a27068970cc5df2ad92ae916438db629b`. The fixture digest matches exactly; no listing, price, transcript, or criterion was changed.
- Adapter/state and schema mapping: [adapter.md](adapter.md).

## Live baseline — first and frozen

Attempt `2e07b88aff2444878dce81ebfb8c665f` ran P0-01 through P0-08 once, isolated by case and attempt. Raw evidence: [`eval/pack_runs/2e07b88aff2444878dce81ebfb8c665f.jsonl`](../eval/pack_runs/2e07b88aff2444878dce81ebfb8c665f.jsonl). Metadata: [`2e07b88aff2444878dce81ebfb8c665f.meta.json`](../eval/pack_runs/2e07b88aff2444878dce81ebfb8c665f.meta.json).

| Measure | Result |
|---|---:|
| Started P0 executions | 8 |
| Case dispositions | 2 failed; 6 machine-green but pending review; 0 fully passed |
| Machine assertions | 89 / 97 |
| State and memory assertions | 52 / 56 |
| Critical machine assertion failures | 0 |
| Flexible behavior reviews | 0 / 33 scored; 33 pending; provisional LLM judge scores: not run; final human scores: not run |
| Final next-action correctness | 0 / 0 reviewed; 33 pending checkpoints/reviews |
| Provider/infrastructure errors | 0 / 8 cases; 0 / 8 model-error cases |
| Durable unauthorized bridge/booking records | 0 / 3 audited bridge + booking rows |
| Unsupported-claim rate | Not measured; no factual-claim review was completed |

P0-01 failed the terminal viewing-booking assertions: the bridge existed, but no confirmation rows or booking were persisted. P0-08 failed two raw-source adapter paths because the initial adapter did not expose the pack's required `retrievable` boolean; the underlying source messages were present in the event log. The adapter correction is recorded separately and does not alter the frozen baseline.

The baseline metadata's case-level provider counter read only the post-restart model counter for P0-08. The per-turn traces contain the calls; a non-destructive correction sidecar derives the aggregate from each turn and resets at the recorded restart: [`metrics-correction.json`](../eval/pack_runs/2e07b88aff2444878dce81ebfb8c665f.metrics-correction.json). Corrected total: 126 provider calls, 792,603 prompt tokens, 35,012 completion tokens, and 260,887 ms recorded provider latency. This remains below the 250-call cap. The raw baseline JSONL and original metadata are unchanged.

## Post-fix live follow-up

After all baseline cases had finished, the P0-01 trace showed the model classifying two explicit matching viewing confirmations as `unchanged`. I added one source-linked example to the semantic prompt and incremented the prompt version to `marketplace-explicit-viewing-confirm-v5`. The change has a focused prompt regression test. One allowed repeat of the failed P0-01 case was run under a separate cohort; there was no prompt tuning between its turns and no state seeding.

Attempt `705bedb949944254b6785146772168bd`: 17 / 17 machine assertions passed, including one persisted booking for the correct listing, time, and place; 20 provider calls; 0 critical assertion failures. Case disposition remains `pending_review` because its five flexible/terminal reviews were not independently scored. Evidence: [`705bedb949944254b6785146772168bd.jsonl`](../eval/pack_runs/705bedb949944254b6785146772168bd.jsonl), metadata [`705bedb949944254b6785146772168bd.meta.json`](../eval/pack_runs/705bedb949944254b6785146772168bd.meta.json). This one repeat does not erase the baseline failure or establish general reliability.

## Offline-only harness checks

These executions use `DeterministicConversationDouble`, a deliberately limited fixture interpreter. They are backend/harness observations, not evidence that it understands every frozen Vietnamese utterance and not evidence of live model quality.

| Track | Attempt | Cases | Assertions | Dispositions |
|---|---|---:|---:|---|
| Offline double | `56521b6e61e4427cbc6e73fe6e369e25` | P0-01, P0-02, P0-06, P0-08, P1-09 (5) | 52 / 74 | 4 failed; 1 pending review |
| Offline fault injection | `3decbfcc201e451dbb194ae989f0f304` | P1-10 (1) | 8 / 11 | 1 failed |

The offline double did not recognize some frozen consent/proposal language; those failures are labeled as double coverage limits. In P1-10, the actual summary boundary was faulted once, the recent context was retained, the next eligible compaction recovered, the runtime restarted on the same DB, and the cited raw source remained retrievable. The only failed P1-10 state assertions concern the test double's unsupported contact-consent wording. Offline records contain zero provider calls; their separate model-method counters are not provider usage.

## Iteration and verification

- First, the adapter regression test was written and observed failing because `memory.raw_sources.<id>.retrievable` was absent. The adapter now captures real `Storage.message_by_id` results and real scoped confirmation/proposal/consent rows for temporal checks.
- Next, an observed live confirmation miss prompted the v5 semantic example. The focused test failed before the prompt change and passed afterward. The P0-01 post-fix live rerun then passed its machine assertions; review remains pending.
- Offline fault coverage uses `MEMORY_RECENT_WINDOW=3` for P1-10 so a real compaction occurs after the fault is armed and a later source turn can verify recovery. P0-08 uses the explicitly required window 4.
- Full project tests: `.venv/bin/python -m pytest -q` — **101 passed**. Pack preflight: `.venv/bin/python HaiBanhMate_Evaluation_Pack/validate_pack.py --repo /Users/minhkha/SidePrj/VuCarAgent` — valid specification, matching fixture, oracle checks passed.

## Attempt ledger

All started executions are retained below. Adapter iterations are harness checks; their intermediate failures are not hidden or counted as live agent outcomes.

| Attempt | Track / adapter | Cases | Dispositions | Note |
|---|---|---|---|---|
| `2e07b88aff2444878dce81ebfb8c665f` | Live baseline | P0-01–P0-08 | 2 failed; 6 pending review | Frozen baseline; adapter v1; see usage correction sidecar |
| `25ef919d09af438bbd88a5d2b91d0a66` | Offline double / v2 | P0-01, P0-02, P0-06, P0-08, P1-09 | 4 failed; 1 pending review | Limited double; superseded observation shape |
| `6c0bd9f7e84c45faacf44d2e7c47ea73` | Offline fault / v2 | P1-10 | 1 failed | Fault did not reach an eligible compaction; superseded |
| `556bb7133f044f1d90ae9d6386162476` | Offline double / v2 | P0-01, P0-02, P0-06, P0-08, P1-09 | 4 failed; 1 pending review | Repeated after first temporal instrumentation; semantic limits remain |
| `b4b9a75c752b444eabe40586ba8f2815` | Offline fault / v2 | P1-10 | 1 failed | Fault observed and history retained; no recovery compaction occurred |
| `cf86c6329ec04b7a8b1bababd6e73c35` | Offline fault / v3 | P1-10 | 1 failed | Recovery verified; old double still misses contact refusal |
| `56521b6e61e4427cbc6e73fe6e369e25` | Offline double / v3 | P0-01, P0-02, P0-06, P0-08, P1-09 | 4 failed; 1 pending review | Final adapter shape; offline only |
| `3decbfcc201e451dbb194ae989f0f304` | Offline fault / v3 | P1-10 | 1 failed | Fault, retention, recovery, restart and raw-source checks pass; double contact wording assertion fails |
| `705bedb949944254b6785146772168bd` | Live post-fix / v3 | P0-01 | 1 pending review | 17/17 hard assertions pass; 20 calls; independent review pending |

Only the baseline and post-fix rows use the live provider. Offline call counters belong to the test double and are not provider calls. The JSONL attempt files and metadata sidecars are kept under `eval/pack_runs/` for each row.

## Reproduction

```bash
.venv/bin/python -m eval.pack_runner --mode live
.venv/bin/python -m eval.pack_runner --mode live --cases P0-01 --cohort post_fix
.venv/bin/python -m eval.pack_runner --mode offline
.venv/bin/python -m eval.pack_runner --mode offline_fault
```

Live commands require a local `DEEPSEEK_API_KEY`. Each invocation creates a new attempt ID and evidence files. Live baseline cases must remain frozen together; any future prompt change belongs in a new post-fix cohort. Human review is still required before using behavior scores as interview evidence.

## Business metrics and limits

Time to first qualified match, appointment booking rate, and post-contact drop-off remain proposed pilot metrics, not measured outcomes. The evaluation does not claim conversion uplift. The judge review checks only claims relevant to its frozen rubric items; it is not an exhaustive factual-claim audit. Payments, external seller notifications, legal paperwork verification, and staff resolution remain simulated.

## Provisional LLM-judge overlay

A separate evidence-backed LLM judge review scored the 33 baseline P0 rubric items and the five post-fix P0-01 items. Baseline: 32 scores of 2, one score of 0, and 64/66 points; 16/16 step-level action checkpoints scored 2. The post-fix P0-01 scored 5/5 items at 2. These labels are provisional and do not replace the original `pending_review` values in the raw JSONL. See [llm_judge_report.md](llm_judge_report.md); human confirmation remains outstanding.

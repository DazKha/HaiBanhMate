# Evaluation Pack Run — post-fix-runtime-v1-1daca3579b-p0-all

Cohort: `post_fix_runtime_v1`; frozen scenarios and inventory.

- Mode: `live`
- Commit: `05936fc9639232cbc163016f8fd79b45cdf87eb0`
- Prompt: `marketplace-explicit-viewing-confirm-v5`
- Model: `deepseek-flash`
- Fixture SHA-256: `54db2aadbdc58ab2bb4f0b2e9f56a7eb8c5b38eeef1195a26bf312398f55afa3`
- Provider calls: 130
- Provider call attempts: 126
- Offline test double calls (not provider calls): 0

## All started case dispositions

- `failed`: 2
- `pending_review`: 6

## Review and metric boundaries

Natural-language reviews remain `pending_review` until independently scored with evidence. No semantic score or unsupported-claim rate is inferred from hard assertions. Offline-double results describe only the named limited test double and are not live model evidence.

Product outcomes such as appointment booking rate and time to first qualified match remain proposed pilot metrics; this pack does not measure them.

Harness note: adapter finalization failed after case persistence because output_dir was relative. All eight case rows are retained; see the metrics-correction sidecar for the four-call guard undercount.

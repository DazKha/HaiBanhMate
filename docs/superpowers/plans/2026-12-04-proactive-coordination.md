# Proactive Coordination Improvement Plan

> **For agentic workers:** Use the existing LangGraph runtime and SQLite storage. Keep this plan in the implementation amend; the original branch history is intentionally preserved.

**Goal:** Make HaiBanhMate move validated buyer and seller intent across the two private demo lanes and advance the deal toward a mutually confirmed viewing.

**Architecture:** Keep the current four-node Runtime, DeepSeek semantic extraction, five tools, SQLite checkpointer/business records, and role-filtered Streamlit chat. Add a small idempotent SQLite coordination-request/outbox record; require the model to match seller replies to pending tasks, then validate actor, listing, source quote, and task ownership in backend code. Build outbound text from source evidence and durable receipts. Let existing guards remain authoritative for offers, consent, proposal versions, and bookings.

**Tech Stack:** Python 3.13 environment, LangGraph, Pydantic, DeepSeek API, SQLite, Streamlit, pytest.

## Global Constraints

- No multi-agent orchestration, external messaging, queue, broker, or workflow service.
- No external-delivery claim; outbound messages are local marketplace-demo messages.
- Participant reports remain reported, not verified; paperwork holds require local review resolution.
- No channel without listing-scoped consent from buyer and seller.
- No booking without a durable booking ID and current proposal confirmations from both parties.
- Preserve frozen baseline results and fixtures; write all new evaluation results under a new cohort.
- Amend `implementation` HEAD only after verification, preserving its identities, message, and dates; push only with force-with-lease against the captured SHA.

## File Map

- `marketplace/storage.py`: durable idempotent coordination requests, message records, and queries.
- `marketplace/schemas.py`, `marketplace/deepseek.py`: typed semantic response matching and prompting.
- `marketplace/graph.py`: evidence validation, outbox generation, receipt consistency, proactive next actions, and tool booking progression.
- `marketplace/ui.py`, `app.py`: role-visible coordination, current deal status, activity, and workflow-backed shortcuts.
- `tests/`: coordination, audience, deduplication, provenance, offer receipt, and booking regression coverage.
- `eval/`: new repeated live P0 cohort, focused real-model coordination journeys, judge evidence, and report; never overwrite baseline runs.
- `docs/decision-log.md`, `docs/ui-walkthrough.md`, `README.md`: policy and reproducible handoff updates.

## Execution Tasks

1. Finish the source trace and record exact failure points; inspect the frozen scorecard, previous P0-03/P0-06/P0-07/P0-08 evidence, and existing UI behavior.
2. Add a durable, deduplicated coordination-task record for listing questions, scoped chat consent requests, and viewing proposals. Persist source/target participant, listing, task status, evidence, and every generated local message.
3. Extend semantic extraction to identify a seller response to one pending task. Validate task ownership, active listing/seller, current source message, and exact evidence before resolution; keep ambiguous or unrelated replies open.
4. Emit private seller-facing question/consent/viewing requests and buyer-facing source-grounded seller replies. Derive offer receipts from SQLite so later turns cannot contradict a durable relay. Keep counteroffers pending buyer decision.
5. Make the current transaction blocker and next participant visible. After both participants confirm the same persisted proposal, route through the existing booking guard and idempotent tool.
6. Improve the two-lane Streamlit demo with real deal/status/activity data and contextual actions that call `Runtime.invoke` with natural-language messages; preserve inspectors.
7. Add deterministic regressions and run the full existing suite. Run two isolated live attempts for every frozen P0 case plus focused live coordination variations; independently judge saved traces and validate evidence references.
8. Inspect and fix actual failures, rerun impacted live cases, launch Streamlit, and exercise the buyer/seller journey in the UI. Record real costs, calls, latency, failures, and limits.
9. Update README/report/walkthrough and the decision log, inspect the final diff, amend the original HEAD with exact metadata preservation, and force-with-lease push only if the remote SHA is still unchanged.

## Audit Findings (before changes)

- `Runtime._apply_semantic_update_mutating` stores `verification_requests` in checkpoint state only. It does not create a participant-facing seller request or match a seller answer to a request.
- `Runtime.update_state` hand-builds offer relay messages, but `Runtime._build_action_receipts` reads `state.offer_result`; `update_state` resets that transient field every turn. The durable `offers` row is not consulted, which explains how P0-03 could say “not forwarded” after an offer relay event.
- Consent and viewing preconditions are enforced in `MarketplaceTools` and `Runtime.execute_tools`, but there is no general outbox to privately ask the missing participant or deliver a proposal to the other lane. `visible_messages` handles ordinary messages and `offer_messages` only.
- Proposal/confirmation storage and booking guards are already scoped and conservative; P0-06’s historical issue is inconsistent narration/coordination after state mutation, not permission to weaken these checks.
- The existing scorecard uses deterministic DB/state assertions for invariants and an evidence-grounded LLM judge for behavior. The frozen P0-03 trace has the relay inconsistency; P0-06 is not judgeable due to invalid judge evidence; P0-07 retains a reported seller claim while the review hold remains unresolved; P0-08 shows avoidable repeated detail attempts.
- Local `.env` provides a DeepSeek credential, and the existing baseline test suite passed before implementation: 107 passed. The repository has no slide deck/PDF; available README, docs, and frozen evaluation pack are the scope references.

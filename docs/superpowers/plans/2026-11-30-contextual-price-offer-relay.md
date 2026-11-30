# Contextual price offer relay Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let a buyer explicitly authorize a listing-specific offer to be relayed once to the seller in the local demo, using prior conversation context without repetitive confirmation.

**Architecture:** DeepSeek extracts a source-linked `offer_instruction`; Runtime validates the current buyer message and atomically persists a locally relayed offer record/message. The offer is a participant-authorized action already present in the buyer's utterance, so the backend does not ask the language model to reconfirm it. This remains a local simulation and does not create a shared chat channel.

**Tech Stack:** Python 3.13, Pydantic, LangGraph, Streamlit, SQLite, DeepSeek-compatible Chat Completions.

## Global Constraints

- Keep the existing four graph nodes and five public tool names.
- Keep LLM semantic extraction and action selection; do not add regex/keyword intent policy.
- Backend validates actors, evidence, listing scope and current offer status before relay.
- Do not treat a price offer as marketplace-chat consent or a completed negotiation.
- Offers live in an SQLite `offers` table with a unique idempotency key; raw `AGENT_ACTION` events retain each relay/response for audit.
- Store all buyer/seller/assistant messages and offer actions in existing checkpoint/event persistence.
- Test with isolated SQLite databases and deterministic doubles; live smoke may use configured credentials only in a temporary database.

---

### Task 1: Structured offer semantics and user-facing decision

**Files:**
- Modify `marketplace/schemas.py`
- Modify `marketplace/deepseek.py`
- Test `tests/test_llm_first_architecture.py`

**Interfaces:**
- Add `OfferInstruction` with status (`unchanged`, `considering`, `authorized`, `withdrawn`, `seller_accepted`, `seller_declined`, `seller_countered`, `unclear`), offered/counter amount, listing ID, source message ID and exact evidence text. A current authorized utterance can include its amount or refer to a recent buyer offer.
- Add required `offer_instruction: OfferInstruction` to `SemanticUpdate`, with `unchanged` as the default status in test/helper constructors.
- The extraction prompt distinguishes a buyer's budget, a listing/seller price, an offer, and an instruction to relay. The action prompt says current explicit authorization to forward an already specified offer must not be reconfirmed.

- [ ] Add Pydantic tests for unchanged, considering, authorized and unclear offers and export compatibility.
- [ ] Run those tests and confirm the new field/schema expectations fail before implementation.
- [ ] Add the typed model and schema field, preserving strict validation.
- [ ] Add prompt examples for a two-message offer plus “bạn chuyển lời cho mình”, and for an ambiguous “30tr nha bạn”.
- [ ] Run the targeted schema/prompt tests.

### Task 2: Validate and persist current offer state

**Files:**
- Modify `marketplace/schemas.py`
- Modify `marketplace/graph.py`
- Test `tests/test_offer_relay.py`

**Interfaces:**
- `Runtime._apply_semantic_update_mutating` stores `pending_price_offer` only after source IDs, exact evidence, buyer actor, amount and listing association validate.
- An `authorized` offer must cite the current buyer message; the amount/listing may be sourced from a recent unwithdrawn buyer offer for the same listing.
- Add `offers` in `Storage._init` with unique `offer_id` and idempotency key; `Storage.count(table)` accepts only a fixed table allowlist.
- The offers table is durable business state; the graph checkpoint exposes `last_relayed_offer`. Seller response statuses require a current seller message and a previously relayed offer for that listing.

- [ ] Add Runtime.invoke tests for same-turn authorized offer, prior offer plus current relay instruction, seller response to a relayed offer, seller-authored buyer offer rejection, and mismatched listing rejection.
- [ ] Run those tests and confirm they fail for missing schema/state support.
- [ ] Implement evidence lookup through current/recent/source raw messages, exact source actor/scope checks, positive integer amount validation, and active/unique listing association. Accept a new active listing only from a unique current model/year/explicit-ID reference backed by inventory.
- [ ] Keep updates within the existing semantic savepoint so invalid offer data rolls back as one semantic transaction.
- [ ] Persist authorized offer rows in the semantic transaction and attach source/authorization message IDs.
- [ ] Run the targeted regression tests.

### Task 3: Relay once and show the correct audience

**Files:**
- Modify `marketplace/schemas.py`
- Modify `marketplace/graph.py`
- Modify `marketplace/ui.py` only if presentation formatting needs adjustment
- Test `tests/test_offer_relay.py` and `tests/test_ui.py`

**Interfaces:**
- `Runtime.update_state` relays only when the validated current semantic update has `offer_instruction.status='authorized'` and its cited buyer quote/current listing/amount pass backend checks.
- Successful relay persists one idempotent offers row, appends a factual agent message with `audience='seller'` and no `channel_id`, and records the action. Buyer receives a concise confirmation that the offer was relayed in this local demo.

- [ ] Add Runtime.invoke tests for current offer authorization, seller-only audience, no shared channel, one offer row, exact seller scope, and relay-existing idempotency after Runtime restart.
- [ ] Add negative tests for considering offers, unsupported amounts, seller-authored offers, unavailable/mismatched listing and relay-existing in a different active listing.
- [ ] Verify the existing stable idempotency key reuses the offer row and seller-directed message on repeat/restart without a second send.
- [ ] Include offer messages/current offer outcome in shared model context so follow-up replies do not trigger the same confirmation again.
- [ ] Run offer, graph and UI tests.

### Task 4: Evaluation, docs and verification

**Files:**
- Modify `eval/report.md`
- Modify `docs/decision-log.md`
- Modify `README.md` and `docs/ui-walkthrough.md`
- Regenerate `schemas/tool_schemas.json`, `schemas/state_schema.json`, and `schemas/semantic_update_schema.json`
- Test existing evaluation and app tests

- [ ] Add a labeled synthetic Runtime.invoke scenario matching the screenshot and assert each step's allowed result.
- [ ] Define expected state/action before running; keep existing case labels unchanged.
- [ ] Regenerate schemas from code and validate a real checkpoint state with the exported schema.
- [ ] Run the full test suite, offline replay, synthetic happy path, and Streamlit AppTest.
- [ ] If `.env` has a configured credential, run a temporary-database DeepSeek smoke and record only action/status/model usage metadata.
- [ ] Document that seller relay is a local simulated agent message, distinct from shared-chat consent and external delivery.

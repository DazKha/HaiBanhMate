# Guided Demo UI Implementation Plan

> **For agentic workers:** Use executing-plans to implement these tasks in order. Steps use checkbox syntax for tracking.

**Goal:** Present the existing marketplace agent as a clear buyer/seller journey with one-click reviewer evidence.

**Architecture:** Keep `Runtime` as business owner. Add pure display mapping helpers in `marketplace/ui.py`; compose them in `app.py` using Streamlit containers, columns, and native widgets. UI session state stores only presentation choices.

**Tech Stack:** Python, Streamlit, pytest, existing LangGraph runtime.

## Global Constraints

- Use observed state/tool data only; never infer consent or booking from text.
- Preserve imported historical visibility assumptions and label role simulation.
- Keep existing local handoff and feedback actions available.
- Do not change graph, storage, or tool business rules.

---

### Task 1: Pure journey and presentation mapping

**Files:** Create `marketplace/ui.py`; create `tests/test_ui.py`.

**Interfaces:** `journey_steps(state: dict) -> list[dict]`; `listing_cards(state: dict) -> list[dict]`; `visible_messages(state: dict, role: str) -> list[dict]`; `context_snapshot(state: dict) -> dict`.

- [ ] Write tests for recorded booking/channel milestones, unknown listing fields, and audience filtering. Make each test fail before implementation.
- [ ] Implement small mapping helpers driven solely by state. Use `Chưa rõ` for unknown fields and preserve result order.
- [ ] Run `pytest tests/test_ui.py -q` and the existing app test.
- [ ] Commit only these files.

### Task 2: Compose guided Streamlit screen

**Files:** Modify `app.py`; optionally create `.streamlit/config.toml` for theme.

**Interfaces:** Import Task 1 helpers. Existing `Runtime.invoke`, `Runtime.get_state`, `Runtime.resolve_handoff`, and `Runtime.record_feedback` keep their signatures.

- [ ] Add a failing source-level or Streamlit AppTest check for visible role/audience controls and retained reviewer controls.
- [ ] Replace the bare page with header scenario selector, journey rail, chat column, context panel, and native listing cards. Add narrow-layout handling with Streamlit containers and columns.
- [ ] Render honest empty, model error, pending proposal, handoff and booked states. Keep chat input and inspector/feedback actions wired to the existing runtime.
- [ ] Run focused UI tests, then `pytest -q`.
- [ ] Commit only UI files and related tests.

### Task 3: Manual review and docs

**Files:** Modify `README.md` only for new UI instructions; create a short screenshot or review note under `docs/` if useful.

- [ ] Start Streamlit locally and inspect desktop and narrow layouts.
- [ ] Walk c1, c2, c3 and the synthetic booking scenario; record any limitations or corrections.
- [ ] Run `pytest -q`, check `git diff --check`, and verify app launch before completion claims.
- [ ] Commit UI documentation and report the observed checks.

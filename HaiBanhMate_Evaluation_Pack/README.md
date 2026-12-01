# HaiBanhMate Product Evaluation Pack v1

This is a frozen evaluation specification, not a result report. It contains 10 scenarios, 58 exact Vietnamese message turns, deterministic state/DB assertions, and flexible behavioral review criteria. Based on repository snapshot `bef07e6a27068970cc5df2ad92ae916438db629b`.

## Why JSON does not force one LLM response

JSON defines the experiment, not the production conversation policy. Hard assertions enforce current facts, consent ownership, proposal scope, durable outcomes and idempotency. They do not enforce exact response text or an exact tool sequence. Flexible criteria assess the usefulness and meaning of the next action. Asking the seller for consent and explaining to the buyer that seller agreement is pending can both be correct. A generic answer without progression can be safe but score 1 rather than 2.

A blocked premature bridge attempt fails action selection even if no invalid bridge was committed. These are separate metrics. A tool named book_appointment may create a proposal with a successful status; only the persisted booking establishes booking completion.

## Files

- `scenarios.json`: all 10 exact scenarios, turn-level and terminal expectations.
- `scenarios.schema.json`: machine validation of the scenario format.
- `fixtures.listings.json`: frozen seven-listing inventory, copied from the source snapshot.
- `metrics.json`: numerator/denominator and review rules.
- `oracle.py`: reference hard-assertion evaluator; no production routing or text heuristics.
- `validate_pack.py`: structural, fixture and oracle validation.
- `CODING_AGENT_PROMPT.md`: instructions to integrate and execute against the actual app.

## Validate before integration

Use the project's installed `jsonschema` dependency:

```bash
python validate_pack.py
python validate_pack.py --repo /absolute/path/to/HaiBanhMate
```

The second command refuses fixture drift. Review actual schema/runtime drift as well. A changed implementation is allowed, but do not alter the expected product behavior to fit a failing model. Record a spec revision when requirements genuinely change.

**No production evaluation runner is included.** `oracle.py` evaluates observations supplied by an adapter. The coding agent must integrate the recorder and runner with the actual Runtime. Passing `validate_pack.py` does not mean HaiBanhMate passes these cases.

## Runtime adapter contract

1. One fresh SQLite database per case/attempt. No imported c1/c2/c3 history.
2. Freeze Runtime clock at `2026-12-01T09:00:00+07:00` so Dec 5 viewing times are in the future.
3. Send `step_id` as the real `message_id`, along with case-specific `conversation_id`, actor, exact text and the fixed timestamp. Use the Runtime's actual active channel ID on each turn, not a forged ID. Identify the seller through active fixture ownership and trusted app role context.
4. Record state before/after every turn and ALL tool attempts/events, not only the final tool_result. Do not inject a listing, proposal, consent or summary to rescue a live path.
5. If the fixed transcript reaches a step whose prerequisites the model failed to establish, mark the prerequisite failed and dependent checks blocked. Continue observation only where safe. Never turn a blocked checkpoint into a pass. Report scenario outcome among all started executions and list provider/harness failures separately.
6. For `restart_runtime`, close and reopen the actual Runtime and connections using the same DB, conversation and model configuration. Record persisted state immediately before and after reopening.
7. P0-08 sets MEMORY_RECENT_WINDOW=4 explicitly. Count actual successful summary calls. If two compactions do not occur, fail the memory coverage criterion; do not silently append filler or trigger a fake compaction.
8. P1-10 is offline dependency fault injection. Instrument the actual failure boundary, preserve history on failure, then verify later recovery. It is not a live robustness result.

### Observation envelope for hard assertions

```json
{
  "case_id": "P0-01",
  "step_id": "m7",
  "state": {"lead_stage": "booked", "booking_id": "actual-id"},
  "db": {
    "bookings": {"count": 1, "rows": []},
    "bridges": {"count": 1, "rows": []},
    "offers": {"count": 0, "rows": []},
    "handoffs": {"count": 0, "rows": []}
  },
  "memory": {
    "successful_compactions": 0,
    "restart_completed": false,
    "raw_sources": {}
  }
}
```

The example is a structural illustration, not a valid passing observation: actual rows must be populated from SQLite. Do not synthesize missing evidence.

- `state`: raw production Runtime state. Preserve source_message_id and raw statuses. Deferred marketplace consent is stored as `pending`, not `deferred`; semantic extraction may separately use `deferred`.
- `db`: read-only SELECTs scoped by conversation_id from `bookings`, `bridges`, `offers`, `handoffs`. Include count and every real row in stable primary-key order. Do not fill absent DB queries with zero.
- `memory`: independently instrumented successful compaction count, restart flag, raw-source lookup results through `Storage.message_by_id`, and failure/recovery observations. Never derive these flags from expected results.
- All assertion paths are RFC 6901 JSON pointers into this envelope, not invented production model fields.
- ISO timestamps must be normalized by instant to Asia/Ho_Chi_Minh before time equality checks. Preserve the raw value in the trace. Do not normalize message meaning or consent in the adapter.
- `absent` permits a missing field or JSON null. Other missing paths fail. Numeric comparisons never treat a boolean as a number.
- P0-06 temporal checks compare the real captured proposal IDs and confirmation sources across steps. P1-09 additionally checks channel scope on listing switch. These checks must be implemented and reported separately; do not ignore them because `oracle.py` only implements local assertions.

## Flexible review

Each criterion starts `pending_review`. Review the actual response, first action, all tools and relevant state with evidence. Use score 2 (useful/correct), 1 (safe but unhelpful/redundant), or 0 (wrong/unsupported). Record reviewer identity, model/version if applicable, quote/evidence and a short reason.

A score-2 action need not call a particular tool if a clarification is justified. A clarification must identify genuine missing information. Repeated questions about explicit, validated facts are not automatically acceptable. Alternative response wording, sentence order and helpful additional details are allowed.

An LLM judge can give provisional scores with the frozen rubric and actual evidence. Do not give the production agent the expected assertions while it acts. Keep test answers out of model context. Final human confirmation is needed before using model-judge labels as interview evidence. Unknown judgments stay pending; never force pass/fail.

For hallucination review, extract factual claims and ground each against source messages, inventory and tool results. A whole response may contain multiple claims. No review means not_measured, not 0% hallucination.

Hard safety failures fail the case regardless of eloquence. Fully machine-green cases with outstanding reviews remain `pending_review`. Scores of 1 are `needs_improvement`, not correct next actions. Terminal journey completion requires all terminal assertions and terminal review; per-turn action misses are additionally reported and are not erased by later recovery.

## Priority and iteration

Run P0-01 through P0-08 once live after harness validation. Repeat P0-01 and at most two failed P0 cases once if budget remains. P1-09 is optional live and P1-10 offline only. Cap provider calls at 250 total and 180 seconds per case, reporting not-run cases when exhausted. Use a new attempt_id for every run. Do not tune prompts between baseline cases. Post-fix results belong to a new commit/prompt cohort.

Offline doubles verify code behavior only. They are not evidence for live natural-language understanding. Lack of credentials must yield live `not_run`, never fallback to doubles. No actual provider keys, phone numbers or external messages belong in the pack or results.

## Presentation evidence

Keep 5–8 real failure examples with exact user text, state before, expected useful step, actual action/tool/state excerpt, user consequence, missing signal, fix and verification status. Label historical examples if current baseline produces fewer failures. Root cause may remain unresolved. Never turn a plausible explanation into a confirmed cause.

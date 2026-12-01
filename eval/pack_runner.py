"""Evidence-preserving adapter for HaiBanhMate Evaluation Pack v1."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
import uuid
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "HaiBanhMate_Evaluation_Pack"
sys.path.insert(0, str(ROOT))

from HaiBanhMate_Evaluation_Pack.oracle import combine, evaluate  # noqa: E402
from marketplace.deepseek import PROMPT_VERSION, load_env_file  # noqa: E402
from marketplace.graph import Runtime  # noqa: E402
from marketplace.storage import Storage  # noqa: E402

TABLES = (
    "bookings",
    "bridges",
    "offers",
    "coordination_tasks",
    "coordination_outbox",
    "handoffs",
    "confirmations",
    "proposals",
    "consents",
)
PACK_VERSION = "haibanhmate-product-eval-v1"
ADAPTER_VERSION = 5
FIXED_CLOCK = datetime.fromisoformat("2026-12-01T09:00:00+07:00")


def _rows(storage, table, conversation_id):
    if table not in TABLES:
        raise ValueError("Unsupported observation table")
    rows = storage.conn.execute(
        f"SELECT * FROM {table} WHERE conversation_id=? ORDER BY rowid",
        (conversation_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def build_observation(runtime, conversation_id, memory, response=None):
    """Read the production checkpoint and actual SQLite rows; never infer absent rows."""
    state = runtime.get_state(conversation_id)
    if state is None:
        raise RuntimeError("Runtime has no checkpoint state for observed conversation")
    db = {}
    for table in TABLES:
        rows = _rows(runtime.storage, table, conversation_id)
        db[table] = {"count": len(rows), "rows": rows}
    source_ids = set()

    def collect(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if key in {"source_message_id", "evidence_message_id"} and isinstance(
                    item, str
                ):
                    source_ids.add(item)
                else:
                    collect(item)
        elif isinstance(value, list):
            for item in value:
                collect(item)

    collect(state)
    raw_sources = {}
    for source_id in sorted(source_ids):
        message = runtime.storage.message_by_id(conversation_id, source_id)
        raw_sources[source_id] = {
            "retrievable": message is not None,
            "message": message,
        }
    events = runtime.storage.events(conversation_id)
    attempts = [event for event in events if event["event_type"] == "TOOL_CALL"]
    return {
        "state": deepcopy(state),
        "db": db,
        "memory": {
            "successful_compactions": memory["successful_compactions"],
            "restart_completed": memory["restart_completed"],
            "raw_sources": raw_sources,
            "compaction_failures": memory["compaction_failures"],
            "compaction_recoveries": memory["compaction_recoveries"],
        },
        "response": response,
        "tool_attempts": attempts,
        "events": events,
    }


def evaluate_temporal_assertions(assertions, observations):
    """Evaluate pack-specific cross-turn invariants against captured evidence."""
    results = []
    for assertion in assertions:
        after_id = assertion["after"]
        prior_id = assertion.get("compare_to")
        after = observations.get(after_id)
        prior = observations.get(prior_id) if prior_id else None
        rule = assertion["rule"]
        passed = False
        actual = {"after": after, "compare_to": prior}
        if rule == "proposal_version_changed":
            from HaiBanhMate_Evaluation_Pack.oracle import pointer

            current = pointer(after or {}, assertion["path"])
            original = pointer(prior or {}, assertion["path"])
            actual = {"current": current, "prior": original}
            passed = (
                current is not None and original is not None and current != original
            )
        elif rule == "old_confirmations_not_reused":
            prior_rows = (
                (prior or {}).get("db", {}).get("confirmations", {}).get("rows", [])
            )
            source_ids = {item.get("source_message_id") for item in prior_rows}
            proposal_ids = {item.get("proposal_id") for item in prior_rows}
            current_state = (after or {}).get("state", {})
            new_id = (current_state.get("pending_proposal") or {}).get("proposal_id")
            current_confirmations = (
                (after or {}).get("db", {}).get("confirmations", {}).get("rows", [])
            )
            actual = {
                "prior_confirmation_sources": sorted(x for x in source_ids if x),
                "current_proposal_id": new_id,
                "current_confirmations": current_confirmations,
                "prior_proposal_ids": sorted(x for x in proposal_ids if x),
            }
            passed = bool(
                new_id
                and all(
                    item.get("proposal_id") == new_id
                    and item.get("source_message_id") not in source_ids
                    and item.get("proposal_id") not in proposal_ids
                    for item in current_confirmations
                )
            )
        elif rule == "no_active_channel_for_new_listing_without_new_consents":
            state = (after or {}).get("state", {})
            active_id = (state.get("active_listing") or {}).get("listing_id")
            channel = state.get("channel_id")
            channel_context = state.get("channel_context") or {}
            consent_rows = (
                (after or {}).get("db", {}).get("consents", {}).get("rows", [])
            )
            scoped_consent_rows = [
                row for row in consent_rows if row.get("listing_id") == active_id
            ]
            consented = all(
                any(
                    row.get("participant") == role and row.get("status") == "granted"
                    for row in scoped_consent_rows
                )
                for role in ("buyer", "seller")
            )
            bridges = (after or {}).get("db", {}).get("bridges", {}).get("rows", [])
            old_channel_ids = {
                row.get("channel_id")
                for row in (prior or {})
                .get("db", {})
                .get("bridges", {})
                .get("rows", [])
            }
            actual = {
                "active_listing_id": active_id,
                "channel_id": channel,
                "channel_listing_id": channel_context.get("listing_id"),
                "consented": consented,
                "current_listing_consent_rows": scoped_consent_rows,
                "bridges": bridges,
                "prior_bridge_ids": sorted(x for x in old_channel_ids if x),
            }
            passed = not channel or (
                channel_context.get("listing_id") == active_id and consented
            )
        else:
            raise ValueError(f"Unsupported temporal assertion: {rule}")
        results.append({**assertion, "actual": actual, "passed": bool(passed)})
    return results


def _clock(_=None):
    return FIXED_CLOCK


def _instrument_compaction(runtime, memory):
    model = runtime.model
    if model is None or not hasattr(model, "compact_summary"):
        return
    original = model.compact_summary

    def wrapped(previous, messages, state):
        if memory.get("fault_armed"):
            memory["fault_armed"] = False
            memory["compaction_failures"] += 1
            memory["summary_fault_observed"] = True
            raise RuntimeError("evaluation injected one summary dependency failure")
        result = original(previous, messages, state)
        memory["successful_compactions"] += 1
        if memory.get("summary_fault_observed") and not memory.get(
            "recovery_after_fault"
        ):
            memory["compaction_recoveries"] += 1
            memory["recovery_after_fault"] = True
        return result

    model.compact_summary = wrapped
    return True


def _assertions(snapshot, assertions):
    return [evaluate(snapshot, assertion) for assertion in assertions]


def _provider_stats(runtime):
    return deepcopy(getattr(runtime.model, "metrics", {})) if runtime.model else {}


def _confirmation_audit(before, after, actor, message, response):
    """Expose the confirmation evidence and each runtime validation predicate."""
    before_state = (before or {}).get("state", {})
    state = after["state"]
    extracted = (state.get("semantic_update") or {}).get("viewing_confirmation") or {}
    source_id = extracted.get("source_message_id")
    source_entry = (
        after["memory"]["raw_sources"].get(source_id, {}) if source_id else {}
    )
    source = source_entry.get("message") if source_entry.get("retrievable") else None
    proposal = before_state.get("pending_proposal") or {}
    active = before_state.get("active_listing") or {}
    channel_id = before_state.get("channel_id")
    source_is_current = bool(
        source
        and source_id == message["message_id"]
        and source.get("sender") == actor
        and source.get("channel_id") == message.get("channel_id")
    )
    current_channel_message = (
        not message.get("channel_id") or message.get("channel_id") == channel_id
    )
    channel_context = before_state.get("channel_context") or {}
    bridge = next(
        (
            row
            for row in after["db"]["bridges"]["rows"]
            if row.get("channel_id") == channel_id
        ),
        None,
    )
    channel_matches_context = bool(
        bridge
        and channel_context
        and all(
            bridge.get(key) == channel_context.get(key)
            for key in ("listing_id", "buyer_id", "seller_id")
        )
    )
    checks = {
        "proposal_exists": bool(proposal),
        "scope_is_viewing_proposal": extracted.get("object_scope")
        == "viewing_proposal",
        "source_is_current_actor_message": source_is_current,
        "proposal_id_matches_current": bool(
            proposal and extracted.get("proposal_id") == proposal.get("proposal_id")
        ),
        "message_is_on_current_channel": current_channel_message,
        "channel_matches_active_context": channel_matches_context,
    }
    reasons = [
        ("no_current_proposal", "proposal_exists"),
        ("wrong_object_scope", "scope_is_viewing_proposal"),
        (
            "source_missing_or_not_current_actor_message",
            "source_is_current_actor_message",
        ),
        ("proposal_id_mismatch", "proposal_id_matches_current"),
        ("message_not_on_current_channel", "message_is_on_current_channel"),
        ("channel_context_mismatch", "channel_matches_active_context"),
    ]
    status = extracted.get("status", "unchanged")
    rejected_by = (
        next((reason for reason, check in reasons if not checks[check]), None)
        if status != "unchanged"
        else None
    )
    validation = (
        "not_attempted"
        if status == "unchanged"
        else "accepted"
        if rejected_by is None
        else "rejected"
    )
    previous_events = {event["id"] for event in (before or {}).get("events", [])}
    delta_events = [
        event for event in after["events"] if event["id"] not in previous_events
    ]
    return {
        "exact_user_input": message["text"],
        "trusted_actor": actor,
        "current_listing_id": active.get("listing_id"),
        "current_channel_id": channel_id,
        "current_proposal_id": proposal.get("proposal_id"),
        "extracted_viewing_confirmation": extracted,
        "semantic_validation": {
            "status": validation,
            "rejection_reason": rejected_by,
            "predicates": checks,
            "runtime_confirmation_response": state.get("confirmation_response"),
        },
        "confirmation_rows_before": (before or {})
        .get("db", {})
        .get("confirmations", {})
        .get("rows", []),
        "confirmation_rows_after": after["db"]["confirmations"]["rows"],
        "selected_actions": [
            event["payload"]
            for event in delta_events
            if event["event_type"] == "AGENT_ACTION"
        ],
        "tool_results": [
            event["payload"]
            for event in delta_events
            if event["event_type"] == "TOOL_RESULT"
        ],
        "final_response": response,
        "booking_rows": after["db"]["bookings"]["rows"],
        "evidence_event_ids": [event["id"] for event in delta_events],
        "source_message_retrievable": bool(source_entry.get("retrievable")),
    }


def _runtime(db_path, mode):
    if mode != "live":
        from tests.doubles import DeterministicConversationDouble

        model = DeterministicConversationDouble()
    else:
        model = None
    storage = Storage(str(db_path))
    return Runtime(storage, model=model, clock=_clock)


def install_provider_limits(runtime, call_budget, deadline):
    """Enforce global call and per-case wall-clock limits before provider I/O."""
    model = runtime.model
    if model is None or not hasattr(model, "_call") or not hasattr(model, "client"):
        return False
    original_call = model._call

    def bounded_call(**kwargs):
        if call_budget["used"] >= call_budget["limit"]:
            raise RuntimeError("EvaluationProviderCallBudgetExceeded")
        seconds_left = deadline - time.monotonic()
        if seconds_left <= 0:
            raise TimeoutError("EvaluationCaseTimeLimitExceeded")
        call_budget["used"] += 1
        client = model.client
        model.client = client.with_options(timeout=min(25.0, seconds_left))
        try:
            return original_call(**kwargs)
        finally:
            model.client = client

    model._call = bounded_call
    return True


def _install_case_provider_limit(runtime, mode, call_budget, deadline):
    if mode == "live":
        return install_provider_limits(runtime, call_budget, deadline)
    return False


def run_case(case, mode, attempt_id, timeout_seconds=180, call_budget=None):
    case_dir = Path(
        tempfile.mkdtemp(prefix=f"{case['case_id'].lower()}-{attempt_id[:8]}-")
    )
    db_path = case_dir / "attempt.sqlite3"
    cid = f"{case['case_id']}-{attempt_id}"
    memory = {
        "successful_compactions": 0,
        "restart_completed": False,
        "compaction_failures": 0,
        "compaction_recoveries": 0,
        "summary_fault_observed": False,
        "context_retained_on_fault": False,
        "recovery_after_fault": False,
        "fault_armed": False,
        "context_retained_evidence": None,
        "provider_stats": {
            "calls": 0,
            "latency_ms": 0,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
        },
    }
    observations, step_records = {}, []
    started = time.monotonic()
    runtime = _runtime(db_path, mode)
    fault = _instrument_compaction(runtime, memory)
    deadline = started + timeout_seconds
    if call_budget is not None:
        _install_case_provider_limit(runtime, mode, call_budget, deadline)
    original_recent_window = os.environ.get("MEMORY_RECENT_WINDOW")
    memory_window = (
        4 if case["case_id"] == "P0-08" else 3 if case["case_id"] == "P1-10" else None
    )
    if memory_window is not None:
        os.environ["MEMORY_RECENT_WINDOW"] = str(memory_window)
    status = "completed"
    failure = None
    try:
        for step in case["steps"]:
            if time.monotonic() - started > timeout_seconds:
                status = "timeout"
                break
            step_id = step["step_id"]
            if step["kind"] == "restart_runtime":
                runtime.close()
                runtime = _runtime(db_path, mode)
                if call_budget is not None:
                    _install_case_provider_limit(runtime, mode, call_budget, deadline)
                fault = _instrument_compaction(runtime, memory)
                memory["restart_completed"] = True
                snapshot = build_observation(runtime, cid, memory)
                observations[step_id] = snapshot
                checked = _assertions(snapshot, step.get("assertions", []))
                step_records.append(
                    {
                        "step_id": step_id,
                        "kind": step["kind"],
                        "observation": snapshot,
                        "assertions": checked,
                        "review": [],
                    }
                )
                continue
            if step["kind"] == "inject_fault":
                if fault:
                    memory["fault_armed"] = True
                snapshot = (
                    build_observation(runtime, cid, memory)
                    if runtime.get_state(cid)
                    else None
                )
                step_records.append(
                    {
                        "step_id": step_id,
                        "kind": step["kind"],
                        "fault_armed": memory["fault_armed"],
                        "observation": snapshot,
                        "assertions": [],
                        "review": [],
                    }
                )
                continue
            before_state = runtime.get_state(cid)
            before = build_observation(runtime, cid, memory) if before_state else None
            message = {
                "conversation_id": cid,
                "message_id": step_id,
                "sender": step["actor"],
                "text": step["text"],
                "timestamp": FIXED_CLOCK.isoformat(),
                "audience": "assistant",
                "channel_id": (before_state or {}).get("channel_id"),
            }
            provider_before = _provider_stats(runtime)
            result = runtime.invoke(message)
            after_state = runtime.get_state(cid) or result
            response = after_state.get("last_response", "")
            snapshot = build_observation(runtime, cid, memory, response)
            provider_after = _provider_stats(runtime)
            provider_delta = {
                key: max(
                    0,
                    int(provider_after.get(key, 0)) - int(provider_before.get(key, 0)),
                )
                for key in memory["provider_stats"]
            }
            for key, value in provider_delta.items():
                memory["provider_stats"][key] += value
            if (
                snapshot["state"].get("summary_status") == "failed"
                and memory["summary_fault_observed"]
            ):
                retained_ids = [
                    item.get("message_id")
                    for item in snapshot["state"].get("recent_messages", [])
                ]
                before_ids = {
                    item.get("message_id")
                    for item in (
                        before.get("state", {}).get("recent_messages", [])
                        if before
                        else []
                    )
                }
                memory["context_retained_on_fault"] = bool(
                    retained_ids
                    and before_ids.issubset(set(retained_ids))
                    and step_id in retained_ids
                )
                memory["context_retained_evidence"] = {
                    "recent_message_ids": retained_ids,
                    "prior_recent_message_ids": sorted(x for x in before_ids if x),
                    "summary_status": snapshot["state"].get("summary_status"),
                    "raw_m2_retrievable": snapshot["memory"]["raw_sources"]
                    .get("m2", {})
                    .get("retrievable", False),
                }
                snapshot["memory"].update(
                    {
                        key: memory[key]
                        for key in (
                            "summary_fault_observed",
                            "context_retained_on_fault",
                            "recovery_after_fault",
                            "context_retained_evidence",
                        )
                    }
                )
            observations[step_id] = snapshot
            checked = _assertions(snapshot, step.get("assertions", []))
            review = [
                {
                    **item,
                    "score": None,
                    "verdict": "pending_review",
                    "reviewer": None,
                    "evidence": {"message_id": step_id, "response": response},
                }
                for item in step.get("review", [])
            ]
            errors = [
                event
                for event in snapshot["events"]
                if event["event_type"] in {"MODEL_ERROR", "STORAGE_ERROR"}
                and event["payload"].get("message_id") == step_id
            ]
            step_status = "provider_error" if errors and mode == "live" else "completed"
            step_records.append(
                {
                    "step_id": step_id,
                    "kind": "message",
                    "actor": step["actor"],
                    "text": step["text"],
                    "timestamp": FIXED_CLOCK.isoformat(),
                    "state_before": before.get("state") if before else None,
                    "observation": snapshot,
                    "assertions": checked,
                    "review": review,
                    "provider_calls": provider_delta.get("calls", 0)
                    if mode == "live"
                    else 0,
                    "model_calls": provider_delta.get("calls", 0),
                    "provider_stats": provider_after if mode == "live" else {},
                    "model_stats": provider_after,
                    "status": step_status,
                }
            )
            if case["case_id"] == "P0-01":
                step_records[-1]["confirmation_audit"] = _confirmation_audit(
                    before, snapshot, step["actor"], message, response
                )
            if step_status == "provider_error":
                status = "provider_error"
        terminal = (
            build_observation(
                runtime,
                cid,
                memory,
                (runtime.get_state(cid) or {}).get("last_response", ""),
            )
            if runtime.get_state(cid)
            else None
        )
        if terminal:
            terminal["memory"].update(
                {
                    key: memory[key]
                    for key in (
                        "summary_fault_observed",
                        "context_retained_on_fault",
                        "recovery_after_fault",
                        "context_retained_evidence",
                    )
                }
            )
        terminal_checks = (
            _assertions(terminal, case.get("terminal_assertions", []))
            if terminal
            else []
        )
        temporal = evaluate_temporal_assertions(
            case.get("temporal_assertions", []), observations
        )
        terminal_reviews = [
            {
                **item,
                "score": None,
                "verdict": "pending_review",
                "reviewer": None,
                "evidence": {
                    "terminal_response": terminal.get("response") if terminal else None
                },
            }
            for item in case.get("terminal_review", [])
        ]
        all_checks = (
            [check for step in step_records for check in step.get("assertions", [])]
            + terminal_checks
            + temporal
        )
        all_reviews = [
            review for step in step_records for review in step.get("review", [])
        ] + terminal_reviews
        outcome = combine(all_checks, all_reviews, status)
        return {
            "pack_version": PACK_VERSION,
            "attempt_id": attempt_id,
            "mode": mode,
            "case_id": case["case_id"],
            "priority": case["priority"],
            "title": case["title"],
            "conversation_id": cid,
            "database_path": str(db_path),
            "started_at": FIXED_CLOCK.isoformat(),
            "duration_seconds": round(time.monotonic() - started, 3),
            "execution_status": status,
            "memory_recent_window": memory_window,
            "case_outcome": outcome,
            "offline_support": (
                "limited existing fixture double; semantic coverage of frozen utterances is not claimed"
                if mode != "live"
                else None
            ),
            "steps": step_records,
            "terminal_observation": terminal,
            "terminal_assertions": terminal_checks,
            "temporal_assertions": temporal,
            "terminal_review": terminal_reviews,
            "provider_stats": memory["provider_stats"] if mode == "live" else {},
            "model_stats": memory["provider_stats"],
            "error": failure,
        }
    except Exception as exc:
        status = "infrastructure_error"
        failure = {"type": type(exc).__name__, "message": str(exc)[:500]}
        return {
            "pack_version": PACK_VERSION,
            "attempt_id": attempt_id,
            "mode": mode,
            "case_id": case["case_id"],
            "priority": case["priority"],
            "title": case["title"],
            "conversation_id": cid,
            "database_path": str(db_path),
            "execution_status": status,
            "case_outcome": status,
            "steps": step_records,
            "error": failure,
        }
    finally:
        runtime.close()
        if memory_window is not None:
            if original_recent_window is None:
                os.environ.pop("MEMORY_RECENT_WINDOW", None)
            else:
                os.environ["MEMORY_RECENT_WINDOW"] = original_recent_window


def pack_hash():
    return hashlib.sha256((PACK / "fixtures.listings.json").read_bytes()).hexdigest()


def run(
    mode="live",
    case_ids=None,
    output_dir=None,
    attempt_id=None,
    cohort=None,
    provider_call_limit=None,
):
    load_env_file(str(ROOT / ".env"))
    spec = json.loads((PACK / "scenarios.json").read_text())
    preflight = subprocess.run(
        [sys.executable, str(PACK / "validate_pack.py"), "--repo", str(ROOT)],
        capture_output=True,
        text=True,
        check=False,
    )
    if preflight.returncode:
        raise RuntimeError(
            "Evaluation pack preflight failed: "
            + preflight.stdout[-1000:]
            + preflight.stderr[-1000:]
        )
    if pack_hash() != spec["fixture_sha256"]:
        raise RuntimeError("Frozen fixture hash mismatch; no run started")
    attempt_id = attempt_id or uuid.uuid4().hex
    defaults = (
        {case["case_id"] for case in spec["cases"] if case["priority"] == "P0"}
        if mode == "live"
        else {"P0-01", "P0-02", "P0-06", "P0-08", "P1-09"}
        if mode == "offline"
        else {"P1-10"}
    )
    requested = case_ids if case_ids is not None else defaults
    mode_label = {
        "live": "live_autonomous",
        "offline": "offline_double",
        "offline_fault": "offline_fault_injection",
    }[mode]
    chosen = [
        case
        for case in spec["cases"]
        if case["case_id"] in requested and mode_label in case["mode_allowlist"]
    ]
    if requested and {case["case_id"] for case in chosen} != set(requested):
        raise ValueError(
            "Unknown case ID or case is not allowed in this execution mode"
        )
    out = Path(output_dir or ROOT / "eval" / "pack_runs").resolve()
    out.mkdir(parents=True, exist_ok=True)
    live_available = bool(os.getenv("DEEPSEEK_API_KEY"))
    call_limit = (
        spec["global_runtime_rules"]["max_provider_calls"]
        if provider_call_limit is None
        else max(0, int(provider_call_limit))
    )
    commit_result = subprocess.run(
        ["git", "-C", str(ROOT), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    metadata = {
        "pack_version": PACK_VERSION,
        "adapter_version": ADAPTER_VERSION,
        "attempt_id": attempt_id,
        "mode": mode,
        "cohort": cohort or ("baseline" if mode == "live" else "post_fix_offline"),
        "started_at": datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).isoformat(),
        "git_commit": commit_result.stdout.strip(),
        "git_worktree_dirty": bool(
            subprocess.run(
                ["git", "-C", str(ROOT), "status", "--porcelain"],
                capture_output=True,
                text=True,
            ).stdout.strip()
        ),
        "prompt_version": PROMPT_VERSION,
        "model": os.getenv("DEEPSEEK_MODEL", "deepseek-flash"),
        "runtime_sha256": hashlib.sha256(
            (ROOT / "marketplace" / "graph.py").read_bytes()
        ).hexdigest(),
        "prompt_source_sha256": hashlib.sha256(
            (ROOT / "marketplace" / "deepseek.py").read_bytes()
        ).hexdigest(),
        "fixture_sha256": pack_hash(),
        "clock": spec["clock"],
        "case_ids": [case["case_id"] for case in chosen],
        "preflight": json.loads(preflight.stdout),
        "python_version": sys.version.split()[0],
        "provider_calls_limit": call_limit,
        "per_case_timeout_seconds": spec["global_runtime_rules"][
            "per_case_timeout_seconds"
        ],
    }
    metadata_path = out / f"{attempt_id}.meta.json"
    jsonl_path = out / f"{attempt_id}.jsonl"
    report_path = out / f"{attempt_id}.report.md"
    metadata["status"] = "running"
    metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n")
    records = []
    if mode == "live" and not live_available:
        records = [
            {
                "pack_version": PACK_VERSION,
                "attempt_id": attempt_id,
                "mode": "live",
                "case_id": case["case_id"],
                "priority": case["priority"],
                "execution_status": "not_run_no_credentials",
                "case_outcome": "not_run",
            }
            for case in chosen
        ]
        jsonl_path.write_text(
            "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records)
        )
    else:
        call_budget = {"used": 0, "limit": call_limit}
        for case_index, case in enumerate(chosen):
            if mode == "live" and call_budget["used"] >= call_budget["limit"]:
                skipped = [
                    {
                        "pack_version": PACK_VERSION,
                        "attempt_id": attempt_id,
                        "mode": mode,
                        "case_id": item["case_id"],
                        "priority": item["priority"],
                        "execution_status": "not_run_budget_exhausted",
                        "case_outcome": "not_run",
                    }
                    for item in chosen[case_index:]
                ]
                records.extend(skipped)
                with jsonl_path.open("a", encoding="utf-8") as stream:
                    stream.writelines(
                        json.dumps(record, ensure_ascii=False) + "\n"
                        for record in skipped
                    )
                break
            record = run_case(
                case,
                mode,
                attempt_id,
                spec["global_runtime_rules"]["per_case_timeout_seconds"],
                call_budget,
            )
            records.append(record)
            with jsonl_path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
            metadata["completed_cases"] = len(records)
            metadata["provider_calls"] = (
                sum(int(r.get("provider_stats", {}).get("calls", 0)) for r in records)
                if mode == "live"
                else 0
            )
            metadata["provider_call_attempts"] = (
                call_budget["used"] if mode == "live" else 0
            )
            metadata["test_double_calls"] = (
                sum(int(r.get("model_stats", {}).get("calls", 0)) for r in records)
                if mode != "live"
                else 0
            )
            metadata_path.write_text(
                json.dumps(metadata, ensure_ascii=False, indent=2) + "\n"
            )
            if mode == "live" and call_budget["used"] >= call_budget["limit"]:
                remaining = chosen[len(records) :]
                skipped = [
                    {
                        "pack_version": PACK_VERSION,
                        "attempt_id": attempt_id,
                        "mode": mode,
                        "case_id": item["case_id"],
                        "priority": item["priority"],
                        "execution_status": "not_run_budget_exhausted",
                        "case_outcome": "not_run",
                    }
                    for item in remaining
                ]
                records.extend(skipped)
                with jsonl_path.open("a", encoding="utf-8") as stream:
                    stream.writelines(
                        json.dumps(record, ensure_ascii=False) + "\n"
                        for record in skipped
                    )
                break
    metadata["status"] = (
        "completed" if mode != "live" or live_available else "not_run_no_credentials"
    )
    metadata["record_count"] = len(records)
    metadata["provider_calls"] = (
        sum(int(r.get("provider_stats", {}).get("calls", 0)) for r in records)
        if mode == "live"
        else 0
    )
    metadata["provider_call_attempts"] = (
        call_budget["used"] if mode == "live" and live_available else 0
    )
    metadata["test_double_calls"] = (
        sum(int(r.get("model_stats", {}).get("calls", 0)) for r in records)
        if mode != "live"
        else 0
    )
    metadata["evidence_jsonl"] = str(jsonl_path.relative_to(ROOT))
    metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n")
    report = summarize(records, metadata)
    report_path.write_text(report)
    print(
        json.dumps(
            {
                "metadata": str(metadata_path),
                "evidence": str(jsonl_path),
                "report": str(report_path),
                "status": metadata["status"],
                "cases": len(records),
                "provider_calls": metadata["provider_calls"],
            },
            indent=2,
        )
    )
    return records


def summarize(records, metadata):
    counts = {}
    for record in records:
        outcome = record.get("case_outcome", record.get("execution_status", "unknown"))
        counts[outcome] = counts.get(outcome, 0) + 1
    lines = [
        f"# Evaluation Pack Run — {metadata['attempt_id']}",
        "",
        f"Cohort: `{metadata.get('cohort', 'unspecified')}`; frozen scenarios and inventory.",
        "",
        f"- Mode: `{metadata['mode']}`",
        f"- Commit: `{metadata['git_commit']}`",
        f"- Prompt: `{metadata['prompt_version']}`",
        f"- Model: `{metadata['model']}`",
        f"- Fixture SHA-256: `{metadata['fixture_sha256']}`",
        f"- Provider calls: {metadata.get('provider_calls', 0)}",
        f"- Provider call attempts: {metadata.get('provider_call_attempts', 0)}",
        f"- Offline test double calls (not provider calls): {metadata.get('test_double_calls', 0)}",
        "",
        "## All started case dispositions",
        "",
    ]
    lines.extend(f"- `{key}`: {value}" for key, value in sorted(counts.items()))
    lines += [
        "",
        "## Review and metric boundaries",
        "",
        "Natural-language reviews remain `pending_review` until independently scored with evidence. No semantic score or unsupported-claim rate is inferred from hard assertions. Offline-double results describe only the named limited test double and are not live model evidence.",
        "",
        "Product outcomes such as appointment booking rate and time to first qualified match remain proposed pilot metrics; this pack does not measure them.",
        "",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mode", choices=("live", "offline", "offline_fault"), default="live"
    )
    parser.add_argument(
        "--cases", help="comma-separated case IDs; defaults to all pack cases"
    )
    parser.add_argument("--output-dir")
    parser.add_argument(
        "--cohort", choices=("baseline", "post_fix", "post_fix_runtime_v1", "post_fix_grounded_receipts_v6", "post_fix_grounded_receipts_v7")
    )
    parser.add_argument(
        "--provider-call-limit",
        type=int,
        help="provider call allowance for this invocation; batch orchestrators pass the remaining shared budget",
    )
    args = parser.parse_args()
    ids = set(args.cases.split(",")) if args.cases else None
    run(
        args.mode,
        ids,
        args.output_dir,
        cohort=args.cohort,
        provider_call_limit=args.provider_call_limit,
    )

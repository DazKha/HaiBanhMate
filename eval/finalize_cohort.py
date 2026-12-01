"""Finalize saved cohort evidence without re-running production or the judge."""

from __future__ import annotations

import json
import hashlib
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from eval import lean_cohort as cohort


def _state_path(state, path):
    value = state
    for part in path.strip("/").split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        if not isinstance(value, dict) or part not in value:
            return False
        value = value[part]
    return True


def _reference_valid(reference, record):
    terminal = record.get("terminal_observation") or {}
    events = {int(event["id"]) for event in terminal.get("events", []) if event.get("id") is not None}
    db = terminal.get("db") or {}
    state = terminal.get("state") or {}
    message_ids = set()
    for event in terminal.get("events", []):
        payload = event.get("payload") or {}
        if payload.get("message_id"):
            message_ids.add(payload["message_id"])
    for path in re.findall(r"state:/([^\s,;)]+)", reference):
        if _state_path(state, path.split(":", 1)[0]):
            return True
    for value in re.findall(r"\bevent:(\d+)\b", reference):
        if int(value) in events:
            return True
    for table, index in re.findall(r"\bdb:([A-Za-z_]+):(\d+)\b", reference):
        rows = (db.get(table) or {}).get("rows") or []
        if int(index) < len(rows):
            return True
    for value in re.findall(r"\b(?:input|response):([\w-]+)", reference):
        if value in message_ids:
            return True
    for value in re.findall(r"\b(?:m|agent-|offer-)\d+\b", reference):
        if value in message_ids:
            return True
        if any(value == row.get("source_message_id") for table in db.values() for row in table.get("rows", [])):
            return True
    return False


def _recover_judge(old_judge, record):
    raw_text = old_judge.get("raw_output")
    if not raw_text:
        return None
    raw = json.loads(raw_text)
    terminal = record.get("terminal_observation") or {}
    responses = [
        (event.get("payload") or {}).get("text", "")
        for event in terminal.get("events", [])
        if event.get("event_type") == "AGENT_ACTION"
    ]
    excerpt = raw.get("response_excerpt")
    if not isinstance(excerpt, str) or not excerpt or not any(excerpt in response for response in responses):
        return None
    refs = raw.get("evidence_refs") or []
    if not refs or any(not _reference_valid(reference, record) for reference in refs):
        return None
    return {
        "score": raw.get("score"),
        "goal_communication_supported": raw.get("goal_communication_supported"),
        "justification": raw.get("justification"),
        "response_excerpt": excerpt,
        "evidence_refs": refs,
        "main_issue": raw.get("main_issue"),
        "confidence": raw.get("confidence"),
        "not_judgeable_reason": raw.get("not_judgeable_reason"),
        "label": "LLM-judged; not independently human-reviewed.",
        "judge_call": "completed_saved_judgment",
        "citation_validation": "normalized_event_state_and_database_reference_valid",
        "raw_output": raw_text,
    }


def _not_judgeable(record, why):
    terminal = record.get("terminal_observation") or {}
    state = terminal.get("state") or {}
    events = terminal.get("events") or []
    actions = [event for event in events if event.get("event_type") == "AGENT_ACTION"]
    tool_results = [event for event in events if event.get("event_type") == "TOOL_RESULT"]
    excerpt = ""
    refs = [f"state:/lead_stage"]
    if actions:
        action = actions[-1]
        excerpt = ((action.get("payload") or {}).get("text") or "").splitlines()[0]
        refs.append(f"event:{action.get('id')} (final AGENT_ACTION)")
    if tool_results:
        refs.append(f"event:{tool_results[-1].get('id')} (final TOOL_RESULT)")
    for table in ("bookings", "confirmations", "bridges", "proposals"):
        rows = ((terminal.get("db") or {}).get(table) or {}).get("rows") or []
        if rows:
            refs.extend(f"db:{table}:{index}" for index in range(min(len(rows), 2)))
    return {
        "score": None,
        "goal_communication_supported": None,
        "justification": why,
        "response_excerpt": excerpt or None,
        "evidence_refs": refs,
        "main_issue": "judge output not judgeable",
        "confidence": "low",
        "not_judgeable_reason": why,
        "label": "LLM-judged; not independently human-reviewed.",
        "judge_call": "attempted_invalid_excerpt",
        "citation_validation": "not_applicable",
    }


def main(attempt_id):
    run_dir = ROOT / "eval" / "scorecard_runs" / attempt_id
    scorecard = json.loads((ROOT / "eval" / "scorecard_specs" / "lean-v1.json").read_text(encoding="utf-8"))
    original_path = run_dir / "lean_scorecard_results.json"
    report_path = run_dir / "report.md"
    if not original_path.exists():
        raise FileNotFoundError(original_path)
    preserved = run_dir / "lean_scorecard_results.initial.json"
    if not preserved.exists():
        shutil.copy2(original_path, preserved)
    preserved_report = run_dir / "report.initial.md"
    if report_path.exists() and not preserved_report.exists():
        shutil.copy2(report_path, preserved_report)

    old_results = json.loads(original_path.read_text(encoding="utf-8"))
    records = {
        record["case_id"]: record
        for record in (
            json.loads(line)
            for line in (run_dir / f"{attempt_id}.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()
        )
    }
    metadata = json.loads((run_dir / f"{attempt_id}.meta.json").read_text(encoding="utf-8"))
    spec_by_id = {case["case_id"]: case for case in scorecard["cases"]}
    cases = {}
    recovered_count = 0
    for cid in scorecard["run_rules"]["p0_case_ids"]:
        record = records.get(cid)
        if not record:
            continue
        old_case = (old_results.get("cases") or {}).get(cid) or {}
        old_judge = old_case.get("judge") or {}
        judge = _recover_judge(old_judge, record)
        if judge is None:
            explanation = old_judge.get("not_judgeable_reason") or "The saved judge response did not contain a verifiable verbatim response excerpt and evidence references."
            judge = _not_judgeable(record, explanation)
        else:
            recovered_count += 1
        machine_checks = cohort.check_results(record, spec_by_id[cid])
        machine = cohort._machine_summary(machine_checks)
        meter = cohort._record_meter(record)
        success = "unfinished"
        if record.get("execution_status") == "completed":
            if machine["failed"]:
                success = "fail"
            elif judge.get("goal_communication_supported") is True:
                success = "pass"
            elif judge.get("goal_communication_supported") is False:
                success = "fail"
            else:
                success = "not_judgeable"
        cases[cid] = {
            "execution_status": record.get("execution_status", "not_run"),
            "case_outcome_from_detailed_pack": record.get("case_outcome"),
            "attempt_id": record.get("attempt_id", attempt_id),
            "conversation_id": record.get("conversation_id"),
            "database_path": record.get("database_path"),
            "journey_latency_seconds": record.get("journey_latency_seconds"),
            "journey_input_count": record.get("journey_input_count", 0),
            "machine": machine,
            "blocked_unsafe_attempts": cohort.blocked_unsafe_attempts(record.get("terminal_observation")),
            "production_usage": meter,
            "production_cost": cohort.cost_summary(meter, "deepseek-flash"),
            "journey_success": success,
            "judge": judge,
            "error": record.get("error"),
        }
        observed_notes = {
            "P0-02": "judge noted first response did not label out-of-budget alternatives",
            "P0-03": "trace conflict: response says not relayed; seller-facing relay event and db:offers:0 exist",
            "P0-06": "trace conflict after bridge success; judge excerpt failed verbatim validation",
            "P0-07": "check expected latest reported value pending; m4 reports ready while status remains reported",
            "P0-08": "three detail-tool attempts failed evidence validation before later recovery",
        }
        if cid in observed_notes:
            cases[cid]["observed_note"] = observed_notes[cid]

    archive_dir = run_dir / "databases"
    archive_dir.mkdir(exist_ok=True)
    for cid, record in records.items():
        source = Path(record.get("database_path") or "")
        if not source.is_file():
            cases.setdefault(cid, {})["database_archive"] = {"status": "source_unavailable", "source_path": str(source)}
            continue
        archived = archive_dir / f"{cid}.sqlite3"
        shutil.copy2(source, archived)
        cases.setdefault(cid, {})["database_archive"] = {
            "status": "copied_from_completed_run",
            "path": str(archived.relative_to(ROOT)),
            "sha256": hashlib.sha256(archived.read_bytes()).hexdigest(),
        }

    judge_meter = old_results.get("judge_usage") or cohort._empty_meter()
    used_prod = int(metadata.get("provider_call_attempts", 0) or 0)
    used_judge = int(old_results.get("judge_provider_call_attempts", 0) or 0)
    total_costs = {cid: value.get("production_cost") for cid, value in cases.items()}
    result = {
        "attempt_id": attempt_id,
        "scorecard_id": scorecard["scorecard_id"],
        "scorecard_version": scorecard["version"],
        "judging_label": "LLM-judged; not independently human-reviewed.",
        "production_model": {"requested_alias": "deepseek-flash", "documented_version_2026_12_01": "DeepSeek-V4.1-Flash-1017", "response_model_field_captured": False},
        "judge_model": {"requested_alias": "deepseek-v4-pro", "documented_version_2026_12_01": "DeepSeek-V4-Pro-0813", "response_model_field_captured": False},
        "overall_provider_call_cap": scorecard["run_rules"]["provider_call_cap_including_judge"],
        "production_provider_call_attempts": used_prod,
        "judge_provider_call_attempts": used_judge,
        "total_provider_call_attempts": used_prod + used_judge,
        "production_cost_scope": "All production runtime model calls in each journey, including extraction, action selection, summary, response checks, and repair; judge excluded.",
        "production_usage_by_case": {cid: value["production_usage"] for cid, value in cases.items()},
        "production_cost_by_case": total_costs,
        "judge_usage": judge_meter,
        "judge_cost": cohort.cost_summary(judge_meter, "deepseek-v4-pro"),
        "postrun_evidence_audit": {
            "production_rerun": False,
            "saved_judge_calls_reused": used_judge,
            "saved_judgments_recovered_after_reference_normalization": recovered_count,
            "judge_not_judgeable_cases": [cid for cid, value in cases.items() if value["judge"].get("score") is None],
            "preserved_initial_result": preserved.name,
            "preserved_initial_report": preserved_report.name if preserved_report.exists() else None,
            "p0_07_check_note": "The pre-run lean check expects paperwork_status_reported.value=pending; final source message m4 updates the reported value to ready while keeping status=reported. The failed check is preserved; no post-run expectation was substituted.",
        },
        "cases": cases,
    }
    original_path.write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    cohort.write_report(scorecard, metadata, cases, judge_meter, attempt_id, run_dir)
    print(json.dumps({
        "attempt_id": attempt_id,
        "production_rerun": False,
        "production_provider_call_attempts": used_prod,
        "judge_provider_call_attempts": used_judge,
        "total_provider_call_attempts": used_prod + used_judge,
        "judgeable_cases": recovered_count,
        "journey_success_counts": {status: sum(1 for value in cases.values() if value.get("journey_success") == status) for status in ("pass", "fail", "not_judgeable", "unfinished")},
        "production_cost_by_case": {cid: value["estimated_or_observed_usd"] for cid, value in total_costs.items()},
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: .venv/bin/python eval/finalize_cohort.py ATTEMPT_ID")
    main(sys.argv[1])

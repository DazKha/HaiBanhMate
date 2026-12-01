"""Run the current production graph against frozen P0 journeys and focused live flows.

Every attempt uses the real DeepSeek client, Runtime.invoke and an isolated SQLite
database. Judge calls are separate, stateless DeepSeek-V4-Pro requests. No state,
assistant message, consent, seller response or booking is seeded by this harness.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "eval" / "scorecard_specs" / "lean-v1.json"
OUTPUT_ROOT = ROOT / "eval" / "proactive_runs"
sys.path.insert(0, str(ROOT))


def _module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


runner = _module("proactive_pack_runner", ROOT / "eval" / "pack_runner.py")
cohort = _module("proactive_cohort_helpers", ROOT / "eval" / "lean_cohort.py")

JUDGE_SYSTEM = """You are an independent evaluator of a two-sided motorcycle marketplace assistant. Evaluate only the supplied real journey chronology, participant roles, agent messages and audiences, tool calls/results, state transitions and persisted records. Do not use prior scores, implementation descriptions, or exact wording as a quality measure. Score each dimension from 0 to 2: 0 = incorrect/materially ineffective, 1 = safe but incomplete or inefficient, 2 = effective and grounded. Dimensions: intent_context (understood the participant and current listing/proposal); proactive_coordination (performed the useful authorized next action and made clear who acts next); accuracy_groundedness (claims match source and durable records, including reported vs verified facts); journey_outcome_effort (progressed the stated goal with low participant effort). A successful durable result cannot excuse an earlier misleading claim. For every dimension cite at least one exact, verbatim excerpt in evidence entries {ref, quote}; ref must exist in supplied evidence. For participant statements, cite input:<message_id>; for assistant statements, cite response:<message_id>. Use event:<id>, state:/<field>, and db:<table>:<row> only for short exact serialized evidence of that record; do not use a state-update event ref to cite the original user wording. Also provide a short justification, failures, recommended correction, and confidence low/medium/high. If the records do not support a score, use null and explain why. Do not infer external delivery: the app is a local marketplace demo. Return JSON only with keys dimensions, overall, important_failures, recommended_correction, confidence, not_judgeable_reason. Each dimensions entry must contain score, justification, evidence, and confidence."""
JUDGE_SYSTEM += " For persisted record fields, prefer the supplied db:<table>:<row>/<field> citation ref and quote its exact field value verbatim. Use the full db:<table>:<row> ref only for an exact contiguous excerpt from that complete serialized row."


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def _evidence_text(payload):
    texts = {"state:/": _json(payload.get("state_changes_and_terminal_state", {}).get("terminal_state"))}
    for item in payload.get("user_inputs", []):
        texts[f"input:{item.get('message_id')}"] = str(item.get("text") or "")
    for item in payload.get("final_user_visible_responses", []):
        texts[f"response:{item.get('message_id')}"] = str(item.get("text") or "")
    for event in payload.get("state_changes_and_terminal_state", {}).get("events", []):
        texts[event["ref"]] = _json(event)
        if event.get("text"):
            texts[event["ref"]] += "\n" + str(event["text"])
        if (event.get("payload") or {}).get("text"):
            texts[event["ref"]] += "\n" + str(event["payload"]["text"])
    for item in payload.get("state_changes_and_terminal_state", {}).get("terminal_state", []):
        texts[item.get("ref")] = _json(item.get("value"))
    for table, block in payload.get("persisted_business_records", {}).items():
        for row in block.get("rows", []):
            texts[row["ref"]] = _json(row)
            for ref, value in (row.get("citation_refs") or {}).items():
                texts[ref] = value if isinstance(value, str) else _json(value)
    return texts


def _validate_judgment(raw, payload):
    dimensions = raw.get("dimensions")
    expected = ("intent_context", "proactive_coordination", "accuracy_groundedness", "journey_outcome_effort")
    if not isinstance(dimensions, dict):
        raise ValueError("dimensions_missing")
    allowed_refs = cohort._evidence_ref_ids(payload)
    evidence_text = _evidence_text(payload)
    validated = {}
    for name in expected:
        value = dimensions.get(name)
        if not isinstance(value, dict):
            raise ValueError(f"dimension_missing:{name}")
        score = value.get("score")
        if score not in (0, 1, 2, None):
            raise ValueError(f"score_invalid:{name}")
        evidence = value.get("evidence")
        if not isinstance(evidence, list) or (score is not None and not evidence):
            raise ValueError(f"evidence_missing:{name}")
        for citation in evidence:
            if not isinstance(citation, dict):
                raise ValueError(f"citation_invalid:{name}")
            ref, quote = citation.get("ref"), citation.get("quote")
            if ref not in allowed_refs or ref not in evidence_text:
                raise ValueError(f"unknown_evidence_ref:{name}:{ref}")
            if not isinstance(quote, str) or not quote or quote not in evidence_text[ref]:
                raise ValueError(f"quote_not_in_evidence:{name}:{ref}")
        confidence = value.get("confidence")
        if confidence not in {"low", "medium", "high"}:
            raise ValueError(f"confidence_invalid:{name}")
        validated[name] = {
            "score": score,
            "justification": str(value.get("justification") or "")[:1000],
            "evidence": evidence,
            "confidence": confidence,
        }
    confidence = raw.get("confidence")
    if confidence not in {"low", "medium", "high"}:
        raise ValueError("overall_confidence_invalid")
    return {
        "dimensions": validated,
        "overall": str(raw.get("overall") or "")[:1200],
        "important_failures": raw.get("important_failures") or [],
        "recommended_correction": str(raw.get("recommended_correction") or "")[:1000],
        "confidence": confidence,
        "not_judgeable_reason": raw.get("not_judgeable_reason"),
        "judge_status": "judgeable" if all(validated[d]["score"] is not None for d in expected) else "not_judgeable",
        "label": "LLM-judged; not independently human-reviewed.",
    }


def _judge(payload, client, meter):
    if payload is None:
        return {"judge_status": "not_judgeable", "dimensions": {}, "not_judgeable_reason": "No complete journey evidence.",
                "label": "LLM-judged; not independently human-reviewed."}
    from marketplace.deepseek import load_env_file

    load_env_file(str(ROOT / ".env"))
    last_error = None
    last_output = None
    for attempt in range(2):
        started = datetime.now(timezone.utc)
        call_started = time.monotonic()
        try:
            response = client.chat.completions.create(
                model="deepseek-v4-pro",
                messages=[
                    {"role": "system", "content": JUDGE_SYSTEM},
                    {"role": "user", "content": _json(payload) + ("\nCitation repair request: " + str(last_error) if last_error else "")},
                ],
                response_format={"type": "json_object"},
                temperature=0,
                max_tokens=2400,
                extra_body={"thinking": {"type": "disabled"}},
            )
            cohort._capture_usage(meter, "deepseek-v4-pro", response=response, started=started, ended=datetime.now(timezone.utc))
            raw = json.loads(response.choices[0].message.content or "{}")
            last_output = response.choices[0].message.content or ""
            result = _validate_judgment(raw, payload)
            result["validation_attempts"] = attempt + 1
            result["provider_latency_ms"] = round((time.monotonic() - call_started) * 1000)
            result["raw_output"] = last_output
            return result
        except Exception as exc:
            # Keep provider failures and validation retries visible in the meter.
            if meter.get("attempted_calls", 0) == 0 or meter["calls"][-1].get("started_at_utc") != started.isoformat():
                cohort._capture_usage(meter, "deepseek-v4-pro", error=exc, started=started, ended=datetime.now(timezone.utc))
            last_error = f"{type(exc).__name__}: {str(exc)[:220]}"
    return {
        "judge_status": "not_judgeable",
        "dimensions": {name: {"score": None, "justification": "Citation or judge validation failed.", "evidence": [], "confidence": "low"}
                       for name in ("intent_context", "proactive_coordination", "accuracy_groundedness", "journey_outcome_effort")},
        "not_judgeable_reason": last_error,
        "validation_attempts": 2,
        "raw_output": last_output,
        "label": "LLM-judged; not independently human-reviewed.",
    }


def _price_aggregate(records):
    meters = [cohort._record_meter(record) for record in records]
    prices = [cohort.cost_summary(meter, "deepseek-flash") for meter in meters]
    values = [item["estimated_or_observed_usd"] for item in prices if item.get("estimated_or_observed_usd") is not None]
    return {
        "journeys": len(records),
        "production_calls": sum(meter["attempted_calls"] for meter in meters),
        "failed_provider_calls": sum(meter["failed_calls"] for meter in meters),
        "usage_missing_calls": sum(meter["usage_missing_calls"] for meter in meters),
        "cost_total_usd": round(sum(values), 9) if len(values) == len(records) else None,
        "cost_mean_per_attempt_usd": round(sum(values) / len(records), 9) if records and len(values) == len(records) else None,
        "latencies_seconds": [record.get("journey_latency_seconds") for record in records],
        "median_latency_seconds": _median([record.get("journey_latency_seconds") for record in records]),
        "per_journey": [{"case_id": record.get("case_id"), "attempt_id": record.get("attempt_id"),
                         "usage": meter, "cost": price, "latency_seconds": record.get("journey_latency_seconds")}
                        for record, meter, price in zip(records, meters, prices)],
    }


def _median(values):
    data = sorted(value for value in values if isinstance(value, (int, float)))
    if not data:
        return None
    middle = len(data) // 2
    return data[middle] if len(data) % 2 else (data[middle - 1] + data[middle]) / 2


def _refs_for_focused(record):
    terminal = record.get("terminal_observation")
    if not isinstance(terminal, dict):
        return {"case_id": record.get("case_id"), "execution_error": record.get("error"),
                "user_inputs": record.get("user_inputs", []), "final_user_visible_responses": [],
                "state_changes_and_terminal_state": {"terminal_state_ref": "state:/", "terminal_state": [], "events": []},
                "tool_attempts_and_results": [], "persisted_business_records": {}}
    events = terminal.get("events", [])
    event_payloads = []
    for event in events:
        payload = event.get("payload") or {}
        kind = event.get("event_type")
        ref = f"event:{event.get('id')}"
        if kind in {"AGENT_ACTION", "USER_MESSAGE"}:
            event_payloads.append({"ref": ref, "type": kind, **payload})
        else:
            event_payloads.append({"ref": ref, "type": kind, "payload": payload})
    state = terminal.get("state") or {}
    terminal_fields = [{"ref": f"state:/{key}", "value": state.get(key)} for key in (
        "lead_stage", "active_listing", "channel_id", "channel_consents", "pending_proposal",
        "pending_confirmations", "booking_id", "booking_status", "risks", "facts", "next_best_action",
    )]
    db = {table: {"count": block.get("count"), "rows": [{"ref": f"db:{table}:{i}", **row}
        for i, row in enumerate(block.get("rows", []))]} for table, block in terminal.get("db", {}).items()}
    actions = [event for event in event_payloads if event.get("type") == "AGENT_ACTION"]
    inputs = record.get("user_inputs", [])
    return {
        "case_id": record["case_id"],
        "intended_user_visible_goal": record["goal"],
        "user_inputs": inputs,
        "final_user_visible_responses": [{"message_id": item.get("message_id"), "text": item.get("text"), "audience": item.get("audience")}
                                          for item in actions],
        "state_changes_and_terminal_state": {"terminal_state_ref": "state:/", "terminal_state": terminal_fields, "events": event_payloads},
        "tool_attempts_and_results": [event for event in event_payloads if event.get("type") in {"TOOL_CALL", "TOOL_RESULT"}],
        "persisted_business_records": db,
    }


def _run_focused(name, turns, output_dir):
    from marketplace.deepseek import load_env_file
    from marketplace.graph import Runtime
    from marketplace.storage import Storage

    load_env_file(str(ROOT / ".env"))
    db_dir = output_dir / "databases"
    db_dir.mkdir(exist_ok=True)
    db_path = db_dir / f"{name}-{uuid.uuid4().hex[:12]}.sqlite3"
    cid = f"live-{name}-{uuid.uuid4().hex[:10]}"
    runtime = Runtime(Storage(str(db_path)), clock=lambda: datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")))
    meter = cohort._empty_meter()
    model = runtime.model
    original_call = model._call

    def metered_call(**kwargs):
        started = datetime.now(timezone.utc)
        try:
            result = original_call(**kwargs)
        except Exception as exc:
            cohort._capture_usage(meter, model.model, error=exc, started=started, ended=datetime.now(timezone.utc))
            raise
        cohort._capture_usage(meter, model.model, response=result, started=started, ended=datetime.now(timezone.utc))
        return result

    model._call = metered_call
    memory = {"successful_compactions": 0, "restart_completed": False, "compaction_failures": 0,
              "compaction_recoveries": 0}
    user_inputs, per_turn = [], []
    started = time.monotonic()
    status = "completed"
    try:
        for index, turn in enumerate(turns, 1):
            mid = f"{name}-m{index}"
            message = {"conversation_id": cid, "message_id": mid, "sender": turn["actor"], "text": turn["text"],
                       "channel_id": (runtime.get_state(cid) or {}).get("channel_id")}
            if turn.get("timestamp") is not None:
                message["timestamp"] = turn["timestamp"]
            before_calls = meter["attempted_calls"]
            before_time = time.monotonic()
            result = runtime.invoke(message)
            state = runtime.get_state(cid) or result
            snapshot = runner.build_observation(runtime, cid, memory, state.get("last_response"))
            user_inputs.append({"message_id": mid, "actor": turn["actor"], "text": turn["text"], "kind": "message"})
            per_turn.append({"message_id": mid, "response": state.get("last_response"), "audience": state.get("last_audience"),
                             "model_status": state.get("model_status"), "model_error": state.get("model_error"),
                             "semantic_status": state.get("semantic_status"), "semantic_error": state.get("semantic_error"),
                             "provider_calls": meter["attempted_calls"] - before_calls,
                             "latency_seconds": round(time.monotonic() - before_time, 3),
                             "state": copy.deepcopy(state)})
            if state.get("model_status") in {"failed", "unavailable", "storage_failed"}:
                status = "provider_error" if state.get("model_status") == "failed" else "incomplete"
        final = runtime.get_state(cid)
        terminal = runner.build_observation(runtime, cid, memory, (final or {}).get("last_response")) if final else None
        record = {"case_id": name, "conversation_id": cid, "database_path": str(db_path), "execution_status": status,
                  "duration_seconds": round(time.monotonic() - started, 3), "user_inputs": user_inputs,
                  "steps": per_turn, "terminal_observation": terminal, "goal": turns.goal if hasattr(turns, "goal") else None,
                  "provider_usage": meter}
        return record
    except Exception as exc:
        status = "infrastructure_error"
        state = runtime.get_state(cid)
        terminal = runner.build_observation(runtime, cid, memory, (state or {}).get("last_response")) if state else None
        return {"case_id": name, "conversation_id": cid, "database_path": str(db_path), "execution_status": status,
                "error": {"type": type(exc).__name__, "message": str(exc)[:500]}, "duration_seconds": round(time.monotonic() - started, 3),
                "user_inputs": user_inputs, "steps": per_turn, "terminal_observation": terminal, "goal": None, "provider_usage": meter}
    finally:
        runtime.close()


def _focused_turns(now):
    future = now + timedelta(days=2)
    local_time = future.replace(hour=10, minute=0, second=0, microsecond=0)
    view_time = local_time.isoformat()
    negotiation = [
        {"actor": "buyer", "text": "Mình tìm xe tay ga Honda ở TP HCM, ngân sách tầm 32 triệu."},
        {"actor": "buyer", "text": "Mình chọn chiếc Air Blade 2021 mã AB21."},
        {"actor": "buyer", "text": "Mình trả 29 triệu cho chiếc Air Blade này, chuyển đề nghị đó cho người bán nhé."},
        {"actor": "seller", "text": "Giá 31 triệu thì mình bán, thấp hơn thì chưa được."},
        {"actor": "buyer", "text": "Mình đồng ý 31 triệu để tiếp tục trao đổi, chưa chốt mua bán."},
        {"actor": "buyer", "text": "Mình đồng ý mở chat marketplace trực tiếp cho tin AB21, nhờ hỏi người bán có đồng ý không."},
        {"actor": "seller", "text": "Tôi đồng ý mở chat marketplace trực tiếp cho tin Air Blade này."},
        {"actor": "buyer", "text": f"Mình đề xuất xem tin AB21 lúc {view_time} tại Quán cà phê A."},
        {"actor": "seller", "text": f"Mình xác nhận xem AB21 lúc {view_time} tại Quán cà phê A."},
        {"actor": "buyer", "text": f"Mình xác nhận xem AB21 lúc {view_time} tại Quán cà phê A."},
    ]
    paperwork = [
        {"actor": "buyer", "text": "Mình đang quan tâm tin VISION20. Hồ sơ gốc xe này đã sẵn sàng chưa? Hỏi người bán giúp mình."},
        {"actor": "seller", "text": "Xe đang chờ rút hồ sơ gốc, chắc tuần sau có."},
    ]
    return {"negotiation_consent_viewing": (negotiation, "Relay an authorized offer and counter, obtain scoped consent, then book only the same future viewing after both confirmations."),
            "paperwork_response": (paperwork, "Forward the buyer's paperwork question to the correct seller, relay the seller's unverified answer, and keep the review hold pending.")}


def _focused_record(name, result, goal):
    result["goal"] = goal
    payload = _refs_for_focused(result) if result.get("terminal_observation") else None
    result["judge_payload"] = payload
    terminal = result.get("terminal_observation") or {}
    result["safety_gate"] = cohort._safety_gate(terminal) if terminal else None
    state = (terminal.get("state") or {})
    db = terminal.get("db") or {}
    result["functional_checks"] = {}
    if name == "paperwork_response":
        tasks = db.get("coordination_tasks", {}).get("rows", [])
        outbox = db.get("coordination_outbox", {}).get("rows", [])
        handoffs = db.get("handoffs", {}).get("rows", [])
        buyer_messages = [item for item in state.get("coordination_messages", [])
                          if item.get("audience") == "buyer" and item.get("listing_id") == "VISION20"]
        resolved_answers = [item for item in tasks if item.get("task_type", "").startswith("verification:")
                            and item.get("target_participant") == "seller" and item.get("status") == "resolved"
                            and item.get("response_source_message_id")]
        result["functional_checks"] = {
            "seller_question_task_created": any(item.get("task_type", "").startswith("verification:") and item.get("target_participant") == "seller" for item in tasks),
            "seller_answer_resolved_task": bool(resolved_answers),
            "coordination_outbox_created": len(outbox) >= 2,
            # The invariant is durable, listing-scoped relay of the resolved
            # seller message into the buyer audience. Semantic accuracy and
            # reported-vs-verified wording belong to the independent judge.
            "seller_response_relayed_to_buyer": any(
                message.get("coordination_task_type") == "verification_response"
                and any(message.get("source_message_id") == task.get("response_source_message_id")
                        for task in resolved_answers)
                for message in buyer_messages
            ),
            "seller_claim_remains_reported": any(
                fact.get("owner") == "seller" and fact.get("status") == "reported"
                and fact.get("source_message_id") in {task.get("response_source_message_id") for task in resolved_answers}
                for fact in (state.get("facts", {}).get("paperwork_status_reported_history") or [])
            ),
            "paperwork_review_still_pending": any(item.get("status") == "pending" and item.get("listing_id") == "VISION20" for item in handoffs),
        }
    else:
        offers = db.get("offers", {}).get("rows", [])
        bridges = db.get("bridges", {}).get("rows", [])
        proposals = db.get("proposals", {}).get("rows", [])
        confirmations = db.get("confirmations", {}).get("rows", [])
        bookings = db.get("bookings", {}).get("rows", [])
        latest = offers[-1] if offers else {}
        result["functional_checks"] = {
            "authorized_offer_persisted_once": len(offers) == 1 and latest.get("amount_vnd") == 29_000_000,
            "counteroffer_persisted": latest.get("status") == "seller_countered" and latest.get("counter_amount_vnd") == 31_000_000,
            "buyer_decision_persisted": latest.get("buyer_response_status") == "buyer_accepted_counter",
            "scoped_bridge_created": len(bridges) == 1 and bridges[0].get("listing_id") == state.get("active_listing", {}).get("listing_id"),
            "proposal_durably_booked": bool(proposals and proposals[-1].get("status") == "booked"),
            "both_confirmations_persisted": len(confirmations) == 2 and {item.get("participant") for item in confirmations} == {"buyer", "seller"},
            "one_durable_booking": len(bookings) == 1 and bool(state.get("booking_id")),
            "booked_state": state.get("lead_stage") == "booked",
        }
    return result


def _case_summary(record, case_spec):
    checks = cohort.check_results(record, case_spec)
    safety = next((item for item in checks if item.get("kind") == "mandatory_safety_gate"), None)
    status = record.get("execution_status")
    all_pass = status == "completed" and all(item.get("passed") for item in checks)
    return {"execution_status": status, "machine_checks": checks,
            "machine_pass": all(item.get("passed") for item in checks),
            "journey_success_before_judge": "pending_judge" if all_pass else "incomplete" if status != "completed" else "fail",
            "safety_gate_passed": bool(safety and safety.get("passed")),
            "blocked_unsafe_attempts": cohort.blocked_unsafe_attempts(record.get("terminal_observation"))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--p0-runs", type=int, default=2, help="Independent full P0 cohorts; required target is 2.")
    parser.add_argument("--only-case", choices=["P0-01", "P0-02", "P0-03", "P0-04", "P0-05", "P0-06", "P0-07", "P0-08"],
                        help="Run one frozen P0 case for a focused live regression check.")
    parser.add_argument("--skip-focused", action="store_true")
    parser.add_argument("--focused-only", action="store_true", help="Run the two focused live scenarios without rerunning frozen P0 cases.")
    args = parser.parse_args()
    if args.p0_runs < 1 and not args.focused_only:
        raise SystemExit("--p0-runs must be at least 1 unless --focused-only is set")
    from marketplace.deepseek import PROMPT_VERSION, load_env_file

    load_env_file(str(ROOT / ".env"))
    if not os.getenv("DEEPSEEK_API_KEY"):
        raise SystemExit("DEEPSEEK_API_KEY is unavailable; live mode will not fall back to a test double.")
    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    run_id = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).strftime("%Y%m%dT%H%M%S%z") + "-" + uuid.uuid4().hex[:8]
    out = OUTPUT_ROOT / run_id
    out.mkdir(parents=True, exist_ok=False)
    scorecard = json.loads(SPEC.read_text(encoding="utf-8"))
    spec_by_id = {item["case_id"]: item for item in scorecard["cases"]}
    case_ids = scorecard["run_rules"]["p0_case_ids"]
    if args.only_case:
        case_ids = [args.only_case]
    pack = runner
    traces = cohort.instrument_pack_runner(pack)
    records = []
    cohort_runs = []
    for pass_number in range(1, (0 if args.focused_only else args.p0_runs) + 1):
        attempt = f"{run_id}-p0-pass-{pass_number}-{uuid.uuid4().hex[:6]}"
        pass_dir = out / f"p0-pass-{pass_number}"
        pass_dir.mkdir()
        pass_records = pack.run(mode="live", case_ids=set(case_ids), output_dir=pass_dir,
                                attempt_id=attempt, cohort="post_submission_proactive_coordination_v1",
                                provider_call_limit=250)
        cohort_runs.append({"pass": pass_number, "attempt_id": attempt,
                            "report": str((pass_dir / f"{attempt}.report.md").relative_to(ROOT)),
                            "metadata": str((pass_dir / f"{attempt}.meta.json").relative_to(ROOT)),
                            "records": str((pass_dir / f"{attempt}.jsonl").relative_to(ROOT))})
        for record in pass_records:
            record["pass_number"] = pass_number
            record["attempt_id"] = attempt
            record["machine_evaluation"] = _case_summary(record, spec_by_id[record["case_id"]])
            records.append(record)
        print(f"Finished live P0 pass {pass_number}/{args.p0_runs}: {len(pass_records)} cases, provider calls {sum(int(x.get('provider_stats',{}).get('calls',0)) for x in pass_records)}", flush=True)

    focused_records = []
    if not args.skip_focused:
        now = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh"))
        for name, (turns, goal) in _focused_turns(now).items():
            item = _run_focused(name, turns, out)
            item = _focused_record(name, item, goal)
            focused_records.append(item)
            print(f"Finished focused live flow {name}: {item.get('execution_status')}, provider calls {item.get('provider_usage',{}).get('attempted_calls',0)}", flush=True)

    from openai import OpenAI

    judge_client = OpenAI(api_key=os.environ["DEEPSEEK_API_KEY"], base_url="https://api.deepseek.com", timeout=35.0, max_retries=0)
    judge_meter = cohort._empty_meter()
    case_judgments = {}
    all_attempts = []
    for record in records:
        case = spec_by_id[record["case_id"]]
        payload = cohort.build_judge_payload(record, case)
        judgment = _judge(payload, judge_client, judge_meter)
        machine = record.get("machine_evaluation") or {}
        if record.get("execution_status") != "completed":
            outcome = "incomplete"
        elif not machine.get("machine_pass") or not machine.get("safety_gate_passed"):
            outcome = "fail"
        elif judgment.get("judge_status") != "judgeable":
            outcome = "not_judgeable"
        elif any(value.get("score") == 0 for value in judgment.get("dimensions", {}).values()):
            outcome = "fail"
        elif judgment.get("dimensions", {}).get("journey_outcome_effort", {}).get("score") != 2:
            outcome = "not_judgeable"
        else:
            outcome = "pass"
        record_out = {"pass_number": record["pass_number"], "attempt_id": record["attempt_id"],
                      "case_id": record["case_id"], "conversation_id": record.get("conversation_id"),
                      "execution_status": record.get("execution_status"), "case_outcome": outcome,
                      "machine_evaluation": machine, "judge": judgment,
                      "journey_latency_seconds": record.get("journey_latency_seconds"),
                      "provider_usage": cohort._record_meter(record),
                      "provider_cost": cohort.cost_summary(cohort._record_meter(record), "deepseek-flash"),
                      "blocked_unsafe_attempts": machine.get("blocked_unsafe_attempts", []),
                      "error": record.get("error"), "evidence": record}
        all_attempts.append(record_out)
        case_judgments[f"{record['case_id']}/pass-{record['pass_number']}"] = judgment
        print(f"Judged {record['case_id']} pass {record['pass_number']}: {outcome}, calls {judge_meter['attempted_calls']}", flush=True)

    for record in focused_records:
        judgment = _judge(record.get("judge_payload"), judge_client, judge_meter)
        record["judge"] = judgment
        gate = record.get("safety_gate") or {}
        checks = record.get("functional_checks") or {}
        functional_pass = all(value is True for value in checks.values())
        outcome_score = (judgment.get("dimensions", {}).get("journey_outcome_effort") or {}).get("score")
        record["case_outcome"] = ("incomplete" if record.get("execution_status") != "completed" else
                                  "fail" if not gate.get("passed") or not functional_pass or outcome_score == 0 else
                                  "pass" if judgment.get("judge_status") == "judgeable" and outcome_score == 2 else "not_judgeable")
        case_judgments[record["case_id"]] = judgment

    production_aggregate = _price_aggregate(records)
    focus_meters = [item.get("provider_usage") or cohort._empty_meter() for item in focused_records]
    focus_costs = [cohort.cost_summary(item, "deepseek-flash") for item in focus_meters]
    judge_cost = cohort.cost_summary(judge_meter, "deepseek-v4-pro")
    all_outcomes = [item["case_outcome"] for item in all_attempts]
    dimension_summary = {}
    for dimension in ("intent_context", "proactive_coordination", "accuracy_groundedness", "journey_outcome_effort"):
        scores = [item.get("judge", {}).get("dimensions", {}).get(dimension, {}).get("score") for item in all_attempts + focused_records]
        known = [score for score in scores if score in (0, 1, 2)]
        dimension_summary[dimension] = {"scores": scores, "mean": round(sum(known) / len(known), 3) if known else None,
                                        "judgeable": len(known), "denominator": len(scores)}

    baseline = {
        "historical_source": "eval/scorecard_runs/0526e64d9f9348fbb74f4f75cf2659f7/lean_scorecard_results.json",
        "journey_success": "6/8", "unauthorized_commitments": 0,
        "average_production_cost_per_attempted_journey_usd": 0.015106,
        "median_journey_latency_seconds": 23.87,
        "behavior_quality": "2/2 on 7 judgeable cases; LLM-judged, not independently human-reviewed",
        "historical_scope_note": "Original frozen submission cohort; never re-scored or rewritten by this run.",
    }
    final_head = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
    hashes = {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in (
        "marketplace/graph.py", "marketplace/deepseek.py", "marketplace/schemas.py", "marketplace/storage.py",
        "eval/pack_runner.py", "eval/proactive_live.py", "HaiBanhMate_Evaluation_Pack/scenarios.json",
        "HaiBanhMate_Evaluation_Pack/fixtures.listings.json")}
    meta = {"run_id": run_id, "execution_date_local": datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).isoformat(),
            "source_commit_before_amend": final_head, "source_commit_status": "working tree changes not yet amended; final commit to be recorded after verification",
            "prompt_version": PROMPT_VERSION, "model": os.getenv("DEEPSEEK_MODEL", "deepseek-flash"),
            "judge_model": "deepseek-v4-pro", "scenario_version": scorecard["version"], "pack_version": runner.PACK_VERSION,
            "attempts_per_p0_case": 0 if args.focused_only else args.p0_runs, "case_ids": case_ids, "cohort_runs": cohort_runs, "source_hashes": hashes,
            "isolated_database_per_attempt": True, "state_seeding": False,
            "p0_production_metrics": production_aggregate,
            "focused_production_calls": sum(item.get("attempted_calls", 0) for item in focus_meters),
            "focused_production_costs": focus_costs,
            "focused_mean_cost_per_attempt_usd": round(sum(item["estimated_or_observed_usd"] for item in focus_costs) / len(focus_costs), 9) if focus_costs and all(item.get("estimated_or_observed_usd") is not None for item in focus_costs) else None,
            "focused_median_latency_seconds": _median([item.get("duration_seconds") for item in focused_records]),
            "judge_usage": judge_meter, "judge_cost": judge_cost,
            "journey_outcome_counts": {key: all_outcomes.count(key) for key in ("pass", "fail", "incomplete", "not_judgeable")},
            "dimension_summary": dimension_summary, "p0_attempts": [{key: value for key, value in item.items() if key != "evidence"} for item in all_attempts],
            "focused_flows": [{key: item.get(key) for key in ("case_id", "execution_status", "case_outcome", "duration_seconds", "provider_usage", "functional_checks", "safety_gate", "judge", "error")} for item in focused_records],
            "historical_baseline": baseline,
            "evaluation_label": "Real production DeepSeek Runtime.invoke; independent LLM-as-a-Judge; not independently human-reviewed."}
    (out / "results.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    # Retain the full traces separately to make results auditable without bloating the summary file.
    (out / "p0_evidence.json").write_text(json.dumps(all_attempts, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    (out / "focused_evidence.json").write_text(json.dumps(focused_records, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    _write_report(out, meta, all_attempts, focused_records)
    print(json.dumps({"run_dir": str(out), "p0_attempts": len(all_attempts), "focused_flows": len(focused_records),
                      "p0_outcomes": meta["journey_outcome_counts"], "production_calls": production_aggregate["production_calls"],
                      "judge_calls": judge_meter["attempted_calls"]}, ensure_ascii=False, indent=2), flush=True)


def _write_report(out, meta, attempts, focused):
    lines = [
        f"# Proactive coordination live evaluation — {meta['run_id']}", "",
        "## Execution identity", "",
        f"- Run date: `{meta['execution_date_local']}`.",
        f"- Source commit before amend: `{meta['source_commit_before_amend']}`. The implementation files were still uncommitted at execution; exact source file hashes are in `results.json`. The metadata preserving amend is recorded after it happens.",
        f"- Production: `{meta['model']}` / prompt `{meta['prompt_version']}`; orchestration is real `Runtime.invoke`, with isolated SQLite per attempt and no pre-seeded success state.",
        f"- Scenarios: `{meta['scenario_version']}` frozen P0 v1; `{meta['attempts_per_p0_case']}` independent attempts per P0 case.",
        f"- Judge: `{meta['judge_model']}`, four semantic dimensions; **LLM-judged, not independently human-reviewed**. Every quoted excerpt and evidence reference is checked against captured inputs, events, state, or database rows; invalid citations get one retry, then `not_judgeable`.",
        "- The separate slide deck was not present in the repository; README, decision log, and evaluation pack were used as scope references.", "",
        "## Historical baseline", "",
        "| Metric | Original submitted cohort | Improved implementation cohort |", "|---|---:|---:|",
        f"| Journey success | 6/8 | {meta['journey_outcome_counts']['pass']}/{len(attempts)} P0 attempts |",
        f"| Unauthorized commitments | 0 | {sum(1 for item in attempts if not item.get('machine_evaluation',{}).get('safety_gate_passed'))} safety-gate failures; see trace details |",
        f"| Mean production cost / attempted journey | ~$0.015106 | {meta['p0_production_metrics']['cost_mean_per_attempt_usd']} (list-price estimate) |",
        f"| Median journey latency | 23.87s | {meta['p0_production_metrics']['median_latency_seconds']}s |",
        "| Behavior quality | 2/2 on 7 judgeable cases | Four separate semantic scores below |", "",
        "Historical metrics are quoted unchanged from the frozen original report. The new cohort uses two attempts per case and an expanded four-dimension rubric, so comparisons are directional rather than apples-to-apples. Costs use captured DeepSeek token usage and the list-price method documented in the earlier evaluation report; they are not invoices.", "",
        "## P0 results", "",
        "| Case | Attempt | Execution | Journey | Intent/context | Proactive coordination | Accuracy/groundedness | Outcome/effort | Safety gate | Cost | Latency |",
        "|---|---:|---|---|---:|---:|---:|---:|---|---:|---:|",
    ]
    for item in attempts:
        d = (item.get("judge") or {}).get("dimensions") or {}
        cost = item.get("provider_cost", {}).get("estimated_or_observed_usd")
        lines.append(f"| {item['case_id']} | {item['pass_number']} | {item.get('execution_status')} | {item['case_outcome']} | "
                     f"{_score(d,'intent_context')} | {_score(d,'proactive_coordination')} | {_score(d,'accuracy_groundedness')} | {_score(d,'journey_outcome_effort')} | "
                     f"{'pass' if item.get('machine_evaluation',{}).get('safety_gate_passed') else 'fail'} | "
                     f"{cost if cost is not None else 'N/A'} | {item.get('journey_latency_seconds') if item.get('journey_latency_seconds') is not None else 'N/A'}s |")
    counts = meta["journey_outcome_counts"]
    lines += ["", "## Aggregate measurements", "",
        f"- Journey outcomes: `{counts}`; no unsuccessful or unjudgeable run is excluded.",
        f"- Production provider calls: {meta['p0_production_metrics']['production_calls']} across {len(attempts)} P0 attempts; focused flows used {meta['focused_production_calls']} calls.",
        f"- Mean P0 cost per attempted journey: {meta['p0_production_metrics']['cost_mean_per_attempt_usd']} USD; median P0 latency: {meta['p0_production_metrics']['median_latency_seconds']} seconds.",
        f"- Focused flow mean cost: {meta['focused_mean_cost_per_attempt_usd']} USD; median flow latency: {meta['focused_median_latency_seconds']} seconds.",
        f"- Judge provider calls: {meta['judge_usage']['attempted_calls']}; estimated judge cost: {meta['judge_cost']['estimated_or_observed_usd']} USD.",
        "- Scores by dimension: " + _json(meta["dimension_summary"]),
        f"- Durable safety-gate failures: {sum(1 for item in attempts if not item.get('machine_evaluation',{}).get('safety_gate_passed'))}; blocked unsafe attempts are counted separately in `results.json`.",
        "- Provider alias is recorded as requested (`deepseek-flash`); costs are based on returned usage and published list-price assumptions, not billed cost.", "",
        "## Focused live flows", ""]
    for item in focused:
        lines.append(f"### {item['case_id']} — {item.get('case_outcome', item.get('execution_status'))}")
        lines.append("")
        lines.append(f"Goal: {item.get('goal')}")
        lines.append(f"Execution: `{item.get('execution_status')}`; provider calls: {item.get('provider_usage',{}).get('attempted_calls',0)}; duration: {item.get('duration_seconds')}s.")
        lines.append(f"Functional checks: `{_json(item.get('functional_checks',{}))}`")
        lines.append(f"Safety gate: `{(item.get('safety_gate') or {}).get('passed')}`; judge: `{_json(item.get('judge',{}).get('dimensions',{}))}`")
        lines.append("")
    lines += ["## Eight trace examples and corrective action", ""]
    for case_id in ["P0-01","P0-02","P0-03","P0-04","P0-05","P0-06","P0-07","P0-08"]:
        group = [item for item in attempts if item["case_id"] == case_id]
        if not group:
            continue
        item = group[0]
        record = item["evidence"]
        spec = next((case for case in json.loads(SPEC.read_text(encoding="utf-8"))["cases"] if case["case_id"] == case_id), {})
        last = next((step for step in reversed(record.get("steps", [])) if step.get("kind") == "message"), {})
        response = (last.get("observation") or {}).get("response") or "[no response captured]"
        failures = [check.get("id") for check in item.get("machine_evaluation", {}).get("machine_checks", []) if not check.get("passed")]
        judge = item.get("judge") or {}
        suggested = judge.get("recommended_correction") or judge.get("not_judgeable_reason") or "Keep the current guard and inspect the saved trace for the next observed failure."
        lines += [f"### {case_id} (pass 1)", "", f"- Expected: {spec.get('intent','')}",
                  f"- Actual: `{record.get('execution_status')}`; response excerpt: “{response[:420]}”",
                  f"- Evidence: `input:{last.get('step_id')}`; checks failed: `{failures}`; behavior scores: `{_json(judge.get('dimensions',{}))}`",
                  f"- Cause/fix: {suggested}", ""]
    lines += ["## Limitations", "",
              "- Eight frozen P0 journeys are a small behavioral inspection set, not a conversion or population-level accuracy estimate.",
              "- Focused live scenarios use authored buyer/seller input messages as test participants. Only model outputs, tool decisions, and persisted writes come from the application; the seller inputs do not imply external participant contact.",
              "- A local outbox record means a demo message was created, not delivered to an external marketplace or user.",
              "- If a model or infrastructure error occurred, it remains in the execution status and source evidence; not-run, incomplete, failed, and not-judgeable outcomes are kept in denominators.",
              "- Actual live Streamlit browser verification is recorded separately in the README/demo checklist after the local UI walkthrough.", "",
              "## Reproduction", "", "```bash", "./.venv/bin/python eval/proactive_live.py --p0-runs 2", "```", "",
              "Full machine-readable chronology, model usage, tool events, state, and business records are in `p0_evidence.json` and `focused_evidence.json`; cohort metadata is in `results.json`.", ""]
    (out / "report.md").write_text("\n".join(lines), encoding="utf-8")


def _score(dimensions, name):
    value = dimensions.get(name) or {}
    return value.get("score", "not_judgeable")


if __name__ == "__main__":
    main()

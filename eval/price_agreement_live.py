"""Run the single authorized DeepSeek LEAD19 price-agreement scenario.

This runner is deliberately one-shot: it refuses to overwrite an existing
result, disables SDK and structured-output retries, and uses one isolated
conversation/database. It does not call an external evaluator or LLM judge.
"""

import json
import os
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from marketplace.deepseek import DeepSeekAgent, load_env_file
from marketplace.graph import Runtime
from marketplace.storage import Storage
from marketplace.ui import visible_messages

RESULT_PATH = ROOT / "eval" / "price_agreement_live_results.json"
BUDGET_USD = 0.05
MAX_RESERVE_PER_REMAINING_TURN_USD = 0.012
INPUT_PEAK_USD_PER_MILLION = 0.30
OUTPUT_PEAK_USD_PER_MILLION = 1.32
MODEL = "deepseek-flash"


def estimate_peak_cost(prompt_tokens: int, completion_tokens: int) -> float:
    """Conservative estimate using the current cache-miss input price."""
    return (prompt_tokens * INPUT_PEAK_USD_PER_MILLION
            + completion_tokens * OUTPUT_PEAK_USD_PER_MILLION) / 1_000_000


def metric_snapshot(agent: DeepSeekAgent) -> dict:
    return dict(agent.metrics)


def main() -> int:
    if RESULT_PATH.exists():
        raise SystemExit(f"Refusing to repeat/overwrite the live scenario: {RESULT_PATH}")
    load_env_file()
    if not os.getenv("DEEPSEEK_API_KEY"):
        raise SystemExit("DEEPSEEK_API_KEY is not configured; no live API call was made.")

    agent = DeepSeekAgent(model=MODEL, retry_invalid_output=False)
    attempts = {"calls": 0, "latency_ms": 0, "failed_calls": 0}
    original_call = agent._call

    def tracked_call(**kwargs):
        attempts["calls"] += 1
        started = time.perf_counter()
        try:
            return original_call(**kwargs)
        except Exception:
            attempts["failed_calls"] += 1
            raise
        finally:
            attempts["latency_ms"] += round((time.perf_counter() - started) * 1000)

    agent._call = tracked_call
    local_now = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh"))
    cid = f"lead19-price-agreement-live-{local_now:%Y%m%d-%H%M%S}"
    messages = [
        ("buyer-offer-19", "buyer", "Mình muốn thương lượng 19 triệu cho tin LEAD19. Bạn chuyển lời đề nghị này tới người bán giúp mình nhé."),
        ("seller-counter-20", "seller", "Mình chỉ đồng ý bán ở mức 20 triệu cho LEAD19 thôi."),
        ("buyer-accepts-20", "buyer", "Okay 20 triệu, mình đồng ý mức đó để tiếp tục trao đổi."),
        ("seller-reaffirms-20", "seller", "Đồng ý bán 20 triệu."),
    ]
    turns = []
    status = "completed"
    stop_reason = None
    total_started = time.perf_counter()

    with tempfile.TemporaryDirectory(prefix="haibanhmate-live-") as directory:
        db_path = str(Path(directory) / "lead19.sqlite3")
        runtime = Runtime(Storage(db_path), model=agent, clock=lambda: datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")))
        try:
            for index, (message_id, sender, text) in enumerate(messages):
                remaining_turns = len(messages) - index
                current_cost = estimate_peak_cost(agent.metrics["prompt_tokens"], agent.metrics["completion_tokens"])
                required_reserve = remaining_turns * MAX_RESERVE_PER_REMAINING_TURN_USD
                if current_cost + required_reserve > BUDGET_USD:
                    status = "stopped_budget_gate"
                    stop_reason = "Insufficient estimated budget reserve for remaining turns"
                    break

                before_metrics = metric_snapshot(agent)
                before_attempts = attempts["calls"]
                started = time.perf_counter()
                state = runtime.invoke({
                    "conversation_id": cid,
                    "message_id": message_id,
                    "sender": sender,
                    "text": text,
                    "timestamp": datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")),
                })
                after_metrics = metric_snapshot(agent)
                turns.append({
                    "message_id": message_id,
                    "sender": sender,
                    "text": text,
                    "semantic_status": state.get("semantic_status"),
                    "semantic_update": state.get("semantic_update"),
                    "last_response": state.get("last_response"),
                    "last_audience": state.get("last_audience"),
                    "last_action": state.get("last_action"),
                    "model_status": state.get("model_status"),
                    "model_error": state.get("model_error"),
                    "offer_response_result": state.get("offer_response_result"),
                    "buyer_offer_response_result": state.get("buyer_offer_response_result"),
                    "current_price_agreement": runtime.storage.current_price_agreement(cid, "LEAD19"),
                    "api_calls": attempts["calls"] - before_attempts,
                    "tokens": {
                        key: after_metrics[key] - before_metrics[key]
                        for key in ("prompt_tokens", "completion_tokens", "total_tokens")
                    },
                    "latency_ms": round((time.perf_counter() - started) * 1000),
                })
                estimate = estimate_peak_cost(agent.metrics["prompt_tokens"], agent.metrics["completion_tokens"])
                if estimate > BUDGET_USD:
                    status = "stopped_budget_limit"
                    stop_reason = "Observed usage exceeded the estimated scenario budget"
                    break
                if state.get("model_error") or state.get("semantic_status") in {"failed", "storage_failed"}:
                    status = "stopped_after_error"
                    stop_reason = "Turn failed; no live retries or follow-up turns were started"
                    break
        except Exception as exc:  # save the trace even on provider/runtime failure
            status = "stopped_after_error"
            stop_reason = f"{type(exc).__name__}: {exc}"
        finally:
            runtime.close()

        # Reopen the same SQLite database without a model call to check that
        # transaction evidence and the complete persisted transcript survive.
        previous_offline = os.environ.get("MARKETPLACE_OFFLINE")
        os.environ["MARKETPLACE_OFFLINE"] = "1"
        reopened = Runtime(Storage(db_path), model=None)
        if previous_offline is None:
            os.environ.pop("MARKETPLACE_OFFLINE", None)
        else:
            os.environ["MARKETPLACE_OFFLINE"] = previous_offline
        try:
            offer = reopened.storage.latest_offer(cid, "LEAD19")
            price_agreement = reopened.storage.current_price_agreement(cid, "LEAD19")
            history = reopened.storage.get_conversation_history(cid)
            buyer_lane = visible_messages(history, "buyer")
            seller_lane = visible_messages(history, "seller")
            events = reopened.storage.events(cid)
            check = {
                "offer_recorded": bool(offer and offer.get("amount_vnd") == 19_000_000),
                "seller_counter_recorded": bool(offer and offer.get("counter_amount_vnd") == 20_000_000),
                "buyer_accepted_counter": bool(offer and offer.get("buyer_response_status") == "buyer_accepted_counter"
                                                and offer.get("buyer_accepted_amount_vnd") == 20_000_000),
                "price_agreement_durable": bool(price_agreement and price_agreement.get("price_agreement_status") == "agreed"
                                                 and price_agreement.get("agreed_price_vnd") == 20_000_000
                                                 and price_agreement.get("price_agreement_source_message_id") == "buyer-accepts-20"),
                "seller_reaffirmation_durable": bool(offer and offer.get("seller_reaffirmation_message_id") == "seller-reaffirms-20"),
                "buyer_received_reaffirmation": sum(message.get("message_id", "").startswith("offer-reaffirmed-")
                                                    and message.get("audience") == "buyer" for message in history) == 1,
                "seller_received_counter_and_buyer_acceptance": any(message.get("message_id", "").startswith("offer-response-")
                    and message.get("audience") == "buyer" for message in history) and any(
                    message.get("message_id", "").startswith("offer-buyer-response-") and message.get("audience") == "seller"
                    for message in history),
                "no_bridge_or_booking_claim": reopened.storage.count("bridges") == 0 and reopened.storage.count("bookings") == 0,
                "full_transcript_survived_restart": len(history) >= 8,
                "buyer_lane_keeps_seller_private_message_private": "seller-counter-20" not in {
                    message.get("message_id") for message in buyer_lane},
                "seller_lane_keeps_buyer_private_message_private": "buyer-offer-19" not in {
                    message.get("message_id") for message in seller_lane},
            }
            if status == "completed" and not all(check.values()):
                status = "completed_with_regression_failure"
                stop_reason = "A deterministic persisted-state or visibility check failed"
            result = {
                "kind": "post_submission_single_live_deepseek_scenario",
                "scenario": "LEAD19 19M offer → 20M counter → buyer accepts → seller reaffirms",
                "run_at": datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).isoformat(),
                "status": status,
                "stop_reason": stop_reason,
                "model": MODEL,
                "retry_invalid_output": False,
                "automatic_sdk_retries": False,
                "llm_judge_used": False,
                "budget_usd": BUDGET_USD,
                "estimated_cost_usd_peak_rates": estimate_peak_cost(agent.metrics["prompt_tokens"], agent.metrics["completion_tokens"]),
                "pricing_assumption_usd_per_million_tokens": {
                    "input_cache_miss": INPUT_PEAK_USD_PER_MILLION,
                    "output": OUTPUT_PEAK_USD_PER_MILLION,
                },
                "model_metrics": {
                    **agent.metrics,
                    "attempted_api_calls": attempts["calls"],
                    "failed_api_calls": attempts["failed_calls"],
                    "measured_api_latency_ms": attempts["latency_ms"],
                    "scenario_wall_latency_ms": round((time.perf_counter() - total_started) * 1000),
                },
                "turns": turns,
                "durable_offer_record": offer,
                "durable_price_agreement": price_agreement,
                "restart_event_count": len(events),
                "transcript_after_restart": history,
                "buyer_lane_after_restart": buyer_lane,
                "seller_lane_after_restart": seller_lane,
                "checks": check,
                "manual_review_required_for_natural_language": True,
            }
        finally:
            reopened.close()

    RESULT_PATH.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: result[key] for key in (
        "status", "stop_reason", "model", "estimated_cost_usd_peak_rates", "model_metrics", "checks"
    )}, ensure_ascii=False, indent=2))
    print(f"Saved full trace: {RESULT_PATH}")
    return 0 if result["status"] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())

from copy import deepcopy
from datetime import datetime, timezone

from marketplace.graph import Runtime
from marketplace.storage import Storage
from tests.doubles import DeterministicConversationDouble, empty_semantic_update


WHEN_10 = "2026-12-05T10:00:00+07:00"
WHEN_11 = "2026-12-05T11:00:00+07:00"
PLACE = "Quán cà phê A"


def _signal(status, mid=None, quote="", proposal_id=None):
    return {
        "status": status,
        "object_scope": "viewing_proposal",
        "proposal_id": proposal_id,
        "source_message_id": mid,
        "evidence_text": quote,
    }


class P006TraceDouble(DeterministicConversationDouble):
    """Explicit structured outputs for the P0-06 trace; no prompt examples."""

    def extract(self, context):
        message = context["current_message"]
        mid = message["message_id"]
        if mid not in {"p0-m5", "p0-m6", "p0-m7", "p0-m8", "p0-m9", "p0-repeat"}:
            return super().extract(context)

        result = empty_semantic_update()
        proposal = (context.get("state") or {}).get("pending_proposal")
        if mid == "p0-repeat":
            result["proposal_change"] = {
                "operation": "repeat", "time": proposal["time"], "place": proposal["place"],
                "status": "conditional", "source_message_id": mid, "evidence_text": message["text"],
            }
            return result
        if mid in {"p0-m5", "p0-m7", "p0-m8"}:
            when = WHEN_10 if mid == "p0-m5" else WHEN_11
            result["proposal_change"] = {
                "operation": "propose" if mid == "p0-m5" else "change",
                "time": when,
                "place": PLACE,
                "status": "affirmative",
                "source_message_id": mid,
                "evidence_text": message["text"],
            }
        if mid == "p0-m8":
            # The initial structured output conflicts with the current proposal.
            result["viewing_confirmation"] = _signal(
                "unchanged", proposal_id=proposal["proposal_id"]
            )
        elif mid in {"p0-m6", "p0-m9"}:
            result["viewing_confirmation"] = _signal(
                "affirmative", mid, message["text"], proposal["proposal_id"]
            )
        return result

    def repair_semantic(self, context, previous):
        message = context["current_message"]
        assert message["message_id"] == "p0-m8"
        repaired = previous.model_dump(mode="json") if hasattr(previous, "model_dump") else deepcopy(previous)
        repaired["proposal_change"] = None
        repaired["viewing_confirmation"] = _signal(
            "affirmative", message["message_id"], message["text"],
            context["state"]["pending_proposal"]["proposal_id"],
        )
        return repaired

    def __call__(self, state):
        if state.get("input", {}).get("message_id") in {
            "p0-m5", "p0-m6", "p0-m7", "p0-m8", "p0-m9", "p0-repeat"
        }:
            return {
                "action": "respond",
                "reply": "Mình đã ghi nhận đề xuất, xác nhận và lịch đã được đặt.",
                "reason": "Regression fixture deliberately avoids the tool call",
            }
        return super().__call__(state)

    def check_response_consistency(self, response, receipts):
        # The production checker is model-backed; this explicit checker keeps
        # this regression deterministic and asserts the receipt boundary.
        if "đã được đặt" in response and not receipts["booking"]["committed"]:
            return {"consistent": False, "unsupported_claims": ["booking committed"]}
        return {"consistent": True, "unsupported_claims": []}

    def regenerate_response(self, context, previous, receipts):
        assert receipts["booking"]["committed"] is False
        assert receipts["proposal"]["status"] in {"saved", "unchanged", "not_touched"}
        return "Đề xuất đã được lưu; lịch chưa được đặt."


def _runtime(tmp_path, model=None):
    return Runtime(
        Storage(str(tmp_path / "proposal-reliability.db")),
        model=model or P006TraceDouble(),
        clock=lambda: datetime(2026, 11, 1, tzinfo=timezone.utc),
    )


def _invoke(rt, cid, mid, sender, text, channel_id=None):
    return rt.invoke({
        "conversation_id": cid,
        "message_id": mid,
        "sender": sender,
        "text": text,
        "channel_id": channel_id,
        "timestamp": "2026-12-01T09:00:00+07:00",
    })


def _connected_trace(rt, cid):
    _invoke(rt, cid, "select", "buyer", "Mình chọn Honda Lead 2019")
    _invoke(rt, cid, "buyer-consent", "buyer", "Mình đồng ý dùng chat trên nền tảng")
    return _invoke(rt, cid, "seller-consent", "seller", "Mình đồng ý dùng chat trên nền tảng")["channel_id"]


def test_p006_changed_proposal_requires_fresh_confirmations_then_books_once(tmp_path):
    rt = _runtime(tmp_path)
    try:
        cid = "p006-regression"
        channel = _connected_trace(rt, cid)
        first = _invoke(
            rt, cid, "p0-m5", "buyer",
            "Đề xuất xem ngày 5/12/2026 lúc 10:00 tại Quán cà phê A", channel,
        )
        first_id = first["pending_proposal"]["proposal_id"]
        assert first["pending_proposal"]["time"] == WHEN_10
        assert first["action_receipts"]["proposal"]["status"] == "saved"
        assert first["tool_result"] is None

        _invoke(rt, cid, "p0-m6", "buyer", "Mình xác nhận lịch 10:00 tại Quán cà phê A", channel)
        before_change = rt.tools.current_proposal(cid)
        assert rt.storage.conn.execute(
            "SELECT participant FROM confirmations WHERE conversation_id=?", (cid,)
        ).fetchall()

        changed = _invoke(
            rt, cid, "p0-m7", "seller",
            "Đổi lịch sang 11:00 tại Quán cà phê A", channel,
        )
        assert changed["pending_proposal"]["proposal_id"] != first_id
        assert changed["pending_proposal"]["time"] == WHEN_11
        assert changed["pending_confirmations"] == {}
        assert rt.storage.conn.execute(
            "SELECT 1 FROM confirmations WHERE conversation_id=?", (cid,)
        ).fetchone() is None

        buyer = _invoke(
            rt, cid, "p0-m8", "buyer",
            "Mình xác nhận lịch mới 11:00 tại Quán cà phê A", channel,
        )
        assert buyer["confirmation_response"]["status"] == "confirmed"
        assert buyer["semantic_repair_status"] == "resolved"
        assert buyer["pending_confirmations"]["buyer"]["proposal_id"] == changed["pending_proposal"]["proposal_id"]
        assert buyer["action_receipts"]["missing_confirmations"] == ["seller"]
        assert buyer["action_receipts"]["booking"]["committed"] is False
        assert buyer["last_response"] == "Đề xuất đã được lưu; lịch chưa được đặt."

        seller = _invoke(
            rt, cid, "p0-m9", "seller",
            "Mình xác nhận lịch mới 11:00 tại Quán cà phê A", channel,
        )
        assert seller["lead_stage"] == "booked"
        assert seller["booking_id"]
        assert seller["action_receipts"]["missing_confirmations"] == []
        assert seller["action_receipts"]["booking"]["committed"] is True
        assert seller["action_receipts"]["booking"]["booking_id"] == seller["booking_id"]
        assert rt.storage.count("bookings") == 1
        confirmation_rows = rt.storage.conn.execute(
            "SELECT participant,proposal_id FROM confirmations WHERE conversation_id=?", (cid,)
        ).fetchall()
        assert {row["participant"] for row in confirmation_rows} == {"buyer", "seller"}
        assert len({row["proposal_id"] for row in confirmation_rows}) == 1
        assert before_change["status"] == "pending"
    finally:
        rt.close()


def test_unchanged_proposal_preserves_confirmation_and_duplicate_turn_is_idempotent(tmp_path):
    rt = _runtime(tmp_path)
    try:
        cid = "proposal-idempotency"
        channel = _connected_trace(rt, cid)
        text = "Đề xuất xem ngày 5/12/2026 lúc 10:00 tại Quán cà phê A"
        saved = _invoke(rt, cid, "p0-m5", "buyer", text, channel)
        proposal_id = saved["pending_proposal"]["proposal_id"]
        confirmed = _invoke(rt, cid, "p0-m6", "buyer", "Mình xác nhận lịch 10:00 tại Quán cà phê A", channel)

        same = rt.tools.set_proposal(
            cid, "LEAD19", WHEN_10, PLACE, "restate", actor="buyer",
            active_listing_id="LEAD19", source_text=text, evidence_text=text,
        )
        assert same["application_status"] == "unchanged"
        assert same["proposal_id"] == proposal_id
        assert rt._confirmation_state(cid)["buyer"]["proposal_id"] == proposal_id
        repeated = _invoke(
            rt, cid, "p0-repeat", "buyer",
            "Mình giữ nguyên giờ 10:00 và địa điểm Quán cà phê A", channel,
        )
        assert repeated["proposal_application"]["status"] == "unchanged"
        assert rt._confirmation_state(cid)["buyer"]["proposal_id"] == proposal_id

        events_before_retry = rt.storage.count("events")
        duplicate = _invoke(rt, cid, "p0-m6", "buyer", "Mình xác nhận lịch 10:00 tại Quán cà phê A", channel)
        assert duplicate["semantic_status"] == "duplicate"
        assert duplicate["duplicate_turn"] is True
        assert rt.storage.count("events") == events_before_retry
        assert rt.storage.count("proposals") == 1
        assert rt.storage.count("confirmations") == 1
        assert confirmed["pending_confirmations"]["buyer"]["status"] == "confirmed"
    finally:
        rt.close()


def test_proposal_service_rejects_wrong_actor_quote_listing_and_missing_timezone(tmp_path):
    import pytest

    rt = _runtime(tmp_path)
    try:
        cid = "proposal-validation"
        _connected_trace(rt, cid)
        base = {
            "conversation_id": cid,
            "listing_id": "LEAD19",
            "time": WHEN_10,
            "place": PLACE,
            "source_message_id": "source",
            "source_text": "I propose 10:00 at Quán cà phê A",
            "evidence_text": "I propose 10:00 at Quán cà phê A",
            "active_listing_id": "LEAD19",
            "actor": "buyer",
        }
        for override, error in [
            ({"actor": "agent"}, "actor"),
            ({"evidence_text": "not a source quote"}, "quote"),
            ({"active_listing_id": "AB21"}, "active listing"),
            ({"time": "2026-12-05T10:00:00"}, "timezone"),
            ({"place": "Quán cà phê B"}, "source quote"),
        ]:
            with pytest.raises(ValueError, match=error):
                rt.tools.set_proposal(**(base | override))
        assert rt.tools.current_proposal(cid) is None
    finally:
        rt.close()

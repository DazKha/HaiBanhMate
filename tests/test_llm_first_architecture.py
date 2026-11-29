from marketplace.graph import Runtime
from marketplace.storage import Storage


class SemanticAndActionDouble:
    """A scripted model double; its outputs are already structured semantic decisions."""

    def __init__(self, update, action=None):
        self.update = update
        self.action = action or {"reply": "Đã ghi nhận.", "action": "respond", "reason": "Acknowledge the request", "evidence": []}
        self.extraction_calls = 0
        self.action_calls = 0

    def extract(self, context):
        self.extraction_calls += 1
        if callable(self.update):
            return self.update(context)
        return self.update

    def __call__(self, state):
        self.action_calls += 1
        return self.action


def test_runtime_uses_structured_semantic_update_and_trusts_envelope_actor(tmp_path):
    update = {
        "intents": ["change_budget", "search_listings"],
        "constraint_updates": [{"field": "buyer_budget_hard_cap_vnd", "operation": "set", "value": 28000000, "source_message_id": "m1", "evidence_text": "Mình nâng ngân sách lên 28 triệu"}],
        "price_mentions": [],
        "listing_reference": {"kind": "none", "evidence_text": ""},
        "channel_consent": {"status": "unchanged", "object_scope": "marketplace_chat", "evidence_text": ""},
        "viewing_confirmation": {"status": "unchanged", "object_scope": "viewing_proposal", "proposal_id": None, "evidence_text": ""},
        "intermediary_preference": {"status": "unchanged", "object_scope": "intermediary", "evidence_text": ""},
        "personal_contact": {"status": "unchanged", "object_scope": "personal_contact", "evidence_text": ""},
        "proposal_change": None,
        "risk_updates": [],
        "verification_requests": [],
        "uncertainties": [],
    }
    model = SemanticAndActionDouble(update, {"reply": "Đã tìm theo mức mới.", "action": "respond", "reason": "Budget updated", "evidence": ["m1"]})
    runtime = Runtime(Storage(str(tmp_path / "llm-state.sqlite")), model=model)

    result = runtime.invoke({"conversation_id": "llm-state", "message_id": "m1", "sender": "buyer", "text": "Mình nâng ngân sách lên 28 triệu"})

    assert model.extraction_calls == 1
    assert result["constraints"]["buyer_budget_vnd"] == 28000000
    assert result["facts"]["buyer_budget_cap"]["source_message_id"] == "m1"
    assert result["next_best_action"]["type"] == "respond"
    runtime.close()


def test_unavailable_model_does_not_fall_back_to_keyword_policy(tmp_path, monkeypatch):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.setenv("MARKETPLACE_OFFLINE", "1")
    runtime = Runtime(Storage(str(tmp_path / "unavailable.sqlite")), model=None)

    result = runtime.invoke({"conversation_id": "unavailable", "message_id": "m1", "sender": "buyer", "text": "Tìm Honda tối đa 26tr ở HCM"})

    assert result["tool_request"] is None
    assert result["model_error"] == "ModelUnavailable"
    assert "không khả dụng" in result["last_response"].lower()
    assert result["constraints"] == {}
    runtime.close()


def test_semantic_listing_reference_must_be_in_model_context(tmp_path):
    update = {
        "intents": ["select_listing"], "constraint_updates": [], "price_mentions": [],
        "listing_reference": {"kind": "explicit_id", "listing_id": "NOT-IN-INVENTORY", "source_message_id": "m1", "evidence_text": "Mình chọn NOT-IN-INVENTORY"},
        "channel_consent": {"status": "unchanged", "object_scope": "marketplace_chat", "evidence_text": ""},
        "viewing_confirmation": {"status": "unchanged", "object_scope": "viewing_proposal", "proposal_id": None, "evidence_text": ""},
        "intermediary_preference": {"status": "unchanged", "object_scope": "intermediary", "evidence_text": ""},
        "personal_contact": {"status": "unchanged", "object_scope": "personal_contact", "evidence_text": ""},
        "proposal_change": None, "risk_updates": [], "verification_requests": [], "uncertainties": [],
    }
    runtime = Runtime(Storage(str(tmp_path / "invalid-listing.sqlite")), model=SemanticAndActionDouble(update))

    result = runtime.invoke({"conversation_id": "invalid-listing", "message_id": "m1", "sender": "buyer", "text": "Mình chọn NOT-IN-INVENTORY"})

    assert result["active_listing"] is None
    assert result["open_questions"]
    runtime.close()


def test_refusal_semantics_are_applied_only_for_trusted_sender(tmp_path):
    update = {
        "intents": ["connect"], "constraint_updates": [], "price_mentions": [],
        "listing_reference": {"kind": "none", "evidence_text": ""},
        "channel_consent": {"status": "negative", "object_scope": "marketplace_chat", "source_message_id": "consent", "evidence_text": "Mình xin phép không mở kênh này nhé"},
        "viewing_confirmation": {"status": "unchanged", "object_scope": "viewing_proposal", "proposal_id": None, "evidence_text": ""},
        "intermediary_preference": {"status": "unchanged", "object_scope": "intermediary", "evidence_text": ""},
        "personal_contact": {"status": "unchanged", "object_scope": "personal_contact", "evidence_text": ""},
        "proposal_change": None, "risk_updates": [], "verification_requests": [], "uncertainties": [],
    }
    def scripted(context):
        if context["current_message"]["message_id"] == "select":
            return {**update, "channel_consent": {"status": "unchanged", "object_scope": "marketplace_chat", "evidence_text": ""}, "listing_reference": {"kind": "model_year", "model_signal": "Air Blade", "year_signal": 2021, "source_message_id": "select", "evidence_text": "Mình chọn Air Blade 2021"}, "intents": ["select_listing"]}
        return update
    runtime = Runtime(Storage(str(tmp_path / "actor.sqlite")), model=SemanticAndActionDouble(scripted))
    runtime.invoke({"conversation_id": "actor", "message_id": "select", "sender": "buyer", "text": "Mình chọn Air Blade 2021"})
    result = runtime.invoke({"conversation_id": "actor", "message_id": "consent", "sender": "seller", "text": "Mình xin phép không mở kênh này nhé"})

    assert result["channel_consents"]["seller"]["status"] == "refused"
    assert result["channel_consents"]["seller"]["source_message_id"] == "consent"
    assert result["channel_id"] is None
    runtime.close()

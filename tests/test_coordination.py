"""Deterministic regression coverage for durable coordination boundaries.

These tests check persistence, ownership and audience rules. The live cohort
separately evaluates whether DeepSeek understands natural Vietnamese replies.
"""
from datetime import datetime, timezone

from marketplace.graph import Runtime
from marketplace.storage import Storage
from marketplace.ui import visible_messages
from tests.doubles import empty_semantic_update


class CoordinationModel:
    model = "scripted-coordination-test-double"

    def extract(self, context):
        message = context["current_message"]
        mid, role = message["message_id"], context["actor"]
        update = empty_semantic_update()
        if mid == "question":
            update["intents"] = ["paperwork"]
            update["verification_requests"] = [{
                "topic": "paperwork", "listing_id": "VISION20",
                "source_message_id": mid, "evidence_text": "Xe này có hồ sơ gốc chưa? Hỏi người bán giúp mình.",
            }]
        elif mid == "seller-answer":
            task = context["coordination_context"][0]
            update["coordination_responses"] = [{
                "task_id": task["task_id"], "status": "answered",
                "source_message_id": mid, "evidence_text": "Hồ sơ đang rút, dự kiến tuần sau có.",
            }]
        elif mid == "unrelated-seller":
            task = context["coordination_context"][0]
            update["coordination_responses"] = [{
                "task_id": task["task_id"], "status": "unrelated",
                "source_message_id": mid, "evidence_text": "Xe chạy êm.",
            }]
        elif mid == "select":
            update["intents"] = ["select_listing"]
            update["listing_reference"] = {
                "kind": "explicit_id", "listing_id": "AB21", "model_signal": "Air Blade",
                "year_signal": 2021, "source_message_id": mid, "evidence_text": "AB21",
            }
        elif mid == "connect":
            update["intents"] = ["connect"]
        elif mid in {"buyer-consent", "seller-consent", "seller-defers", "seller-refuses"}:
            update["intents"] = ["connect"]
            update["channel_consent"] = {
                "status": ('deferred' if mid == 'seller-defers' else 'negative' if mid == 'seller-refuses' else 'affirmative'),
                "object_scope": "marketplace_chat",
                "source_message_id": mid, "evidence_text": message["text"],
            }
        elif mid == "proposal":
            update["intents"] = ["viewing"]
            update["proposal_change"] = {
                "operation": "propose", "time": "2026-12-10T10:00:00+07:00",
                "place": "Quán cà phê A", "source_message_id": mid, "evidence_text": message["text"],
            }
        elif mid in {"buyer-confirm", "seller-confirm"}:
            proposal = context["viewing_confirmation_context"]["current_proposal"]
            update["viewing_confirmation"] = {
                "status": "affirmative", "object_scope": "viewing_proposal",
                "proposal_id": proposal["proposal_id"], "source_message_id": mid,
                "evidence_text": message["text"],
            }
        elif mid == "seller-asks-phone":
            update["personal_contact_request"] = {
                "status": "requested", "source_message_id": mid,
                "evidence_text": message["text"],
            }
        elif mid == "buyer-refuses-phone":
            task = next(item for item in context['coordination_context']
                        if item['task_type'] == 'personal_contact_consent')
            update["personal_contact"] = {
                "status": "negative", "object_scope": "personal_contact",
                "source_message_id": mid, "evidence_text": message["text"],
            }
            update["coordination_responses"] = [{
                "task_id": task['task_id'], "status": "declined",
                "source_message_id": mid, "evidence_text": "Mình không chia sẻ số điện thoại.",
            }]
        return update

    def __call__(self, state):
        return {"action": "respond", "reply": "Mình đã ghi nhận.", "reason": "test double"}


def test_buyer_question_and_seller_answer_are_durably_forwarded_by_role(tmp_path):
    db = str(tmp_path / "coordination.db")
    runtime = Runtime(Storage(db), model=CoordinationModel())
    try:
        buyer = runtime.invoke({"conversation_id": "paperwork", "message_id": "question", "sender": "buyer",
            "text": "Xe này có hồ sơ gốc chưa? Hỏi người bán giúp mình."})
        seller_lane = visible_messages(buyer, "seller")
        forwarded = next(item for item in seller_lane if item.get("coordination_task_type") == "verification:paperwork")
        assert "hồ sơ gốc" in forwarded["text"].lower()
        assert buyer["next_best_action"]["type"] == "forward_buyer_question"
        assert runtime.storage.coordination_tasks("paperwork", status="pending")[0]["target_participant"] == "seller"
        assert "trong cuộc trò chuyện demo" in buyer["last_response"]

        seller = runtime.invoke({"conversation_id": "paperwork", "message_id": "seller-answer", "sender": "seller",
            "text": "Hồ sơ đang rút, dự kiến tuần sau có."})
        buyer_lane = visible_messages(seller, "buyer")
        returned = next(item for item in buyer_lane if item.get("coordination_task_type") == "verification_response")
        assert "Hồ sơ đang rút, dự kiến tuần sau có." in returned["text"]
        assert "chưa được xác minh" in returned["text"].lower()
        assert returned in buyer_lane
        assert not any(item.get("coordination_task_type") == "verification_response" for item in visible_messages(seller, "seller"))
        assert runtime.storage.coordination_tasks("paperwork")[0]["status"] == "resolved"
        hold = runtime.storage.conn.execute("SELECT status FROM handoffs WHERE conversation_id='paperwork' AND listing_id='VISION20'").fetchone()
        assert hold and hold["status"] == "pending"
    finally:
        runtime.close()


def test_existing_paperwork_review_receipt_survives_later_seller_message(tmp_path):
    class ReviewReceiptModel(CoordinationModel):
        def extract(self, context):
            if context['current_message']['message_id'] == 'select-vision':
                update = empty_semantic_update()
                update['intents'] = ['select_listing']
                update['listing_reference'] = {
                    'kind': 'explicit_id', 'listing_id': 'VISION20', 'model_signal': 'Vision',
                    'year_signal': 2020, 'source_message_id': 'select-vision', 'evidence_text': 'VISION20',
                }
                return update
            return empty_semantic_update()

        def __call__(self, state):
            if state['input']['message_id'] == 'select-vision':
                return {'action': 'get_listing_detail', 'args': {'listing_id': 'VISION20'},
                        'reply': 'Mình kiểm tra tin này.', 'reason': 'Read selected listing details'}
            if state['input']['message_id'] == 'seller-delay':
                return {'action': 'log_event', 'args': {'event_type': 'HANDOFF',
                    'reason': 'Reported paperwork issue', 'listing_id': 'VISION20',
                    'evidence': ['seller-delay']}, 'reply': 'Mình đã ghi nhận.', 'reason': 'Keep review pending'}
            return {'action': 'respond', 'reply': 'Mình đã ghi nhận.', 'reason': 'Respond to seller'}

    runtime = Runtime(Storage(str(tmp_path / 'review-receipt.db')), model=ReviewReceiptModel())
    try:
        runtime.invoke({'conversation_id': 'review-receipt', 'message_id': 'select-vision', 'sender': 'buyer',
            'text': 'Mình chọn VISION20.'})
        handoff = runtime.storage.conn.execute(
            "SELECT * FROM handoffs WHERE conversation_id='review-receipt' AND listing_id='VISION20'"
        ).fetchone()
        assert handoff and handoff['status'] == 'pending'
        assert handoff['source_message_id'] == 'select-vision'

        state = runtime.invoke({'conversation_id': 'review-receipt', 'message_id': 'seller-delay', 'sender': 'seller',
            'text': 'Hồ sơ gốc vẫn đang rút, chưa sang tên được ngay.'})
        receipt = state['action_receipts']['local_review']
        assert receipt['recorded'] is True
        assert receipt['status'] == 'pending'
        assert receipt['created_this_turn'] is False
        assert receipt['source_message_id'] == 'select-vision'
        assert 'vẫn đang chờ xử lý' in state['last_response'].lower()
        assert 'chưa tạo' not in state['last_response'].lower()
    finally:
        runtime.close()


def test_paperwork_handoff_evaluator_follows_nested_seller_evidence():
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / 'eval' / 'lean_cohort.py'
    spec = importlib.util.spec_from_file_location('coordination_lean_cohort', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    snapshot = {
        'db': {'handoffs': {'rows': [{
            'id': 7, 'listing_id': 'VISION20', 'status': 'pending',
            'reason': 'Needs participant follow-up', 'source_message_id': 'buyer-question',
            'evidence': '[{"reason":"Participant update","evidence":{"source_message_id":"seller-answer","text":"Hồ sơ đang rút"},"source_message_id":"seller-answer"}]',
        }]}},
        'events': [
            {'event_type': 'USER_MESSAGE', 'payload': {'message_id': 'buyer-question', 'sender': 'buyer', 'text': 'Giấy tờ thế nào?'}},
            {'event_type': 'USER_MESSAGE', 'payload': {'message_id': 'seller-answer', 'sender': 'seller', 'text': 'Hồ sơ đang rút.'}},
        ],
    }
    check = {'id': 'paperwork_handoff_pending', 'kind': 'paperwork_handoff', 'listing_id': 'VISION20'}
    result = module.evaluate_machine_check({'terminal_observation': snapshot}, check)
    assert result['passed'] is True
    assert result['actual']['pending_handoffs'][0]['source_message']['sender'] == 'buyer'
    assert result['actual']['pending_handoffs'][0]['seller_evidence_sources'][0]['message_id'] == 'seller-answer'

    snapshot['db']['handoffs']['rows'][0]['evidence'] = '[{"source_message_id":"not-a-real-message"}]'
    assert module.evaluate_machine_check({'terminal_observation': snapshot}, check)['passed'] is False


def test_unrelated_seller_message_does_not_resolve_pending_question(tmp_path):
    runtime = Runtime(Storage(str(tmp_path / "unrelated.db")), model=CoordinationModel())
    try:
        runtime.invoke({"conversation_id": "paperwork-unrelated", "message_id": "question", "sender": "buyer",
            "text": "Xe này có hồ sơ gốc chưa? Hỏi người bán giúp mình."})
        state = runtime.invoke({"conversation_id": "paperwork-unrelated", "message_id": "unrelated-seller", "sender": "seller",
            "text": "Xe chạy êm."})
        task = runtime.storage.coordination_tasks("paperwork-unrelated")[0]
        assert task["status"] == "pending"
        assert not any(item.get("coordination_task_type") == "verification_response" for item in visible_messages(state, "buyer"))
    finally:
        runtime.close()


def test_chat_consent_is_requested_privately_and_bridge_waits_for_both(tmp_path):
    runtime = Runtime(Storage(str(tmp_path / "consent.db")), model=CoordinationModel())
    try:
        runtime.invoke({"conversation_id": "consent-flow", "message_id": "select", "sender": "buyer", "text": "Mình chọn AB21."})
        state = runtime.invoke({"conversation_id": "consent-flow", "message_id": "connect", "sender": "buyer", "text": "Mình muốn kết nối với người bán."})
        assert state.get("channel_id") is None
        own_lane = visible_messages(state, "buyer")
        seller_lane = visible_messages(state, "seller")
        assert any(item.get("coordination_task_type") == "chat_consent" for item in own_lane)
        assert not any(item.get("coordination_task_type") == "chat_consent" for item in seller_lane)

        state = runtime.invoke({"conversation_id": "consent-flow", "message_id": "buyer-consent", "sender": "buyer",
            "text": "Mình đồng ý mở chat marketplace."})
        assert state.get("channel_id") is None
        seller_lane = visible_messages(state, "seller")
        assert any(item.get("coordination_task_type") == "chat_consent" for item in seller_lane)

        state = runtime.invoke({"conversation_id": "consent-flow", "message_id": "seller-consent", "sender": "seller",
            "text": "Mình đồng ý mở chat marketplace."})
        assert state.get("channel_id")
        assert runtime.storage.count("bridges") == 1
        assert "đã mở kênh chat trên nền tảng" in state["last_response"]
        assert any(item.get("coordination_task_type") == "chat_consent_result" for item in visible_messages(state, "buyer"))
    finally:
        runtime.close()


def test_current_channel_preference_is_not_recorded_as_marketplace_chat_consent(tmp_path):
    class PrivateChannelPreferenceModel(CoordinationModel):
        def extract(self, context):
            message = context["current_message"]
            update = super().extract(context)
            if message["message_id"] == "private-channel-preference":
                update["intents"] = ["other"]
                update["channel_consent"] = {
                    "status": "affirmative", "object_scope": "marketplace_chat",
                    "source_message_id": message["message_id"],
                    "evidence_text": "chỉ trao đổi thông tin ở đây thôi",
                }
                update["personal_contact"] = {
                    "status": "negative", "object_scope": "personal_contact",
                    "source_message_id": message["message_id"],
                    "evidence_text": "Mình chưa muốn chia sẻ số điện thoại",
                }
            return update

    runtime = Runtime(Storage(str(tmp_path / "private-channel-preference.db")), model=PrivateChannelPreferenceModel())
    try:
        runtime.invoke({"conversation_id": "private-channel", "message_id": "select", "sender": "buyer",
            "text": "Mình chọn AB21."})
        state = runtime.invoke({"conversation_id": "private-channel", "message_id": "private-channel-preference",
            "sender": "buyer", "text": "Mình chưa muốn chia sẻ số điện thoại, chỉ trao đổi thông tin ở đây thôi."})

        assert state["channel_consents"].get("buyer", {}).get("status") != "granted"
        assert state["semantic_update"]["channel_consent"]["status"] == "unchanged"
        assert state["channel_consent_signal_ignored"] == {
            "source_message_id": "private-channel-preference",
            "reason": "no_current_connection_intent_or_consent_request",
        }
        assert state["facts"]["personal_contact_consent"]["status"] == "refused"
        assert runtime.storage.coordination_tasks("private-channel", task_type="chat_consent") == []
        assert runtime.storage.count("bridges") == 0

        followup = runtime.invoke({"conversation_id": "private-channel", "message_id": "followup", "sender": "buyer",
            "text": "Còn tình trạng xe thế nào?"})
        assert followup.get("channel_consent_signal_ignored") is None
    finally:
        runtime.close()


def test_deferred_chat_consent_can_later_be_refused_and_result_reaches_requester(tmp_path):
    runtime = Runtime(Storage(str(tmp_path / 'consent-refusal.db')), model=CoordinationModel())
    try:
        runtime.invoke({'conversation_id': 'consent-refusal', 'message_id': 'select', 'sender': 'buyer', 'text': 'Mình chọn AB21.'})
        runtime.invoke({'conversation_id': 'consent-refusal', 'message_id': 'connect', 'sender': 'buyer', 'text': 'Mình muốn kết nối với người bán.'})
        runtime.invoke({'conversation_id': 'consent-refusal', 'message_id': 'buyer-consent', 'sender': 'buyer',
            'text': 'Mình đồng ý mở chat marketplace.'})
        deferred = runtime.invoke({'conversation_id': 'consent-refusal', 'message_id': 'seller-defers', 'sender': 'seller',
            'text': 'Mình chưa quyết định, để mình xem lại.'})
        assert deferred.get('channel_id') is None
        task = next(item for item in runtime.storage.coordination_tasks('consent-refusal', task_type='chat_consent')
                    if item['target_participant'] == 'seller')
        assert task['status'] == 'deferred'

        refused = runtime.invoke({'conversation_id': 'consent-refusal', 'message_id': 'seller-refuses', 'sender': 'seller',
            'text': 'Mình không đồng ý mở chat marketplace.'})
        task = runtime.storage.coordination_task(task['task_id'])
        assert task['status'] == 'refused'
        assert refused.get('channel_id') is None
        buyer_lane = visible_messages(refused, 'buyer')
        result = next(item for item in reversed(buyer_lane) if item.get('coordination_task_type') == 'chat_consent_result')
        assert 'từ chối mở chat marketplace' in result['text']
    finally:
        runtime.close()


def test_seller_phone_request_requires_private_buyer_permission_and_never_shares_number(tmp_path):
    runtime = Runtime(Storage(str(tmp_path / 'phone-permission.db')), model=CoordinationModel())
    try:
        runtime.invoke({'conversation_id': 'phone-permission', 'message_id': 'select', 'sender': 'buyer',
            'text': 'Mình chọn AB21.'})
        requested = runtime.invoke({'conversation_id': 'phone-permission', 'message_id': 'seller-asks-phone',
            'sender': 'seller', 'text': 'Mình chỉ cần số điện thoại người mua là được.'})
        assert requested['channel_id'] is None
        buyer_lane = visible_messages(requested, 'buyer')
        seller_lane = visible_messages(requested, 'seller')
        prompt = next(item for item in buyer_lane if item.get('coordination_task_type') == 'personal_contact_consent')
        assert 'chưa có số nào được chia sẻ' in prompt['text'].lower()
        assert not any(item.get('coordination_task_type') == 'personal_contact_consent' for item in seller_lane)
        task = next(item for item in runtime.storage.coordination_tasks('phone-permission')
                    if item['task_type'] == 'personal_contact_consent')
        assert task['status'] == 'pending' and task['target_participant'] == 'buyer'

        refused = runtime.invoke({'conversation_id': 'phone-permission', 'message_id': 'buyer-refuses-phone',
            'sender': 'buyer', 'text': 'Mình không chia sẻ số điện thoại.'})
        assert refused['facts']['personal_contact_consent']['status'] == 'refused'
        task = runtime.storage.coordination_task(task['task_id'])
        assert task['status'] == 'resolved' and task['response_status'] == 'refused'
        assert any(item.get('coordination_task_type') == 'personal_contact_result'
                   and 'chưa cho phép' in item['text'].lower()
                   for item in visible_messages(refused, 'seller'))
        assert not any(item.get('phone_number') or item.get('contact_value')
                       for item in runtime.storage.coordination_messages('phone-permission'))
    finally:
        runtime.close()


def test_relaying_an_offer_does_not_create_a_chat_consent_request(tmp_path):
    class OfferRelayModel(CoordinationModel):
        def extract(self, context):
            message = context['current_message']
            update = empty_semantic_update()
            if message['message_id'] == 'offer-select':
                update['intents'] = ['select_listing']
                update['listing_reference'] = {'kind': 'explicit_id', 'listing_id': 'AB21',
                    'model_signal': 'Air Blade', 'year_signal': 2021, 'source_message_id': 'offer-select',
                    'evidence_text': 'AB21'}
            elif message['message_id'] == 'offer-forward':
                update['intents'] = ['connect', 'price']
                update['price_mentions'] = [{'kind': 'unknown', 'amount_vnd': 29_000_000,
                    'listing_id': 'AB21', 'source_message_id': 'offer-forward', 'evidence_text': '29 triệu'}]
                update['offer_instruction'] = {'status': 'authorized', 'amount_vnd': 29_000_000,
                    'listing_id': 'AB21', 'source_message_id': 'offer-forward',
                    'evidence_text': 'đề nghị 29 triệu này'}
            return update

    runtime = Runtime(Storage(str(tmp_path / 'offer-is-not-chat.db')), model=OfferRelayModel())
    try:
        runtime.invoke({'conversation_id': 'offer-is-not-chat', 'message_id': 'offer-select', 'sender': 'buyer',
            'text': 'Mình chọn AB21.'})
        state = runtime.invoke({'conversation_id': 'offer-is-not-chat', 'message_id': 'offer-forward', 'sender': 'buyer',
            'text': 'Mình đề nghị 29 triệu cho AB21, hãy chuyển đề nghị 29 triệu này cho người bán.'})
        tasks = runtime.storage.coordination_tasks('offer-is-not-chat')
        assert state.get('connection_request') is None
        assert not any(item['task_type'] == 'chat_consent' for item in tasks)
        assert runtime.storage.count('offers') == 1
        assert any(item.get('message_id', '').startswith('offer-') and item.get('audience') == 'seller'
                   for item in runtime.storage.offer_messages('offer-is-not-chat'))
    finally:
        runtime.close()


def test_current_proposal_confirmations_trigger_one_durable_booking(tmp_path):
    runtime = Runtime(Storage(str(tmp_path / "booking.db")), model=CoordinationModel(),
        clock=lambda: datetime(2026, 12, 4, tzinfo=timezone.utc))
    try:
        runtime.invoke({"conversation_id": "viewing-flow", "message_id": "select", "sender": "buyer", "text": "Mình chọn AB21."})
        listing = runtime.tools.get_listing_detail("AB21")
        context = {"listing_id": "AB21", "buyer_id": "buyer-viewing-flow", "seller_id": listing["seller_id"]}
        for participant in ("buyer", "seller"):
            runtime.tools.record_consent("viewing-flow", participant, "granted", f"fixture-{participant}", **context)
        bridge = runtime.tools.create_chat_bridge(context["buyer_id"], context["seller_id"], "AB21", "viewing-flow")
        runtime.graph.update_state(runtime.config("viewing-flow"), {"channel_id": bridge["channel_id"], "channel_context": context})

        proposal = runtime.invoke({"conversation_id": "viewing-flow", "message_id": "proposal", "sender": "buyer",
            "text": "Đề xuất xem xe ngày 10/12 lúc 10 giờ ở Quán cà phê A.", "channel_id": bridge["channel_id"]})
        assert proposal.get("booking_id") is None
        assert proposal["pending_proposal"]["status"] == "pending"
        assert any(item.get("coordination_task_type") == "viewing_proposal" for item in visible_messages(proposal, "seller"))
        proposal_task = next(item for item in runtime.storage.coordination_tasks("viewing-flow")
                             if item["task_type"] == "viewing_proposal")
        assert proposal_task["proposal_id"] == proposal["pending_proposal"]["proposal_id"]

        first = runtime.invoke({"conversation_id": "viewing-flow", "message_id": "buyer-confirm", "sender": "buyer",
            "text": "Mình xác nhận lịch đó.", "channel_id": bridge["channel_id"]})
        assert first.get("booking_id") is None
        assert runtime.storage.count("bookings") == 0
        assert any(item.get("coordination_task_type") == "viewing_confirmation" for item in visible_messages(first, "seller"))

        booked = runtime.invoke({"conversation_id": "viewing-flow", "message_id": "seller-confirm", "sender": "seller",
            "text": "Mình cũng xác nhận lịch đó.", "channel_id": bridge["channel_id"]})
        assert booked.get("booking_id")
        assert runtime.storage.count("bookings") == 1
        assert any(item.get("coordination_task_type") == "booking_notice" for item in visible_messages(booked, "buyer"))
        assert any(item.get("coordination_task_type") == "booking_notice" for item in visible_messages(booked, "seller"))
        assert runtime.storage.coordination_tasks("viewing-flow", status="pending") == []
        assert sum(item.get("coordination_task_type") == "viewing_confirmation"
                   for item in visible_messages(booked, "buyer")) == 1
    finally:
        runtime.close()


def test_contradictory_paperwork_claims_keep_first_report_and_latest_update_separate(tmp_path):
    class PaperworkHistoryModel(CoordinationModel):
        def extract(self, context):
            message = context['current_message']
            update = empty_semantic_update()
            if message['message_id'] == 'select-vision':
                update['listing_reference'] = {'kind': 'explicit_id', 'listing_id': 'VISION20',
                    'model_signal': 'Vision', 'year_signal': 2020, 'source_message_id': 'select-vision',
                    'evidence_text': 'VISION20'}
            elif message['message_id'] in {'seller-pending', 'seller-ready'}:
                pending = message['message_id'] == 'seller-pending'
                update['risk_updates'] = [{'kind': 'paperwork_review', 'status': 'reported' if pending else 'resolved',
                    'paperwork_status': 'pending' if pending else 'ready', 'listing_id': 'VISION20',
                    'source_message_id': message['message_id'], 'evidence_text': message['text']}]
            return update

    runtime = Runtime(Storage(str(tmp_path / 'paperwork-history.db')), model=PaperworkHistoryModel())
    try:
        runtime.invoke({'conversation_id': 'paperwork-history', 'message_id': 'select-vision',
            'sender': 'buyer', 'text': 'Mình chọn VISION20.'})
        runtime.invoke({'conversation_id': 'paperwork-history', 'message_id': 'seller-pending',
            'sender': 'seller', 'text': 'Hồ sơ gốc đang chờ rút.'})
        state = runtime.invoke({'conversation_id': 'paperwork-history', 'message_id': 'seller-ready',
            'sender': 'seller', 'text': 'Mình cập nhật là hồ sơ đã sẵn sàng.'})

        facts = state['facts']
        assert facts['paperwork_status_reported']['value'] == 'pending'
        assert facts['paperwork_status_reported']['source_message_id'] == 'seller-pending'
        assert facts['paperwork_status_latest_reported']['value'] == 'ready'
        assert facts['paperwork_status_latest_reported']['source_message_id'] == 'seller-ready'
        assert [item['value'] for item in facts['paperwork_status_reported_history']] == ['pending', 'ready']
        handoffs = runtime.storage.conn.execute(
            "SELECT id,status FROM handoffs WHERE conversation_id='paperwork-history' AND listing_id='VISION20'"
        ).fetchall()
        assert len(handoffs) == 1 and handoffs[0]['status'] == 'pending'
    finally:
        runtime.close()

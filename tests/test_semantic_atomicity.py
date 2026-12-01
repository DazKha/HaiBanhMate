from copy import deepcopy

from tests.doubles import DeterministicConversationDouble
from tests.test_context_safety import invoke, make_runtime, grant_buyer_and_seller, seed_current_proposal, select_listing


class ReplayOldConsentDouble(DeterministicConversationDouble):
    def extract(self, context):
        update = super().extract(context)
        message_id = context['current_message']['message_id']
        if message_id == 'initial-grant':
            self.old_grant = deepcopy(update)
        elif message_id == 'unrelated-replay':
            return deepcopy(self.old_grant)
        return update


def test_replayed_old_grant_cannot_overwrite_new_refusal(tmp_path):
    model = ReplayOldConsentDouble()
    rt = make_runtime(tmp_path)
    rt.model = model
    cid = 'stale-consent-replay'
    select_listing(rt, cid)
    invoke(rt, cid, 'initial-grant', 'buyer', 'Mình đồng ý dùng chat trên nền tảng')
    refused = invoke(rt, cid, 'new-refusal', 'buyer', 'Mình đổi ý, không đồng ý mở chat nữa')
    assert refused['channel_consents']['buyer']['status'] == 'refused'

    replayed = invoke(rt, cid, 'unrelated-replay', 'buyer', 'Mình muốn hỏi thêm về giá xe')
    assert replayed['channel_consents']['buyer']['status'] == 'refused'
    assert replayed['channel_consents']['buyer']['source_message_id'] == 'new-refusal'

    invoke(rt, cid, 'seller-current-grant', 'seller', 'Mình đồng ý dùng chat trên nền tảng')
    assert rt.get_state(cid)['channel_id'] is None
    assert rt.storage.count('bridges') == 0


class ReplayOldConfirmationDouble(DeterministicConversationDouble):
    def extract(self, context):
        update = super().extract(context)
        message_id = context['current_message']['message_id']
        if message_id == 'confirm-original':
            self.old_confirmation = deepcopy(update)
        elif message_id == 'replay-confirmation':
            return deepcopy(self.old_confirmation)
        return update


def test_old_proposal_confirmation_cannot_restore_after_proposal_change(tmp_path):
    rt = make_runtime(tmp_path)
    model = ReplayOldConfirmationDouble(rt)
    rt.model = model
    cid = 'stale-proposal-confirmation'
    select_listing(rt, cid)
    connected = grant_buyer_and_seller(rt, cid)
    original = seed_current_proposal(rt, cid)
    invoke(rt, cid, 'confirm-original', 'buyer', 'Mình xác nhận lịch', connected['channel_id'])

    changed = invoke(rt, cid, 'change-proposal', 'buyer', 'Mình đồng ý lịch nhưng đổi sang 11 giờ', connected['channel_id'])
    assert changed['pending_proposal']['proposal_id'] != original['proposal_id']
    assert changed['pending_confirmations'] == {}

    replayed = invoke(rt, cid, 'replay-confirmation', 'buyer', 'Mình hỏi thêm về địa điểm', connected['channel_id'])
    assert replayed['pending_proposal']['proposal_id'] == changed['pending_proposal']['proposal_id']
    assert replayed['pending_confirmations'] == {}
    assert rt.storage.conn.execute('SELECT 1 FROM confirmations WHERE conversation_id=?', (cid,)).fetchone() is None
    assert replayed.get('booking_id') is None
    assert rt.storage.count('bookings') == 0


class MixedValidAndInvalidUpdateDouble(DeterministicConversationDouble):
    def extract(self, context):
        update = super().extract(context)
        message = context['current_message']
        if message['message_id'] == 'mixed-invalid-update':
            update['channel_consent'] = {
                'status': 'affirmative', 'object_scope': 'marketplace_chat',
                'source_message_id': message['message_id'], 'evidence_text': message['text'],
            }
            update['proposal_change'] = {
                'operation': 'change', 'time': 'not-a-time', 'place': None, 'status': 'conditional',
                'source_message_id': message['message_id'], 'evidence_text': message['text'],
            }
        return update


def test_semantic_update_failure_rolls_back_facts_and_business_records(tmp_path):
    rt = make_runtime(tmp_path)
    model = MixedValidAndInvalidUpdateDouble(rt)
    rt.model = model
    cid = 'semantic-atomicity'
    select_listing(rt, cid)
    connected = grant_buyer_and_seller(rt, cid)
    invoke(rt, cid, 'budget-26', 'buyer', 'Ngân sách tối đa 26 triệu')
    proposal = seed_current_proposal(rt, cid)
    invoke(rt, cid, 'existing-confirmation', 'buyer', 'Mình xác nhận lịch', connected['channel_id'])
    consent_before = [tuple(row) for row in rt.storage.conn.execute(
        'SELECT participant,status,source_message_id,listing_id FROM consents WHERE conversation_id=? ORDER BY participant', (cid,)
    )]
    proposal_before = tuple(rt.storage.conn.execute(
        'SELECT proposal_id,listing_id,time,place,status,source_message_id FROM proposals WHERE conversation_id=?', (cid,)
    ).fetchone())
    confirmations_before = [tuple(row) for row in rt.storage.conn.execute(
        'SELECT participant,proposal_id,source_message_id FROM confirmations WHERE conversation_id=? ORDER BY participant', (cid,)
    )]

    state = invoke(rt, cid, 'mixed-invalid-update', 'buyer', 'Mình đồng ý mở chat, nâng ngân sách lên tối đa 28 triệu, đổi lịch sang giờ chưa rõ', connected['channel_id'])

    assert state['constraints']['buyer_budget_vnd'] == 26_000_000
    assert state['facts']['buyer_budget_cap']['value'] == 26_000_000
    assert state['semantic_status'] == 'failed'
    assert state['model_status'] == 'failed'
    assert 'chưa áp dụng thay đổi' in state['last_response']
    assert rt.storage.has_message(cid, 'mixed-invalid-update')
    assert any(event['event_type'] == 'MODEL_ERROR' and event['payload']['message_id'] == 'mixed-invalid-update'
               for event in rt.storage.events(cid))
    assert consent_before == [tuple(row) for row in rt.storage.conn.execute(
        'SELECT participant,status,source_message_id,listing_id FROM consents WHERE conversation_id=? ORDER BY participant', (cid,)
    )]
    assert proposal_before == tuple(rt.storage.conn.execute(
        'SELECT proposal_id,listing_id,time,place,status,source_message_id FROM proposals WHERE conversation_id=?', (cid,)
    ).fetchone())
    assert confirmations_before == [tuple(row) for row in rt.storage.conn.execute(
        'SELECT participant,proposal_id,source_message_id FROM confirmations WHERE conversation_id=? ORDER BY participant', (cid,)
    )]
    assert state['pending_proposal']['proposal_id'] == proposal['proposal_id']

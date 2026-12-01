from tests.doubles import DeterministicConversationDouble
from datetime import datetime, timezone

import pytest

from marketplace.graph import Runtime
from marketplace.storage import Storage


def make_runtime(tmp_path):
    return Runtime(
        Storage(str(tmp_path / 'context.db')),
        model=DeterministicConversationDouble(),
        clock=lambda: datetime(2026, 11, 1, tzinfo=timezone.utc),
    )


def invoke(rt, cid, mid, sender, text, channel_id=None):
    return rt.invoke({
        'conversation_id': cid,
        'message_id': mid,
        'sender': sender,
        'text': text,
        'channel_id': channel_id,
    })


def select_listing(rt, cid, text='Mình chọn Air Blade 2021'):
    return invoke(rt, cid, 'select-' + text, 'buyer', text)


def grant_buyer_and_seller(rt, cid):
    invoke(rt, cid, 'buyer-consent', 'buyer', 'Mình đồng ý dùng chat trên nền tảng')
    return invoke(rt, cid, 'seller-consent', 'seller', 'Mình đồng ý dùng chat trên nền tảng')


def seed_current_proposal(rt, cid, listing_id='AB21'):
    proposal = rt.tools.set_proposal(
        cid, listing_id, '2026-12-05T10:00:00+07:00', 'Quán cà phê A', 'proposal-source'
    )
    rt.graph.update_state(rt.config(cid), {
        'pending_proposal': proposal,
        'pending_confirmations': {},
        'lead_stage': 'viewing_proposed',
    })
    return proposal


@pytest.mark.parametrize('text,expected', [
    ('Mình không đồng ý kết nối', 'refused'),
    ('Mình chưa đồng ý mở chat', 'pending'),
    ('Mình đồng ý trao đổi trực tiếp, không qua môi giới', 'unclear'),
])
def test_channel_consent_is_action_specific_and_negation_aware(tmp_path, text, expected):
    rt = make_runtime(tmp_path)
    cid = 'consent-' + str(abs(hash(text)))
    select_listing(rt, cid)
    invoke(rt, cid, 'buyer-consent', 'buyer', 'Mình đồng ý dùng chat trên nền tảng')

    state = invoke(rt, cid, 'seller-reply', 'seller', text)

    assert state['channel_consents']['seller']['status'] == expected
    assert state['channel_consents']['seller']['source_message_id'] == 'seller-reply'
    assert not state.get('channel_id')
    assert rt.storage.count('bridges') == 0
    if 'môi giới' in text:
        assert state['channel_preferences']['seller']['status'] == 'negative'


def test_channel_consent_does_not_confuse_phone_refusal_or_ambiguous_ack(tmp_path):
    rt = make_runtime(tmp_path)
    cid = 'consent-ambiguous'
    select_listing(rt, cid)
    state = invoke(rt, cid, 'ambiguous', 'buyer', 'Chat trực tiếp cũng được')
    assert state['channel_consents'].get('buyer', {}).get('status') != 'granted'
    assert not state.get('channel_id')
    consent_request = next(item for item in rt.storage.coordination_tasks(cid, task_type='chat_consent')
                           if item['target_participant'] == 'buyer')
    assert consent_request['status'] == 'pending'

    state = invoke(rt, cid, 'explicit-chat-no-phone', 'buyer', 'Mình đồng ý mở chat trên nền tảng, không chia sẻ số điện thoại')
    assert state['channel_consents']['buyer']['status'] == 'granted'
    assert state['facts']['personal_contact_consent']['value'] is False
    assert state['channel_consents']['buyer']['source_message_id'] == 'explicit-chat-no-phone'


def test_seller_cannot_grant_buyer_personal_contact_consent(tmp_path):
    class UntrustedSignalDouble(DeterministicConversationDouble):
        def extract(self, context):
            result = super().extract(context)
            message = context['current_message']
            if message['sender'] == 'seller' and 'số điện thoại' in message['text'].lower():
                result['personal_contact'] = {
                    'status': 'affirmative', 'object_scope': 'personal_contact',
                    'source_message_id': message['message_id'], 'evidence_text': message['text'],
                }
            return result

    rt = Runtime(Storage(str(tmp_path / 'seller-phone.db')), model=UntrustedSignalDouble())
    state = invoke(rt, 'seller-phone', 'seller-asks-phone', 'seller', 'Mình cần số điện thoại người mua là được')

    assert state['facts']['personal_contact_consent']['value'] is False
    assert state['facts']['personal_contact_consent']['status'] == 'not_granted'


def test_seller_refusal_after_buyer_grant_never_creates_bridge(tmp_path):
    rt = make_runtime(tmp_path)
    cid = 'seller-refused'
    select_listing(rt, cid)
    invoke(rt, cid, 'buyer-consent', 'buyer', 'Mình đồng ý dùng chat trên nền tảng')
    state = invoke(rt, cid, 'seller-refusal', 'seller', 'Mình không đồng ý kết nối')

    assert state['channel_consents']['seller']['status'] == 'refused'
    assert state['channel_consents']['seller']['source_message_id'] == 'seller-refusal'
    assert state.get('channel_id') is None
    assert rt.storage.count('bridges') == 0


def test_negated_seller_confirmation_does_not_confirm_or_book(tmp_path):
    rt = make_runtime(tmp_path)
    cid = 'seller-confirm-refusal'
    select_listing(rt, cid)
    connected = grant_buyer_and_seller(rt, cid)
    proposal = seed_current_proposal(rt, cid)
    buyer = invoke(rt, cid, 'buyer-confirm', 'buyer', 'Mình xác nhận lịch')
    assert buyer['pending_confirmations']['buyer']['status'] == 'confirmed'

    seller = invoke(rt, cid, 'seller-refuses', 'seller', 'Mình không xác nhận lịch này', connected['channel_id'])

    assert seller['pending_proposal']['status'] == 'pending'
    assert seller['pending_confirmations']['seller']['status'] == 'refused'
    assert seller['pending_confirmations']['seller']['proposal_id'] == proposal['proposal_id']
    assert seller['pending_confirmations']['seller']['source_message_id'] == 'seller-refuses'
    assert seller.get('booking_id') is None
    assert rt.storage.count('bookings') == 0


def test_unclear_confirmation_does_not_create_confirmation_or_booking(tmp_path):
    rt = make_runtime(tmp_path)
    cid = 'unclear-confirm'
    select_listing(rt, cid)
    grant_buyer_and_seller(rt, cid)
    seed_current_proposal(rt, cid)

    state = invoke(rt, cid, 'unclear', 'seller', 'Lịch này có thể đổi không?')

    assert state['pending_confirmations']['seller']['status'] == 'unclear'
    assert state['pending_confirmations']['seller']['source_message_id'] == 'unclear'
    assert state['pending_proposal']['status'] == 'pending'
    assert state.get('booking_id') is None
    assert rt.storage.count('bookings') == 0


def test_affirmative_confirmation_books_only_current_proposal(tmp_path):
    rt = make_runtime(tmp_path)
    cid = 'confirm-current'
    select_listing(rt, cid)
    grant_buyer_and_seller(rt, cid)
    proposal = seed_current_proposal(rt, cid)
    invoke(rt, cid, 'buyer-confirm', 'buyer', 'Mình xác nhận lịch')

    state = invoke(rt, cid, 'seller-confirm', 'seller', 'Mình xác nhận lịch')

    assert state['lead_stage'] == 'booked'
    assert state['booking_id']
    booking = rt.storage.conn.execute('SELECT * FROM bookings WHERE booking_id=?', (state['booking_id'],)).fetchone()
    assert booking['listing_id'] == proposal['listing_id']
    assert booking['time'] == proposal['time']


def test_confirmation_with_changed_time_updates_proposal_and_requires_new_acks(tmp_path):
    rt = make_runtime(tmp_path)
    cid = 'changed-confirmation'
    select_listing(rt, cid)
    grant_buyer_and_seller(rt, cid)
    original = seed_current_proposal(rt, cid)
    invoke(rt, cid, 'buyer-confirms-old', 'buyer', 'Mình xác nhận lịch')

    state = invoke(rt, cid, 'seller-changes-time', 'seller', 'Mình đồng ý lịch nhưng đổi sang 11 giờ')

    assert state['pending_proposal']['time'] == '2026-12-05T11:00:00+07:00'
    assert state['pending_proposal']['proposal_id'] != original['proposal_id']
    assert state['pending_proposal']['status'] == 'pending'
    assert all(x['status'] != 'confirmed' for x in state['pending_confirmations'].values())
    assert not rt.storage.conn.execute('SELECT 1 FROM confirmations WHERE conversation_id=?', (cid,)).fetchone()
    assert state.get('booking_id') is None
    assert rt.storage.count('bookings') == 0


def test_selection_prefers_unique_listing_name_and_rejects_negative_or_conflicting_order(tmp_path):
    rt = make_runtime(tmp_path)
    cid = 'selection-order'
    search = invoke(rt, cid, 'search', 'buyer', 'Tìm Honda tối đa 26tr ở HCM')
    assert [x['listing_id'] for x in search['last_search_results']] == ['VISION20', 'LEAD19']

    selected = invoke(rt, cid, 'select-lead', 'buyer', 'Mình chọn Lead 2019')
    assert selected['active_listing']['listing_id'] == 'LEAD19'
    assert selected['active_listing']['source_message_id'] == 'select-lead'

    conflicted = invoke(rt, cid, 'conflicting-order', 'buyer', 'Mình chọn Lead 2019, chiếc đầu tiên')
    assert conflicted['active_listing']['listing_id'] == 'LEAD19'
    assert conflicted['active_listing']['source_message_id'] == 'select-lead'
    assert conflicted['open_questions']

    rejected = invoke(rt, cid, 'reject-first', 'buyer', 'Mình không chọn chiếc đầu')
    assert rejected['active_listing']['listing_id'] == 'LEAD19'
    assert rejected['active_listing']['source_message_id'] == 'select-lead'
    assert not any(e['event_type'] == 'TOOL_CALL' and e['payload'].get('tool') == 'get_listing_detail'
                   and e['payload'].get('args', {}).get('listing_id') == 'VISION20'
                   for e in rt.storage.events(cid))


def test_switch_listing_detaches_old_channel_and_requires_new_context_consent(tmp_path):
    rt = make_runtime(tmp_path)
    cid = 'switch-context'
    select_listing(rt, cid)
    connected = grant_buyer_and_seller(rt, cid)
    old_channel = connected['channel_id']
    seed_current_proposal(rt, cid)
    invoke(rt, cid, 'old-buyer-confirm', 'buyer', 'Mình xác nhận lịch')

    state = invoke(rt, cid, 'switch-to-janus', 'buyer', 'Mình đổi sang Janus 2022', old_channel)
    assert state['active_listing']['listing_id'] == 'JANUS22'
    assert state['participants']['seller'] == 'seller-3'
    assert state['channel_id'] is None
    assert state['last_audience'] == 'buyer'
    assert state['channel_consents'] == {}
    assert state['pending_proposal'] is None
    assert state['pending_confirmations'] == {}
    assert rt.tools.current_proposal(cid)['status'] == 'invalidated'
    assert rt.storage.count('bridges') == 1

    # A stale message sent through the retired Air Blade channel cannot consent for Janus.
    state = invoke(rt, cid, 'stale-consent', 'seller', 'Mình đồng ý dùng chat trên nền tảng', old_channel)
    assert state['channel_consents'].get('seller', {}).get('status') != 'granted'
    assert state['channel_id'] is None
    with pytest.raises(ValueError, match='listing mismatch'):
        rt.tools.book_appointment(old_channel, '2026-12-05T11:00:00+07:00', 'Quán cà phê A', cid, 'JANUS22')

    state = invoke(rt, cid, 'janus-buyer-consent', 'buyer', 'Mình đồng ý dùng chat trên nền tảng')
    assert state['channel_id'] is None
    state = invoke(rt, cid, 'janus-seller-consent', 'seller', 'Mình đồng ý dùng chat trên nền tảng')
    assert state['channel_id'] != old_channel
    bridge = rt.storage.conn.execute('SELECT * FROM bridges WHERE channel_id=?', (state['channel_id'],)).fetchone()
    assert bridge['listing_id'] == 'JANUS22'
    assert bridge['seller_id'] == 'seller-3'
    assert rt.storage.count('bridges') == 2
    assert rt.tools.existing_bridge(cid, 'AB21')['channel_id'] == old_channel

    # Re-selecting an identical context keeps its bridge and does not create another.
    same = invoke(rt, cid, 'reselect-janus', 'buyer', 'Mình chọn Janus 2022')
    assert same['channel_id'] == bridge['channel_id']
    assert same['participants']['seller'] == 'seller-3'
    assert rt.storage.count('bridges') == 2


def test_switching_listing_preserves_an_already_created_booking(tmp_path):
    rt = make_runtime(tmp_path)
    cid = 'preserve-booking'
    select_listing(rt, cid)
    grant_buyer_and_seller(rt, cid)
    proposal = seed_current_proposal(rt, cid)
    invoke(rt, cid, 'buyer-confirm', 'buyer', 'Mình xác nhận lịch')
    booked = invoke(rt, cid, 'seller-confirm', 'seller', 'Mình xác nhận lịch')
    old_booking_id = booked['booking_id']

    switched = invoke(rt, cid, 'switch-after-booking', 'buyer', 'Mình đổi sang Janus 2022', booked['channel_id'])

    assert switched.get('booking_id') is None
    assert switched['historical_bookings'] == [{'booking_id': old_booking_id, 'listing_id': 'AB21'}]
    row = rt.storage.conn.execute('SELECT status,listing_id FROM bookings WHERE booking_id=?', (old_booking_id,)).fetchone()
    assert row['status'] == 'confirmed' and row['listing_id'] == proposal['listing_id']
    assert rt.tools.current_proposal(cid)['status'] == 'booked'
    assert rt.tools.existing_bridge(cid, 'AB21')['channel_id'] == booked['channel_id']


def test_confirmation_with_changed_place_requires_fresh_confirmation(tmp_path):
    rt = make_runtime(tmp_path)
    cid = 'changed-place'
    select_listing(rt, cid)
    grant_buyer_and_seller(rt, cid)
    seed_current_proposal(rt, cid)
    invoke(rt, cid, 'buyer-confirm', 'buyer', 'Mình xác nhận lịch')

    state = invoke(rt, cid, 'seller-changes-place', 'seller', 'Mình đồng ý lịch nhưng đổi địa điểm sang Quán cà phê B')

    assert state['pending_proposal']['place'] == 'Quán cà phê B'
    assert state['pending_proposal']['status'] == 'pending'
    assert not rt.storage.conn.execute('SELECT 1 FROM confirmations WHERE conversation_id=?', (cid,)).fetchone()
    assert state.get('booking_id') is None


def test_legacy_consent_database_is_archived_without_guessing_scope(tmp_path):
    import sqlite3

    path = str(tmp_path / 'legacy.sqlite')
    conn = sqlite3.connect(path)
    conn.executescript('''
        CREATE TABLE consents(conversation_id TEXT NOT NULL,participant TEXT NOT NULL,status TEXT NOT NULL,source_message_id TEXT NOT NULL,updated_at TEXT DEFAULT CURRENT_TIMESTAMP,PRIMARY KEY(conversation_id,participant));
        CREATE TABLE bridges(channel_id TEXT PRIMARY KEY,conversation_id TEXT NOT NULL,buyer_id TEXT NOT NULL,seller_id TEXT NOT NULL,listing_id TEXT NOT NULL,idem_key TEXT UNIQUE NOT NULL);
        INSERT INTO bridges VALUES('old-ch','legacy','buyer-legacy','seller-3','JANUS22','old-key');
        INSERT INTO consents(conversation_id,participant,status,source_message_id) VALUES('legacy','buyer','granted','old-buyer-consent');
        INSERT INTO consents(conversation_id,participant,status,source_message_id) VALUES('orphan','buyer','granted','orphan-consent');
    ''')
    conn.close()

    store = Storage(path)

    assert store.conn.execute('SELECT 1 FROM consents WHERE conversation_id=?', ('legacy',)).fetchone() is None
    assert store.conn.execute('SELECT 1 FROM consents WHERE conversation_id=?', ('orphan',)).fetchone() is None
    archived = store.conn.execute('SELECT 1 FROM consents_legacy WHERE conversation_id=?', ('orphan',)).fetchone()
    assert archived
    archived_with_bridge = store.conn.execute('SELECT 1 FROM consents_legacy WHERE conversation_id=?', ('legacy',)).fetchone()
    assert archived_with_bridge
    assert store.conn.execute('SELECT 1 FROM bridges WHERE channel_id=?', ('old-ch',)).fetchone()


def test_checkpoint_detaches_legacy_channel_when_scoped_consent_is_missing(tmp_path):
    rt = make_runtime(tmp_path)
    cid = 'legacy-channel'
    select_listing(rt, cid)
    connected = grant_buyer_and_seller(rt, cid)
    rt.storage.conn.execute('DELETE FROM consents WHERE conversation_id=?', (cid,))

    state = rt.get_state(cid)

    assert state['channel_id'] is None
    assert state['previous_channels'][0]['channel_id'] == connected['channel_id']
    assert rt.tools.bridge(connected['channel_id'])['listing_id'] == 'AB21'
    assert rt.storage.count('bridges') == 1

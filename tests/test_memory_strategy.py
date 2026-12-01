from datetime import datetime, timezone

from tests.doubles import DeterministicConversationDouble
from marketplace.graph import Runtime
from marketplace.storage import Storage
from marketplace.ui import visible_messages


class CountingSummaryDouble(DeterministicConversationDouble):
    def __init__(self):
        super().__init__()
        self.summary_calls = 0

    def compact_summary(self, previous, messages, state):
        self.summary_calls += 1
        return super().compact_summary(previous, messages, state)


class CapturingContextDouble(CountingSummaryDouble):
    def extract(self, context):
        self.extraction_context = context
        return super().extract(context)

    def __call__(self, state):
        self.action_context = state['_model_context']
        return {'reply': 'Đã ghi nhận.', 'action': 'respond', 'reason': 'Context test', 'evidence': [state['input']['message_id']]}


class FailOnceSummaryDouble(CountingSummaryDouble):
    def compact_summary(self, previous, messages, state):
        self.summary_calls += 1
        if self.summary_calls == 1:
            raise RuntimeError('transient summary failure')
        return super(CountingSummaryDouble, self).compact_summary(previous, messages, state)


def _send(runtime, cid, message_id, sender, text, channel_id=None):
    return runtime.invoke({
        'conversation_id': cid,
        'message_id': message_id,
        'sender': sender,
        'text': text,
        'channel_id': channel_id,
        'timestamp': datetime(2026, 11, 1, tzinfo=timezone.utc).isoformat(),
    })


def test_two_summary_compactions_keep_current_memory_raw_history_and_restart(tmp_path, monkeypatch):
    monkeypatch.setenv('MEMORY_RECENT_WINDOW', '4')
    path = str(tmp_path / 'memory.db')
    cid = 'memory-two-compactions'
    double = CountingSummaryDouble()
    runtime = Runtime(Storage(path), model=double, clock=lambda: datetime(2026, 11, 1, tzinfo=timezone.utc))

    state = _send(runtime, cid, 'budget-start', 'buyer', 'Mình tìm Honda ở HCM, ngân sách tối đa 26 triệu.')
    state = _send(runtime, cid, 'budget-revised', 'buyer', 'Mình nâng ngân sách tối đa lên 28 triệu.')
    state = _send(runtime, cid, 'listing-choice', 'buyer', 'Mình chọn Lead đời 2019.')
    state = _send(runtime, cid, 'buyer-chat-grant', 'buyer', 'Mình đồng ý dùng chat trên nền tảng.')
    state = _send(runtime, cid, 'seller-chat-grant', 'seller', 'Mình đồng ý dùng chat trên nền tảng.')
    channel_id = state['channel_id']
    state = _send(runtime, cid, 'proposal-current', 'buyer', 'Mình đề xuất lịch xem xe ngày 5 tháng 12 năm 2026 lúc 10 giờ tại Quán cà phê A.', channel_id)
    state = _send(runtime, cid, 'latest-refusal', 'buyer', 'Mình không xác nhận lịch này.', channel_id)

    assert double.summary_calls >= 2
    assert state['constraints']['buyer_budget_vnd'] == 28_000_000
    assert state['facts']['buyer_budget_cap']['value'] == 28_000_000
    assert state['facts']['buyer_budget_cap']['source_message_id'] == 'budget-revised'
    assert state['channel_consents']['buyer']['status'] == 'granted'
    assert state['pending_confirmations']['buyer']['status'] == 'refused'
    assert state['active_listing']['listing_id'] == 'LEAD19'
    assert state['pending_proposal']['listing_id'] == 'LEAD19'
    assert state['pending_proposal']['proposal_id']
    assert all(message['message_id'] != 'budget-start' for message in state['recent_messages'])
    assert runtime.storage.message_by_id(cid, 'budget-start')['text'].endswith('26 triệu.')
    assert runtime.storage.count('events') > len(state['recent_messages'])
    summary_before_restart = state['summary']
    runtime.close()

    restarted = Runtime(Storage(path), model=CountingSummaryDouble(), clock=lambda: datetime(2026, 11, 1, tzinfo=timezone.utc))
    resumed = restarted.get_state(cid)
    context = restarted.build_model_context(resumed)
    assert resumed['summary'] == summary_before_restart
    assert context['structured_memory']['constraints']['buyer_budget_vnd'] == 28_000_000
    assert context['structured_memory']['facts']['buyer_budget_cap']['source_message_id'] == 'budget-revised'
    assert context['structured_memory']['pending_confirmations']['buyer']['status'] == 'refused'
    assert context['structured_memory']['active_listing']['listing_id'] == 'LEAD19'
    assert context['structured_memory']['pending_proposal']['listing_id'] == 'LEAD19'
    assert context['rolling_summary'] == summary_before_restart
    assert context['recent_conversation']
    assert context['source_evidence']
    assert restarted.storage.message_by_id(cid, 'budget-start')['message_id'] == 'budget-start'
    assert restarted.storage.message_by_id(cid, 'latest-refusal')['message_id'] == 'latest-refusal'
    event_types = {row['event_type'] for row in restarted.storage.events(cid)}
    assert {'USER_MESSAGE', 'AGENT_ACTION', 'TOOL_CALL', 'TOOL_RESULT', 'STATE_UPDATE'} <= event_types
    assert restarted.storage.message_by_id(cid, 'agent-1')['text']
    restarted.close()


def test_extraction_and_action_share_one_bounded_context_builder(tmp_path):
    model = CapturingContextDouble()
    runtime = Runtime(Storage(str(tmp_path / 'shared-context.db')), model=model)
    state = _send(runtime, 'shared-context', 'context-turn', 'buyer', 'Mình nâng ngân sách tối đa lên 28 triệu.')

    assert model.extraction_context['current_message']['message_id'] == 'context-turn'
    assert model.action_context['current_message']['message_id'] == 'context-turn'
    assert model.extraction_context['trusted_actor']['role'] == 'buyer'
    assert model.action_context['structured_memory']['constraints']['buyer_budget_vnd'] == 28_000_000
    assert model.action_context['recent_conversation'] == model.extraction_context['recent_conversation']
    assert all(item.get('message_id') != 'context-turn' for item in model.action_context['recent_conversation'])
    assert 'event_history' not in model.action_context
    runtime.close()


def test_summary_failure_keeps_recent_history_and_retries_next_turn(tmp_path, monkeypatch):
    monkeypatch.setenv('MEMORY_RECENT_WINDOW', '4')
    model = FailOnceSummaryDouble()
    runtime = Runtime(Storage(str(tmp_path / 'summary-retry.db')), model=model)
    cid = 'summary-retry'
    for index in range(3):
        state = _send(runtime, cid, f'first-{index}', 'buyer', f'Mình đang trao đổi thêm, lượt {index}.')

    assert state['summary_status'] == 'failed'
    assert state['summary'] == ''
    assert state['summary_error'].startswith('RuntimeError:')
    assert len(state['recent_messages']) > 4
    assert any(row['event_type'] == 'MODEL_ERROR' and row['payload'].get('stage') == 'summary'
               and row['payload'].get('kind') == 'RuntimeError'
               for row in runtime.storage.events(cid))

    state = _send(runtime, cid, 'retry-turn', 'buyer', 'Mình vẫn đang xem xe.')
    assert model.summary_calls == 2
    assert state['summary_status'] == 'ready'
    assert state['summary_error'] is None
    assert len(state['recent_messages']) <= 4
    assert runtime.storage.message_by_id(cid, 'first-0')
    runtime.close()


def test_material_state_change_refreshes_summary_against_durable_booking(tmp_path):
    class ReconciledSummaryModel:
        def __init__(self):
            self.calls = []

        def compact_summary(self, previous, messages, state):
            self.calls.append({'previous': previous, 'messages': messages, 'state': state})
            booking = state['current_booking']
            return f"Current state: {state['lead_stage']}; booking {booking['booking_id']} at {booking['time']}."

    model = ReconciledSummaryModel()
    runtime = Runtime(Storage(str(tmp_path / 'summary-booking-refresh.db')), model=model)
    cid = 'summary-booking-refresh'
    runtime.storage.conn.execute(
        "INSERT INTO bookings (booking_id,channel_id,conversation_id,listing_id,time,place,idem_key,status) VALUES(?,?,?,?,?,?,?,?)",
        ('bk-summary', 'ch-summary', cid, 'AB21', '2026-12-10T10:00:00+07:00', 'Quán cà phê A', 'idem-summary', 'confirmed'),
    )
    state = runtime._initial(cid)
    state.update({
        'input': {'conversation_id': cid, 'message_id': 'buyer-confirmed', 'sender': 'buyer',
                  'text': 'Mình xác nhận lịch xem.', 'timestamp': '2026-12-09T10:00:00+07:00',
                  'audience': 'assistant', 'channel_id': 'ch-summary'},
        'last_response': 'Lịch xem đã được đặt. Mã lịch: bk-summary',
        'last_action': {'type': 'book_appointment', 'reason': 'Both confirmed'},
        'lead_stage': 'booked', 'active_listing': {'listing_id': 'AB21'},
        'booking_id': 'bk-summary', 'booking_status': 'confirmed',
        'summary': 'Earlier compacted state says the viewing is still awaiting confirmation.',
        'summary_state_basis': {'lead_stage': 'viewing_awaiting_confirmation', 'booking_status': 'pending'},
        'summary_included_message_ids': ['older-message'],
        'recent_messages': [{'conversation_id': cid, 'message_id': 'buyer-confirmed', 'sender': 'buyer',
                             'text': 'Mình xác nhận lịch xem.', 'timestamp': '2026-12-09T10:00:00+07:00'}],
        'turn': 7, 'state_version': 7,
    })

    finalized = runtime.finalize(state)

    assert len(model.calls) == 1
    assert model.calls[0]['state']['lead_stage'] == 'booked'
    assert model.calls[0]['state']['current_booking']['booking_id'] == 'bk-summary'
    assert finalized['summary'] == 'Current state: booked; booking bk-summary at 2026-12-10T10:00:00+07:00.'
    assert finalized['summary_state_basis']['current_booking']['status'] == 'confirmed'
    assert 'buyer-confirmed' in finalized['summary_included_message_ids']
    runtime.close()


def test_default_twenty_message_window_keeps_full_private_and_shared_history_after_restart(tmp_path, monkeypatch):
    monkeypatch.setenv('MEMORY_RECENT_WINDOW', '20')
    path = str(tmp_path / 'full-history.db')
    cid = 'full-history-after-compaction'
    model = CountingSummaryDouble()
    runtime = Runtime(Storage(path), model=model, clock=lambda: datetime(2026, 11, 1, tzinfo=timezone.utc))

    for index in range(10):
        role = 'buyer' if index % 2 == 0 else 'seller'
        state = _send(runtime, cid, f'private-{index}', role, f'Tin nhắn riêng lượt {index}.')
    assert model.summary_calls == 0
    assert len(state['recent_messages']) == 20

    state = _send(runtime, cid, 'private-10', 'buyer', 'Tin nhắn riêng lượt 10.')
    assert model.summary_calls == 1
    assert len(state['recent_messages']) == 10
    assert state['summary_status'] == 'ready'
    persisted = runtime.storage.get_conversation_history(cid)
    assert len(persisted) == 22
    assert persisted[0]['message_id'] == 'private-0'
    assert any(message['message_id'] == 'agent-1' for message in persisted)

    _send(runtime, cid, 'private-11', 'seller', 'Tin nhắn riêng lượt 11.')
    _send(runtime, cid, 'private-12', 'buyer', 'Tin nhắn riêng lượt 12.')
    runtime.storage.event(cid, 'USER_MESSAGE', {'conversation_id': cid, 'message_id': 'shared-after-bridge',
        'sender': 'seller', 'text': 'Tin nhắn trong kênh chung.', 'timestamp': '2026-11-01T00:01:00+00:00',
        'audience': 'shared_channel', 'channel_id': 'channel-after-bridge'})

    full_history = runtime.storage.get_conversation_history(cid)
    assert len(full_history) == 27
    assert 'private-0' not in {message['message_id'] for message in state['recent_messages']}
    buyer_lane = visible_messages(full_history, 'buyer')
    seller_lane = visible_messages(full_history, 'seller')
    buyer_ids = {message['message_id'] for message in buyer_lane}
    seller_ids = {message['message_id'] for message in seller_lane}
    assert 'shared-after-bridge' in buyer_ids and 'shared-after-bridge' in seller_ids
    assert 'private-1' not in buyer_ids and 'private-0' not in seller_ids
    assert 'private-0' in {message['message_id'] for message in full_history}
    assert len({message['message_id'] for message in full_history}) == len(full_history)
    summary = state['summary']
    runtime.close()

    reopened = Runtime(Storage(path), model=CountingSummaryDouble(),
                       clock=lambda: datetime(2026, 11, 1, tzinfo=timezone.utc))
    resumed = reopened.get_state(cid)
    after_restart = reopened.storage.get_conversation_history(cid)
    assert resumed['summary'] == summary
    assert len(after_restart) == 27
    assert [item['message_id'] for item in after_restart] == [item['message_id'] for item in full_history]
    assert 'private-0' not in {message['message_id'] for message in visible_messages(after_restart, 'seller')}
    assert 'shared-after-bridge' in {message['message_id'] for message in visible_messages(after_restart, 'buyer')}
    reopened.close()

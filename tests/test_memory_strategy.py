from datetime import datetime, timezone

from tests.doubles import DeterministicConversationDouble
from marketplace.graph import Runtime
from marketplace.storage import Storage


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

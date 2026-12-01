from marketplace.storage import Storage
from marketplace.ui import visible_messages
from marketplace.graph import Runtime
from tests.doubles import DeterministicConversationDouble


def test_persisted_history_merges_outbox_deduplicates_and_filters_internal_events(tmp_path):
    storage = Storage(str(tmp_path / 'conversation-history.db'))
    cid = 'history-visibility'
    buyer = {'conversation_id': cid, 'message_id': 'buyer-private', 'sender': 'buyer',
             'text': 'Mình hỏi riêng trợ lý.', 'timestamp': '2026-11-01T10:00:00+07:00',
             'audience': 'assistant', 'channel_id': None}
    seller = {'conversation_id': cid, 'message_id': 'seller-private', 'sender': 'seller',
              'text': 'Mình cũng hỏi riêng trợ lý.', 'timestamp': '2026-11-01T10:01:00+07:00',
              'audience': 'assistant', 'channel_id': None}
    reply = {'conversation_id': cid, 'message_id': 'reply-buyer', 'sender': 'agent',
             'text': 'Mình đã ghi nhận.', 'timestamp': '2026-11-01T10:00:01+07:00',
             'audience': 'buyer', 'channel_id': None}
    shared = {'conversation_id': cid, 'message_id': 'shared-message', 'sender': 'seller',
              'text': 'Tin nhắn trong kênh chung.', 'timestamp': '2026-11-01T10:02:00+07:00',
              'audience': 'shared_channel', 'channel_id': 'channel-1'}
    storage.event(cid, 'USER_MESSAGE', buyer)
    outbound = {'conversation_id': cid, 'message_id': 'coordination-1', 'sender': 'agent',
                'text': 'Câu hỏi đã được chuyển trong bản demo.', 'timestamp': '2026-11-01T10:00:02+07:00',
                'audience': 'seller', 'channel_id': None, 'source_message_id': 'buyer-private'}
    storage.save_coordination_task({
        'task_id': 'task-1', 'conversation_id': cid, 'task_type': 'verification', 'listing_id': 'LEAD19',
        'source_participant': 'buyer', 'target_participant': 'seller', 'source_message_id': 'buyer-private',
        'evidence_text': 'Mình hỏi riêng trợ lý.',
    }, outbound)
    storage.event(cid, 'AGENT_ACTION', outbound)  # event projection must not duplicate the outbox message
    storage.event(cid, 'AGENT_ACTION', reply)
    storage.event(cid, 'USER_MESSAGE', seller)
    storage.event(cid, 'TOOL_RESULT', {'message_id': 'internal-debug', 'text': 'Không hiển thị trong chat.'})
    storage.event(cid, 'USER_MESSAGE', shared)

    history = storage.get_conversation_history(cid)
    ids = [message['message_id'] for message in history]
    assert ids.count('coordination-1') == 1
    assert 'internal-debug' not in ids
    assert ids.index('buyer-private') < ids.index('coordination-1') < ids.index('reply-buyer')

    buyer_ids = {message['message_id'] for message in visible_messages(history, 'buyer')}
    seller_ids = {message['message_id'] for message in visible_messages(history, 'seller')}
    assert {'buyer-private', 'reply-buyer', 'shared-message'} <= buyer_ids
    assert {'coordination-1', 'seller-private', 'shared-message'} <= seller_ids
    assert 'seller-private' not in buyer_ids
    assert 'buyer-private' not in seller_ids
    storage.close()


def test_unbridged_input_cannot_promote_a_private_message_to_shared(tmp_path):
    runtime = Runtime(Storage(str(tmp_path / 'audience-guard.db')), model=DeterministicConversationDouble())
    state = runtime.invoke({'conversation_id': 'audience-guard', 'message_id': 'spoofed-shared',
        'sender': 'buyer', 'text': 'Mình nhắn riêng.', 'audience': 'shared_channel', 'channel_id': 'forged-channel'})
    stored = runtime.storage.message_by_id('audience-guard', 'spoofed-shared')
    assert stored['audience'] == 'assistant'
    assert 'spoofed-shared' in {item['message_id'] for item in visible_messages(
        runtime.storage.get_conversation_history('audience-guard'), 'buyer')}
    assert 'spoofed-shared' not in {item['message_id'] for item in visible_messages(
        runtime.storage.get_conversation_history('audience-guard'), 'seller')}
    runtime.close()

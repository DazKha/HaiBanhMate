from concurrent.futures import ThreadPoolExecutor
import sqlite3
from threading import Barrier, BrokenBarrierError

from marketplace.graph import Runtime
from marketplace.storage import Storage
from tests.doubles import DeterministicConversationDouble


def test_concurrent_semantic_updates_do_not_fail_after_read_before_write(tmp_path):
    barrier = Barrier(2)

    class InterleavedRuntime(Runtime):
        def _resolve_semantic_listing(self, state, reference):
            result = super()._resolve_semantic_listing(state, reference)
            try:
                barrier.wait(timeout=0.4)
            except BrokenBarrierError:
                pass
            return result

    path = str(tmp_path / 'shared.sqlite3')
    runtimes = [InterleavedRuntime(Storage(path), model=DeterministicConversationDouble()) for _ in range(2)]
    try:
        def send(index):
            return runtimes[index].invoke({
                'conversation_id': f'parallel-{index}', 'message_id': f'select-{index}',
                'sender': 'buyer', 'text': 'Mình chọn Air Blade 2021',
            })

        with ThreadPoolExecutor(max_workers=2) as pool:
            states = list(pool.map(send, range(2)))

        assert [state['semantic_status'] for state in states] == ['applied', 'applied']
        assert [state['active_listing']['listing_id'] for state in states] == ['AB21', 'AB21']
        for runtime in runtimes:
            assert not [event for event in runtime.storage.events('parallel-0') + runtime.storage.events('parallel-1')
                        if event['event_type'] == 'STORAGE_ERROR']
    finally:
        for runtime in runtimes:
            runtime.close()


def test_storage_error_is_not_reported_as_model_failure_and_keeps_raw_input(tmp_path):
    runtime = Runtime(Storage(str(tmp_path / 'failure.sqlite3')), model=DeterministicConversationDouble())
    def fail_write(*_args):
        raise sqlite3.OperationalError('database is locked')
    runtime._apply_semantic_update_mutating = fail_write
    state = runtime.invoke({'conversation_id': 'storage-failure', 'message_id': 'm1',
                            'sender': 'buyer', 'text': 'Mình chọn Air Blade 2021'})
    assert state['semantic_status'] == 'storage_failed'
    assert state['model_error'] is None
    assert state['storage_error']
    assert 'chưa lưu được thay đổi' in state['last_response']
    assert runtime.storage.message_by_id('storage-failure', 'm1')['text'] == 'Mình chọn Air Blade 2021'
    assert any(event['event_type'] == 'STORAGE_ERROR' for event in runtime.storage.events('storage-failure'))
    runtime.close()

from marketplace.graph import Runtime
from marketplace.storage import Storage
from tests.doubles import empty_semantic_update


class CandidateModel:
    def compact_summary(self, previous, messages, state):
        return previous + ' older context retained'

    def extract(self, context):
        message = context['current_message']
        mid = message['message_id']
        update = empty_semantic_update()
        if mid == 'budget':
            update['constraint_updates'] = [{'field': 'buyer_budget_hard_cap_vnd', 'operation': 'set',
                                              'value': 26_000_000, 'source_message_id': mid,
                                              'evidence_text': message['text']}]
        elif mid in {'proposal', 'new-amount'}:
            amount = 31_000_000 if mid == 'new-amount' else 30_000_000
            quote = '31 triệu' if mid == 'new-amount' else '30 triệu'
            update['listing_reference'] = {'kind': 'explicit_id', 'listing_id': 'AB21',
                                            'source_message_id': mid, 'evidence_text': 'AB21'}
            update['price_mentions'] = [{'kind': 'unknown', 'amount_vnd': amount,
                                         'listing_id': 'AB21', 'source_message_id': mid,
                                         'evidence_text': quote}]
            update['offer_instruction'] = {'status': 'confirm_relay', 'amount_vnd': amount,
                                           'listing_id': 'AB21', 'source_message_id': mid,
                                           'evidence_text': message['text']}
        elif mid == 'change-listing':
            update['intents'] = ['select_listing']
            update['listing_reference'] = {'kind': 'explicit_id', 'listing_id': 'JANUS22',
                                            'source_message_id': mid, 'evidence_text': message['text']}
        elif mid in {'yes', 'no', 'conditional', 'unrelated-yes', 'wrong-id'}:
            candidate = context['structured_memory'].get('pending_offer_candidate') or {}
            if mid != 'unrelated-yes':
                update['offer_instruction'] = {
                    'status': 'withdrawn' if mid == 'no' else 'considering' if mid == 'conditional' else 'authorized',
                    'amount_vnd': 30_000_000, 'listing_id': 'AB21',
                    'candidate_id': 'wrong' if mid == 'wrong-id' else candidate.get('candidate_id'),
                    'question_message_id': candidate.get('question_message_id'),
                    'amount_source_message_id': 'proposal', 'source_message_id': mid,
                    'evidence_text': message['text'],
                }
        return update

    def __call__(self, state):
        return {'reply': 'Đã ghi nhận.', 'action': 'respond'}


def test_budget_cannot_be_recovered_as_offer_and_current_candidate_survives_restart(tmp_path, monkeypatch):
    monkeypatch.setenv('MEMORY_RECENT_WINDOW', '2')
    path = str(tmp_path / 'candidate.sqlite3')
    rt = Runtime(Storage(path), model=CandidateModel())
    rt.invoke({'conversation_id': 'c', 'message_id': 'budget', 'sender': 'buyer',
               'text': 'Ngân sách tối đa 26tr'})
    assert rt.get_state('c').get('pending_offer_candidate') is None
    state = rt.invoke({'conversation_id': 'c', 'message_id': 'proposal', 'sender': 'buyer',
                       'text': 'Bạn chuyển lời đề nghị 30 triệu cho người bán xe AB21 không?'})
    candidate = state['pending_offer_candidate']
    assert candidate['amount_vnd'] == 30_000_000
    assert candidate['listing_id'] == 'AB21'
    assert candidate['source_message_id'] == 'proposal'
    assert candidate['question_message_id'] == 'agent-2'
    assert state['summary_status'] == 'ready'
    assert rt.storage.count('offers') == 0
    rt.close()

    rt = Runtime(Storage(path), model=CandidateModel())
    assert rt.get_state('c')['pending_offer_candidate']['candidate_id'] == candidate['candidate_id']
    state = rt.invoke({'conversation_id': 'c', 'message_id': 'yes', 'sender': 'buyer', 'text': 'Ừ, nhắn giúp mình'})
    assert state['last_action']['type'] == 'relay_offer'
    assert rt.storage.latest_offer('c')['amount_vnd'] == 30_000_000
    assert state['constraints']['buyer_budget_vnd'] == 26_000_000
    rt.close()


def test_listing_and_amount_changes_supersede_candidate(tmp_path):
    for change, text in [('change-listing', 'Mình chọn xe JANUS22'),
                         ('new-amount', 'Đề nghị 31 triệu cho xe AB21 nhé')]:
        rt = Runtime(Storage(str(tmp_path / f'{change}.sqlite3')), model=CandidateModel())
        first = rt.invoke({'conversation_id': change, 'message_id': 'proposal', 'sender': 'buyer',
                           'text': 'Bạn chuyển lời đề nghị 30 triệu cho người bán xe AB21 không?'})
        old_id = first['pending_offer_candidate']['candidate_id']
        changed = rt.invoke({'conversation_id': change, 'message_id': change,
                             'sender': 'buyer', 'text': text})
        if change == 'change-listing':
            assert changed.get('pending_offer_candidate') is None
        else:
            assert changed['pending_offer_candidate']['candidate_id'] != old_id
            assert changed['pending_offer_candidate']['amount_vnd'] == 31_000_000
        assert rt.storage.count('offers') == 0
        rt.close()


def test_direct_offers_accept_distinct_natural_amount_expressions_from_structured_model(tmp_path):
    for name, amount_text in [('words', 'ba mươi triệu'), ('digits', '30.000.000 đồng')]:
        class DirectModel(CandidateModel):
            def extract(self, context):
                update = super().extract(context)
                message = context['current_message']
                if message['message_id'] == 'direct':
                    update['listing_reference'] = {'kind': 'explicit_id', 'listing_id': 'AB21',
                        'source_message_id': 'direct', 'evidence_text': 'AB21'}
                    update['price_mentions'] = [{'kind': 'unknown', 'amount_vnd': 30_000_000,
                        'listing_id': 'AB21', 'source_message_id': 'direct', 'evidence_text': amount_text}]
                    update['offer_instruction'] = {'status': 'authorized', 'amount_vnd': 30_000_000,
                        'listing_id': 'AB21', 'source_message_id': 'direct', 'evidence_text': message['text'],
                        'amount_source_message_id': 'direct'}
                return update

        rt = Runtime(Storage(str(tmp_path / f'{name}.sqlite3')), model=DirectModel())
        state = rt.invoke({'conversation_id': name, 'message_id': 'direct', 'sender': 'buyer',
                           'text': f'Nhắn người bán xe AB21: tôi trả {amount_text}'})
        assert state['last_action']['type'] == 'relay_offer'
        assert rt.storage.latest_offer(name)['amount_vnd'] == 30_000_000
        rt.close()

def test_negative_conditional_unrelated_and_wrong_candidate_do_not_relay(tmp_path):
    for answer, text in [('no', 'Không, đừng gửi'), ('conditional', 'Nếu người bán còn xe thì gửi'),
                         ('unrelated-yes', 'Có, tôi muốn xem giấy tờ'), ('wrong-id', 'Đúng rồi')]:
        rt = Runtime(Storage(str(tmp_path / f'{answer}.sqlite3')), model=CandidateModel())
        rt.invoke({'conversation_id': answer, 'message_id': 'proposal', 'sender': 'buyer',
                   'text': 'Bạn chuyển lời đề nghị 30 triệu cho người bán xe AB21 không?'})
        state = rt.invoke({'conversation_id': answer, 'message_id': answer, 'sender': 'buyer', 'text': text})
        assert rt.storage.count('offers') == 0
        assert state.get('offer_result') is None
        rt.close()

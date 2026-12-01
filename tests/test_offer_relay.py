from marketplace.graph import Runtime
from marketplace.storage import Storage
from marketplace.ui import visible_messages
from tests.doubles import empty_semantic_update


class OfferModel:
    def extract(self, context):
        message = context['current_message']
        update = empty_semantic_update()
        if message['message_id'] == 'offer':
            update['intents'] = ['price']
            update['price_mentions'] = [{'kind': 'unknown', 'amount_vnd': 30_000_000,
                                         'listing_id': 'AB21', 'source_message_id': 'offer',
                                         'evidence_text': '30tr'}]
            update['listing_reference'] = {
                'kind': 'model_year', 'listing_id': 'AB21', 'model_signal': 'Air Blade',
                'year_signal': 2021, 'source_message_id': 'offer', 'evidence_text': 'AB 2021',
            }
            update['offer_instruction'] = {
                'status': 'authorized', 'amount_vnd': 30_000_000,
                'listing_id': 'AB21', 'source_message_id': 'offer',
                'evidence_text': 'mình thương lượng 30tr cho AB 2021',
            }
        elif message['message_id'] == 'repeat':
            update['offer_instruction'] = {
                'status': 'relay_existing', 'source_message_id': 'repeat',
                'evidence_text': 'bạn chuyển lời cho mình',
            }
        return update

    def __call__(self, state):
        return {'reply': 'Bạn xác nhận lại muốn gửi 30 triệu hay mở chat?', 'action': 'respond'}


def test_explicit_buyer_offer_is_relayed_once_without_reconfirmation(tmp_path):
    rt = Runtime(Storage(str(tmp_path / 'offer.db')), model=OfferModel())
    first = rt.invoke({'conversation_id': 'demo-c1', 'message_id': 'offer', 'sender': 'buyer',
                       'text': 'mình thương lượng 30tr cho AB 2021'})
    assert first['constraints'].get('buyer_budget_vnd') is None
    assert first['active_listing']['listing_id'] == 'AB21'
    assert first['last_action']['type'] == 'relay_offer'
    assert 'đã chuyển' in first['last_response'].lower()
    seller = visible_messages(first, 'seller')
    assert any(m['sender'] == 'agent' and '30 triệu' in m['text'] and m['audience'] == 'seller' for m in seller)
    assert first.get('channel_id') is None
    assert rt.storage.count('offers') == 1

    rt.close()
    rt = Runtime(Storage(str(tmp_path / 'offer.db')), model=OfferModel())
    repeat = rt.invoke({'conversation_id': 'demo-c1', 'message_id': 'repeat', 'sender': 'buyer',
                        'text': 'bạn chuyển lời cho mình'})
    assert rt.storage.count('offers') == 1
    assert 'đã chuyển' in repeat['last_response'].lower()
    rt.close()


def test_mention_of_offer_without_authorization_does_not_relay(tmp_path):
    class ConsideringModel(OfferModel):
        def extract(self, context):
            update = super().extract(context)
            if update.get('offer_instruction'):
                update['offer_instruction']['status'] = 'considering'
            return update

    rt = Runtime(Storage(str(tmp_path / 'consider.db')), model=ConsideringModel())
    state = rt.invoke({'conversation_id': 'demo-c1', 'message_id': 'offer', 'sender': 'buyer',
                       'text': 'mình thương lượng 30tr cho AB 2021'})
    assert rt.storage.count('offers') == 0
    assert state.get('last_relayed_offer') is None


def test_offer_amount_must_be_supported_by_buyer_message(tmp_path):
    class InventedAmountModel(OfferModel):
        def extract(self, context):
            update = super().extract(context)
            update['offer_instruction']['amount_vnd'] = 31_000_000
            return update

    rt = Runtime(Storage(str(tmp_path / 'invented.db')), model=InventedAmountModel())
    state = rt.invoke({'conversation_id': 'demo-c1', 'message_id': 'offer', 'sender': 'buyer',
                       'text': 'mình thương lượng 30tr cho AB 2021'})
    assert rt.storage.count('offers') == 0
    assert state['open_questions']


def test_failed_local_relay_does_not_claim_delivery(tmp_path):
    rt = Runtime(Storage(str(tmp_path / 'failed.db')), model=OfferModel())
    rt.storage.relay_offer = lambda *args, **kwargs: (_ for _ in ()).throw(TimeoutError('local write timed out'))
    state = rt.invoke({'conversation_id': 'demo-c1', 'message_id': 'offer', 'sender': 'buyer',
                       'text': 'mình thương lượng 30tr cho AB 2021'})
    assert rt.storage.count('offers') == 0
    assert state['offer_result']['status'] == 'failed'
    assert 'chưa chuyển' in state['last_response'].lower()
    assert not any(m.get('audience') == 'seller' for m in state.get('offer_messages', []))


def test_existing_thread_can_relay_prior_buyer_offer_on_clear_followup(tmp_path):
    class LegacyModel(OfferModel):
        def extract(self, context):
            update = empty_semantic_update()
            message = context['current_message']
            if message['message_id'] == 'prior':
                update['listing_reference'] = {'kind': 'model', 'listing_id': 'AB21',
                    'model_signal': 'Air Blade', 'source_message_id': 'prior', 'evidence_text': 'AB'}
                update['price_mentions'] = [{'kind': 'unknown', 'amount_vnd': 30_000_000,
                    'listing_id': 'AB21', 'source_message_id': 'prior', 'evidence_text': '30 tr'}]
                update['offer_instruction'] = {'status': 'confirm_relay', 'amount_vnd': 30_000_000,
                    'listing_id': 'AB21', 'source_message_id': 'prior', 'evidence_text': message['text']}
            return update

    class FollowupModel(OfferModel):
        def extract(self, context):
            update = empty_semantic_update()
            candidate = context['structured_memory']['pending_offer_candidate']
            update['offer_instruction'] = {
                'status': 'authorized', 'amount_vnd': 30_000_000, 'listing_id': 'AB21',
                'source_message_id': 'followup', 'evidence_text': 'bạn chuyển lời cho mình',
                'amount_source_message_id': 'prior', 'candidate_id': candidate['candidate_id'],
                'question_message_id': candidate['question_message_id'],
            }
            return update

    rt = Runtime(Storage(str(tmp_path / 'legacy.db')), model=LegacyModel())
    rt.ensure_demo_context('demo-c1', 'c1')
    rt.invoke({'conversation_id': 'demo-c1', 'message_id': 'prior', 'sender': 'buyer',
               'text': 'mình thương lượng 30 tr cho AB đó đó'})
    rt.model = FollowupModel()
    state = rt.invoke({'conversation_id': 'demo-c1', 'message_id': 'followup', 'sender': 'buyer',
                       'text': 'bạn chuyển lời cho mình'})
    assert rt.storage.count('offers') == 1
    assert state['last_action']['type'] == 'relay_offer'
    assert 'đã chuyển' in state['last_response'].lower()


def test_relay_existing_does_not_acknowledge_offer_for_a_different_active_listing(tmp_path):
    rt = Runtime(Storage(str(tmp_path / 'scope.db')), model=OfferModel())
    rt.invoke({'conversation_id': 'demo-c1', 'message_id': 'offer', 'sender': 'buyer',
               'text': 'mình thương lượng 30tr cho AB 2021'})
    rt.graph.update_state(rt.config('demo-c1'), {
        'active_listing': {'listing_id': 'JANUS22', 'seller_id': 'seller-4'},
    })
    state = rt.invoke({'conversation_id': 'demo-c1', 'message_id': 'repeat', 'sender': 'buyer',
                       'text': 'bạn chuyển lời cho mình'})
    assert state.get('offer_result') is None
    assert not state['last_response'].lower().startswith('mình đã chuyển')
    assert state['open_questions']


def test_seller_acceptance_finishes_turn_and_survives_restart(tmp_path):
    class SellerAcceptsModel(OfferModel):
        def extract(self, context):
            update = super().extract(context)
            message = context['current_message']
            if message['message_id'] == 'seller-accepts':
                update['offer_response'] = {
                    'status': 'accepted', 'listing_id': 'AB21', 'amount_vnd': 30_000_000,
                    'source_message_id': 'seller-accepts', 'evidence_text': 'oki được',
                }
            return update

    db = str(tmp_path / 'seller-accepts.db')
    rt = Runtime(Storage(db), model=SellerAcceptsModel())
    rt.invoke({'conversation_id': 'demo-c1', 'message_id': 'offer', 'sender': 'buyer',
               'text': 'mình thương lượng 30tr cho AB 2021'})
    accepted = rt.invoke({'conversation_id': 'demo-c1', 'message_id': 'seller-accepts',
                          'sender': 'seller', 'text': 'oki được'})

    assert accepted['semantic_status'] == 'applied'
    assert accepted['model_status'] == 'ready'
    assert accepted['last_action']['type'] == 'seller_accepted_offer'
    assert 'đồng ý mức 30 triệu' in accepted['last_response']
    assert accepted['last_audience'] == 'seller'
    assert rt.storage.latest_offer('demo-c1')['status'] == 'seller_accepted'
    rt.close()
    reopened = Runtime(Storage(db), model=SellerAcceptsModel())
    assert reopened.get_state('demo-c1')['last_action']['type'] == 'seller_accepted_offer'
    assert reopened.storage.latest_offer('demo-c1')['status'] == 'seller_accepted'
    reopened.close()


def test_durable_offer_receipt_remains_true_after_later_turn_and_restart(tmp_path):
    path = str(tmp_path / 'durable-receipt.db')
    rt = Runtime(Storage(path), model=OfferModel())
    first = rt.invoke({'conversation_id': 'durable-offer', 'message_id': 'offer', 'sender': 'buyer',
                       'text': 'mình thương lượng 30tr cho AB 2021'})
    assert first['action_receipts']['offer_relay']['recorded'] is True
    later = rt.invoke({'conversation_id': 'durable-offer', 'message_id': 'status', 'sender': 'buyer',
                       'text': 'Người bán đã xem đề nghị chưa?'})
    assert later.get('offer_result') is None
    assert later['action_receipts']['offer_relay']['recorded'] is True
    assert later['action_receipts']['offer_relay']['status'] == 'awaiting_seller'
    assert rt.storage.count('offers') == 1
    rt.close()

    reopened = Runtime(Storage(path), model=OfferModel())
    state = reopened.get_state('durable-offer')
    assert state['action_receipts']['offer_relay']['recorded'] is True
    assert len([item for item in visible_messages(state, 'seller') if item.get('message_id', '').startswith('offer-')]) == 1
    reopened.close()


def test_seller_counteroffer_is_recorded_and_visible_to_buyer_once(tmp_path):
    class CounterModel(OfferModel):
        def extract(self, context):
            update = super().extract(context)
            message = context['current_message']
            if message['message_id'] == 'seller-counter':
                update['price_mentions'] = [{'kind': 'seller_ask', 'amount_vnd': 31_000_000,
                                             'listing_id': 'AB21', 'source_message_id': 'seller-counter',
                                             'evidence_text': '31 tr'}]
                update['offer_response'] = {
                    'status': 'countered', 'listing_id': 'AB21', 'amount_vnd': 31_000_000,
                    'source_message_id': 'seller-counter',
                    'evidence_text': 'mình chỉ hạ xuống được 31 tr thôi',
                }
            return update

    db = str(tmp_path / 'counter.db')
    rt = Runtime(Storage(db), model=CounterModel())
    rt.invoke({'conversation_id': 'demo-c1', 'message_id': 'offer', 'sender': 'buyer',
               'text': 'mình thương lượng 30tr cho AB 2021'})
    state = rt.invoke({'conversation_id': 'demo-c1', 'message_id': 'seller-counter',
                       'sender': 'seller', 'text': 'mình chỉ hạ xuống được 31 tr thôi'})

    offer = rt.storage.latest_offer('demo-c1')
    assert offer['status'] == 'seller_countered'
    assert offer['counter_amount_vnd'] == 31_000_000
    assert offer['seller_response_message_id'] == 'seller-counter'
    assert state['last_action']['type'] == 'seller_counteroffer'
    assert state['last_audience'] == 'seller'
    assert '31 triệu' in state['last_response']
    buyer_messages = visible_messages(state, 'buyer')
    assert sum('31 triệu' in item['text'] and item.get('audience') == 'buyer'
               for item in buyer_messages) == 1
    assert not any('đồng ý mua' in item['text'] for item in buyer_messages)
    rt.close()

    reopened = Runtime(Storage(db), model=CounterModel())
    assert reopened.storage.latest_offer('demo-c1')['counter_amount_vnd'] == 31_000_000
    assert sum(item.get('audience') == 'buyer' and '31 triệu' in item['text']
               for item in visible_messages(reopened.get_state('demo-c1'), 'buyer')) == 1
    reopened.close()


def test_seller_short_yes_after_counter_does_not_repeat_confirmation(tmp_path):
    class CounterThenYesModel(OfferModel):
        def extract(self, context):
            update = super().extract(context)
            message = context['current_message']
            if message['message_id'] == 'seller-counter':
                update['price_mentions'] = [{'kind': 'seller_ask', 'amount_vnd': 31_000_000,
                                             'listing_id': 'AB21', 'source_message_id': 'seller-counter',
                                             'evidence_text': '31 tr'}]
                update['offer_response'] = {
                    'status': 'countered', 'listing_id': 'AB21', 'amount_vnd': 31_000_000,
                    'source_message_id': 'seller-counter',
                    'evidence_text': 'mình chỉ hạ xuống được 31 tr thôi',
                }
            elif message['message_id'] == 'seller-yes':
                update['offer_response'] = {
                    'status': 'unclear', 'listing_id': 'AB21', 'amount_vnd': 31_000_000,
                    'source_message_id': 'seller-yes', 'evidence_text': 'có',
                }
            return update

        def __call__(self, state):
            if state['input']['message_id'] == 'seller-yes':
                return {'reply': 'Mức 31 triệu đã chuyển; đang chờ người mua phản hồi.',
                        'action': 'await_buyer_counter_response'}
            return super().__call__(state)

    rt = Runtime(Storage(str(tmp_path / 'late-yes.db')), model=CounterThenYesModel())
    rt.invoke({'conversation_id': 'demo-c1', 'message_id': 'offer', 'sender': 'buyer',
               'text': 'mình thương lượng 30tr cho AB 2021'})
    rt.invoke({'conversation_id': 'demo-c1', 'message_id': 'seller-counter',
               'sender': 'seller', 'text': 'mình chỉ hạ xuống được 31 tr thôi'})
    state = rt.invoke({'conversation_id': 'demo-c1', 'message_id': 'seller-yes',
                       'sender': 'seller', 'text': 'có'})

    assert state['last_action']['type'] == 'await_buyer_counter_response'
    assert 'đã chuyển' in state['last_response']
    assert 'chờ người mua' in state['last_response']
    assert rt.storage.latest_offer('demo-c1')['status'] == 'seller_countered'
    assert sum(item.get('audience') == 'buyer' and '31 triệu' in item['text']
               for item in visible_messages(state, 'buyer')) == 1


def test_acknowledgment_stays_open_for_later_seller_decision_and_notifies_buyer(tmp_path):
    for decision, text, expected in (
        ('accepted', 'đồng ý giá 30 triệu', 'seller_accepted'),
        ('declined', 'không bán giá 30 triệu', 'seller_declined'),
        ('countered', 'mình bán 31 triệu', 'seller_countered'),
    ):
        class DecisionModel(OfferModel):
            def extract(self, context):
                update = super().extract(context)
                message = context['current_message']
                if message['message_id'] == 'ack':
                    update['offer_response'] = {'status': 'acknowledged', 'listing_id': 'AB21',
                        'source_message_id': 'ack', 'evidence_text': 'đã nhận'}
                elif message['message_id'] in {'decision', 'decision-retry'}:
                    response_id = message['message_id']
                    update['offer_response'] = {'status': decision, 'listing_id': 'AB21',
                        'amount_vnd': 31_000_000 if decision == 'countered' else 30_000_000,
                        'source_message_id': response_id, 'evidence_text': text}
                    if decision == 'countered':
                        update['price_mentions'] = [{'kind': 'seller_ask', 'amount_vnd': 31_000_000,
                            'listing_id': 'AB21', 'source_message_id': response_id, 'evidence_text': '31 triệu'}]
                return update

        path = str(tmp_path / f'{decision}.sqlite3')
        rt = Runtime(Storage(path), model=DecisionModel())
        rt.invoke({'conversation_id': decision, 'message_id': 'offer', 'sender': 'buyer',
                   'text': 'mình thương lượng 30tr cho AB 2021'})
        acknowledged = rt.invoke({'conversation_id': decision, 'message_id': 'ack',
                                  'sender': 'seller', 'text': 'đã nhận'})
        assert rt.storage.latest_offer(decision)['status'] == 'seller_acknowledged'
        assert acknowledged['last_action']['type'] == 'seller_acknowledged_offer'
        resolved = rt.invoke({'conversation_id': decision, 'message_id': 'decision',
                              'sender': 'seller', 'text': text})
        assert rt.storage.latest_offer(decision)['status'] == expected
        assert sum(item.get('audience') == 'buyer' for item in resolved['offer_messages']) == 2
        assert resolved.get('booking_id') is None and resolved.get('channel_id') is None
        repeated = rt.invoke({'conversation_id': decision, 'message_id': 'decision-retry',
                              'sender': 'seller', 'text': text})
        assert sum(item.get('audience') == 'buyer' for item in repeated['offer_messages']) == 2
        rt.close()

        reopened = Runtime(Storage(path), model=DecisionModel())
        assert reopened.storage.latest_offer(decision)['status'] == expected
        assert sum(item.get('audience') == 'buyer' for item in reopened.get_state(decision)['offer_messages']) == 2
        reopened.close()


def test_wrong_listing_or_old_seller_response_cannot_close_acknowledged_offer(tmp_path):
    class WrongResponseModel(OfferModel):
        def extract(self, context):
            update = super().extract(context)
            message = context['current_message']
            if message['message_id'] == 'ack':
                update['offer_response'] = {'status': 'acknowledged', 'listing_id': 'AB21',
                    'source_message_id': 'ack', 'evidence_text': 'đã nhận'}
            elif message['message_id'] in {'wrong-listing', 'stale'}:
                update['offer_response'] = {'status': 'accepted', 'amount_vnd': 30_000_000,
                    'listing_id': 'JANUS22' if message['message_id'] == 'wrong-listing' else 'AB21',
                    'source_message_id': 'ack' if message['message_id'] == 'stale' else message['message_id'],
                    'evidence_text': 'đã nhận' if message['message_id'] == 'stale' else message['text']}
            return update

    rt = Runtime(Storage(str(tmp_path / 'wrong.sqlite3')), model=WrongResponseModel())
    rt.invoke({'conversation_id': 'wrong', 'message_id': 'offer', 'sender': 'buyer',
               'text': 'mình thương lượng 30tr cho AB 2021'})
    rt.invoke({'conversation_id': 'wrong', 'message_id': 'ack', 'sender': 'seller', 'text': 'đã nhận'})
    for mid in ('wrong-listing', 'stale'):
        state = rt.invoke({'conversation_id': 'wrong', 'message_id': mid,
                           'sender': 'seller', 'text': 'đồng ý giá 30 triệu'})
        assert rt.storage.latest_offer('wrong')['status'] == 'seller_acknowledged'
        assert sum(item.get('audience') == 'buyer' for item in state['offer_messages']) == 1
    rt.close()


def test_buyer_accepts_counter_as_discussion_only_and_relay_is_durable(tmp_path):
    class CounterAndBuyerReplyModel(OfferModel):
        def extract(self, context):
            update = super().extract(context)
            message = context['current_message']
            if message['message_id'] == 'seller-counter':
                update['price_mentions'] = [{'kind': 'seller_ask', 'amount_vnd': 31_000_000,
                    'listing_id': 'AB21', 'source_message_id': 'seller-counter', 'evidence_text': '31 tr'}]
                update['offer_response'] = {'status': 'countered', 'listing_id': 'AB21',
                    'amount_vnd': 31_000_000, 'source_message_id': 'seller-counter',
                    'evidence_text': 'mình chỉ hạ xuống 31 tr'}
            elif message['message_id'] == 'buyer-accepts-counter':
                update['buyer_offer_response'] = {'status': 'accepted_counter', 'listing_id': 'AB21',
                    'amount_vnd': 31_000_000, 'source_message_id': 'buyer-accepts-counter',
                    'evidence_text': 'mình đồng ý 31 triệu để tiếp tục trao đổi'}
            return update

    db = str(tmp_path / 'buyer-counter.db')
    rt = Runtime(Storage(db), model=CounterAndBuyerReplyModel())
    rt.invoke({'conversation_id': 'counter-flow', 'message_id': 'offer', 'sender': 'buyer',
               'text': 'mình thương lượng 30tr cho AB 2021'})
    rt.invoke({'conversation_id': 'counter-flow', 'message_id': 'seller-counter', 'sender': 'seller',
               'text': 'mình chỉ hạ xuống 31 tr'})
    accepted = rt.invoke({'conversation_id': 'counter-flow', 'message_id': 'buyer-accepts-counter',
                          'sender': 'buyer', 'text': 'mình đồng ý 31 triệu để tiếp tục trao đổi'})

    offer = rt.storage.latest_offer('counter-flow')
    assert offer['buyer_response_status'] == 'buyer_accepted_counter'
    assert accepted['last_action']['type'] == 'buyer_accepted_counter'
    assert 'chưa phải xác nhận mua bán' in accepted['last_response']
    seller_messages = visible_messages(accepted, 'seller')
    decision_messages = [item for item in seller_messages
                         if item.get('message_id', '').startswith('offer-buyer-response-')]
    assert len(decision_messages) == 1
    assert 'đã thống nhất giá để tiếp tục trao đổi' in decision_messages[0]['text']
    assert 'chưa phải xác nhận mua bán' not in decision_messages[0]['text']
    rt.close()

    reopened = Runtime(Storage(db), model=CounterAndBuyerReplyModel())
    state = reopened.get_state('counter-flow')
    offer = reopened.storage.latest_offer('counter-flow')
    assert offer['buyer_response_status'] == 'buyer_accepted_counter'
    assert len([item for item in visible_messages(state, 'seller')
                if item.get('message_id', '').startswith('offer-buyer-response-')]) == 1
    reopened.close()


class PriceAgreementModel:
    """Scripted semantic output for durable transaction-state regression tests."""
    def extract(self, context):
        message = context['current_message']
        mid = message['message_id']
        text = message['text']
        update = empty_semantic_update()
        if mid in {'offer-19', 'offer-other-listing'}:
            listing_id, amount = ('LEAD19', 19_000_000) if mid == 'offer-19' else ('AB21', 22_000_000)
            update['intents'] = ['price']
            update['listing_reference'] = {'kind': 'explicit_id', 'listing_id': listing_id,
                'source_message_id': mid, 'evidence_text': listing_id}
            update['price_mentions'] = [{'kind': 'unknown', 'amount_vnd': amount, 'listing_id': listing_id,
                'source_message_id': mid, 'evidence_text': f'{amount // 1_000_000} triệu'}]
            update['offer_instruction'] = {'status': 'authorized', 'amount_vnd': amount,
                'listing_id': listing_id, 'source_message_id': mid, 'evidence_text': text}
        elif mid == 'seller-counter-20':
            update['price_mentions'] = [{'kind': 'seller_ask', 'amount_vnd': 20_000_000,
                'listing_id': 'LEAD19', 'source_message_id': mid, 'evidence_text': '20 triệu'}]
            update['offer_response'] = {'status': 'countered', 'amount_vnd': 20_000_000,
                'listing_id': 'LEAD19', 'source_message_id': mid, 'evidence_text': text}
        elif mid == 'buyer-accepts-20':
            update['buyer_offer_response'] = {'status': 'accepted_counter', 'amount_vnd': 20_000_000,
                'listing_id': 'LEAD19', 'source_message_id': mid, 'evidence_text': text}
        elif mid in {'seller-reaffirms-20', 'seller-reaffirms-20-again', 'seller-reaffirms-old-listing'}:
            update['offer_response'] = {'status': 'reaffirmed', 'amount_vnd': 20_000_000,
                'listing_id': 'LEAD19', 'source_message_id': mid, 'evidence_text': text}
        return update

    def __call__(self, state):
        return {'reply': 'Mình đã ghi nhận.', 'action': 'respond', 'reason': 'Scripted test response'}


def _agreed_lead19(runtime, conversation_id):
    runtime.invoke({'conversation_id': conversation_id, 'message_id': 'offer-19', 'sender': 'buyer',
                    'text': 'Mình đề nghị 19 triệu cho LEAD19.'})
    runtime.invoke({'conversation_id': conversation_id, 'message_id': 'seller-counter-20', 'sender': 'seller',
                    'text': 'Mình đề nghị 20 triệu cho LEAD19.'})
    return runtime.invoke({'conversation_id': conversation_id, 'message_id': 'buyer-accepts-20', 'sender': 'buyer',
                           'text': 'Okay, mình đồng ý 20 triệu.'})


def test_buyer_acceptance_establishes_price_and_seller_reaffirmation_notifies_once(tmp_path):
    db = str(tmp_path / 'price-agreement.db')
    runtime = Runtime(Storage(db), model=PriceAgreementModel())
    accepted = _agreed_lead19(runtime, 'lead19-agreement')
    offer = runtime.storage.latest_offer('lead19-agreement')
    assert offer['price_agreement_status'] == 'agreed'
    assert offer['agreed_price_vnd'] == 20_000_000
    assert offer['price_agreement_source_message_id'] == 'buyer-accepts-20'
    assert offer['buyer_response_status'] == 'buyer_accepted_counter'
    assert accepted['current_price_agreement']['price_agreement_status'] == 'agreed'
    assert accepted['current_price_agreement']['agreed_price_vnd'] == 20_000_000
    assert accepted['last_action']['type'] == 'buyer_accepted_counter'

    reaffirmed = runtime.invoke({'conversation_id': 'lead19-agreement', 'message_id': 'seller-reaffirms-20',
        'sender': 'seller', 'text': 'Đồng ý bán 20 triệu.'})
    assert reaffirmed['offer_response_result']['status'] == 'seller_reaffirmed'
    assert reaffirmed['last_action']['type'] == 'seller_reaffirmed_price_agreement'
    assert reaffirmed['last_audience'] == 'seller'
    assert 'đã cập nhật cho người mua' in reaffirmed['last_response']
    assert runtime.storage.latest_offer('lead19-agreement')['seller_reaffirmation_message_id'] == 'seller-reaffirms-20'
    buyer_updates = [message for message in runtime.storage.get_conversation_history('lead19-agreement')
        if message.get('message_id', '').startswith('offer-reaffirmed-') and message.get('audience') == 'buyer']
    assert len(buyer_updates) == 1
    assert '20 triệu' in buyer_updates[0]['text'] and 'đã thống nhất giá' in buyer_updates[0]['text']

    repeated = runtime.invoke({'conversation_id': 'lead19-agreement', 'message_id': 'seller-reaffirms-20-again',
        'sender': 'seller', 'text': 'Mình vẫn giữ mức 20 triệu.'})
    assert repeated['offer_response_result']['notification_created'] is False
    buyer_updates = [message for message in runtime.storage.get_conversation_history('lead19-agreement')
        if message.get('message_id', '').startswith('offer-reaffirmed-')]
    assert len(buyer_updates) == 1

    history = runtime.storage.get_conversation_history('lead19-agreement')
    buyer_lane = visible_messages(history, 'buyer')
    seller_lane = visible_messages(history, 'seller')
    assert 'seller-counter-20' not in {message.get('message_id') for message in buyer_lane}
    assert 'seller-reaffirms-20' not in {message.get('message_id') for message in buyer_lane}
    assert 'offer-19' not in {message.get('message_id') for message in seller_lane}
    assert sum(message.get('message_id', '').startswith('offer-reaffirmed-') for message in buyer_lane) == 1
    runtime.close()

    reopened = Runtime(Storage(db), model=PriceAgreementModel())
    state = reopened.get_state('lead19-agreement')
    assert state['current_price_agreement']['price_agreement_status'] == 'agreed'
    assert state['current_price_agreement']['agreed_price_vnd'] == 20_000_000
    assert len(reopened.storage.get_conversation_history('lead19-agreement')) == len(history)
    reopened.close()


def test_new_listing_supersedes_price_agreement_and_cannot_receive_old_reaffirmation(tmp_path):
    runtime = Runtime(Storage(str(tmp_path / 'price-agreement-scope.db')), model=PriceAgreementModel())
    _agreed_lead19(runtime, 'lead19-scope')
    runtime.invoke({'conversation_id': 'lead19-scope', 'message_id': 'offer-other-listing', 'sender': 'buyer',
                    'text': 'Mình đề nghị 22 triệu cho AB21.'})
    old_offer = runtime.storage.latest_offer('lead19-scope', 'LEAD19')
    assert old_offer['price_agreement_status'] == 'superseded'
    assert old_offer['price_agreement_superseded_by_message_id'] == 'offer-other-listing'
    assert runtime.storage.current_price_agreement('lead19-scope', 'AB21') is None

    state = runtime.invoke({'conversation_id': 'lead19-scope', 'message_id': 'seller-reaffirms-old-listing',
        'sender': 'seller', 'text': 'Đồng ý bán 20 triệu.'})
    assert state.get('offer_response_result') is None
    assert runtime.storage.latest_offer('lead19-scope', 'LEAD19')['seller_reaffirmation_message_id'] is None
    assert not any(message.get('message_id', '').startswith('offer-reaffirmed-')
                   for message in runtime.storage.get_conversation_history('lead19-scope'))
    runtime.close()


def test_buyer_rejection_allows_a_new_seller_counter_and_fresh_agreement(tmp_path):
    class MultiRoundModel(PriceAgreementModel):
        def extract(self, context):
            update = super().extract(context)
            message = context['current_message']
            mid = message['message_id']
            if mid == 'buyer-rejects-20':
                update['buyer_offer_response'] = {'status': 'declined_counter', 'amount_vnd': 20_000_000,
                    'listing_id': 'LEAD19', 'source_message_id': mid, 'evidence_text': message['text']}
            elif mid == 'seller-new-counter-195':
                update['price_mentions'] = [{'kind': 'seller_ask', 'amount_vnd': 19_500_000,
                    'listing_id': 'LEAD19', 'source_message_id': mid, 'evidence_text': '19 triệu rưỡi'}]
                update['offer_response'] = {'status': 'countered', 'amount_vnd': 19_500_000,
                    'listing_id': 'LEAD19', 'source_message_id': mid, 'evidence_text': message['text']}
            elif mid == 'seller-new-counter-192':
                update['price_mentions'] = [{'kind': 'seller_ask', 'amount_vnd': 19_200_000,
                    'listing_id': 'LEAD19', 'source_message_id': mid, 'evidence_text': '19 triệu 2'}]
                update['offer_response'] = {'status': 'countered', 'amount_vnd': 19_200_000,
                    'listing_id': 'LEAD19', 'source_message_id': mid, 'evidence_text': message['text']}
            elif mid == 'buyer-accepts-195':
                update['buyer_offer_response'] = {'status': 'accepted_counter', 'amount_vnd': 19_500_000,
                    'listing_id': 'LEAD19', 'source_message_id': mid, 'evidence_text': message['text']}
            elif mid == 'buyer-accepts-192':
                update['buyer_offer_response'] = {'status': 'accepted_counter', 'amount_vnd': 19_200_000,
                    'listing_id': 'LEAD19', 'source_message_id': mid, 'evidence_text': message['text']}
            elif mid == 'seller-reaffirms-195':
                update['offer_response'] = {'status': 'reaffirmed', 'amount_vnd': 19_200_000,
                    'listing_id': 'LEAD19', 'source_message_id': mid, 'evidence_text': message['text']}
            return update

    runtime = Runtime(Storage(str(tmp_path / 'multi-round-price.db')), model=MultiRoundModel())
    runtime.invoke({'conversation_id': 'lead19-multi-round', 'message_id': 'offer-19', 'sender': 'buyer',
        'text': 'Mình đề nghị 19 triệu cho LEAD19.'})
    runtime.invoke({'conversation_id': 'lead19-multi-round', 'message_id': 'seller-counter-20', 'sender': 'seller',
        'text': 'Mình đề nghị 20 triệu cho LEAD19.'})
    runtime.invoke({'conversation_id': 'lead19-multi-round', 'message_id': 'buyer-rejects-20', 'sender': 'buyer',
        'text': 'Mức 20 triệu chưa phù hợp với mình.'})
    changed = runtime.invoke({'conversation_id': 'lead19-multi-round', 'message_id': 'seller-new-counter-195',
        'sender': 'seller', 'text': 'Mình đề nghị lại 19 triệu rưỡi.'})
    offer = runtime.storage.latest_offer('lead19-multi-round', 'LEAD19')
    assert changed['offer_response_result']['status'] == 'seller_countered'
    assert offer['status'] == 'seller_countered'
    assert offer['counter_amount_vnd'] == 19_500_000
    assert offer['buyer_response_status'] is None
    assert offer['price_agreement_status'] is None

    accepted = runtime.invoke({'conversation_id': 'lead19-multi-round', 'message_id': 'buyer-accepts-195', 'sender': 'buyer',
        'text': 'Được, mình đồng ý 19 triệu rưỡi.'})
    assert accepted['current_price_agreement']['price_agreement_status'] == 'agreed'
    assert accepted['current_price_agreement']['agreed_price_vnd'] == 19_500_000
    changed_again = runtime.invoke({'conversation_id': 'lead19-multi-round', 'message_id': 'seller-new-counter-192',
        'sender': 'seller', 'text': 'Mình xin điều chỉnh lại còn 19 triệu 2.'})
    offer = runtime.storage.latest_offer('lead19-multi-round', 'LEAD19')
    assert changed_again['offer_response_result']['status'] == 'seller_countered'
    assert offer['counter_amount_vnd'] == 19_200_000
    assert offer['price_agreement_status'] == 'superseded'
    assert offer['price_agreement_superseded_by_message_id'] == 'seller-new-counter-192'
    accepted_again = runtime.invoke({'conversation_id': 'lead19-multi-round', 'message_id': 'buyer-accepts-192', 'sender': 'buyer',
        'text': 'Được, mình đồng ý 19 triệu 2.'})
    assert accepted_again['current_price_agreement']['agreed_price_vnd'] == 19_200_000
    assert runtime.storage.latest_offer('lead19-multi-round', 'LEAD19')['price_agreement_source_message_id'] == 'buyer-accepts-192'
    runtime.invoke({'conversation_id': 'lead19-multi-round', 'message_id': 'seller-reaffirms-195', 'sender': 'seller',
        'text': 'Đồng ý bán 19 triệu 2.'})
    history = runtime.storage.get_conversation_history('lead19-multi-round')
    assert {'buyer-rejects-20', 'seller-new-counter-195', 'buyer-accepts-195', 'seller-new-counter-192',
            'buyer-accepts-192', 'seller-reaffirms-195'} <= {
        message['message_id'] for message in history}
    runtime.close()

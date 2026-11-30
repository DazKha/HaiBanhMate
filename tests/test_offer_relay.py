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
            return empty_semantic_update()

    class FollowupModel(OfferModel):
        def extract(self, context):
            update = empty_semantic_update()
            update['offer_instruction'] = {
                'status': 'relay_existing', 'amount_vnd': 30_000_000, 'listing_id': 'AB21',
                'source_message_id': 'followup', 'evidence_text': 'bạn chuyển lời cho mình',
                'amount_source_message_id': 'prior',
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

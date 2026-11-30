from marketplace.ui import journey_steps, listing_cards, visible_messages, price_gap


def test_journey_requires_durable_channel_and_booking():
    state = {'lead_stage': 'viewing_awaiting_confirmation', 'active_listing': {'listing_id': 'AB21'},
             'pending_proposal': {'time': '2026-12-01T10:00:00+07:00'}, 'channel_id': 'channel-1'}
    assert [step['status'] for step in journey_steps(state)] == ['done', 'done', 'done', 'current']
    state['lead_stage'] = 'booked'
    assert journey_steps(state)[-1]['status'] == 'current'
    state['booking_id'] = 'booking-1'
    assert journey_steps(state)[-1]['status'] == 'done'


def test_listing_cards_do_not_invent_missing_details():
    cards = listing_cards({'last_search_results': [{'listing_id': 'AB21', 'brand': 'Honda', 'model': 'Air Blade', 'price_vnd': 32000000}]})
    assert cards[0]['title'] == 'Honda Air Blade'
    assert cards[0]['price'] == '32 triệu ₫'
    assert cards[0]['odo'] == 'Chưa rõ'
    assert cards[0]['paperwork'] == 'Chưa rõ'


def test_private_prebridge_messages_stay_with_intended_role():
    state = {'recent_messages': [
        {'sender': 'buyer', 'text': 'buyer note', 'audience': 'assistant'},
        {'sender': 'seller', 'text': 'seller note', 'audience': 'assistant'},
        {'sender': 'agent', 'text': 'to buyer', 'audience': 'buyer'},
        {'sender': 'agent', 'text': 'to seller', 'audience': 'seller'},
        {'sender': 'seller', 'text': 'shared', 'audience': 'shared_channel'},
    ]}
    assert [m['text'] for m in visible_messages(state, 'buyer')] == ['buyer note', 'to buyer', 'shared']


def test_price_gap_only_uses_observed_active_listing_price_and_budget():
    state = {'active_listing': {'listing_id': 'AB21'}, 'constraints': {'buyer_budget_vnd': 26000000},
             'last_search_results': [{'listing_id': 'AB21', 'price_vnd': 32000000}]}
    assert price_gap(state) == 'Giá đăng cao hơn ngân sách 6 triệu ₫'
    state['last_search_results'] = []
    assert price_gap(state) is None


def test_relay_message_stays_between_older_and_newer_turns():
    state = {'recent_messages': [
        {'message_id': 'source', 'sender': 'buyer', 'audience': 'demo_history', 'text': 'offer source', 'timestamp': '2026-02-05T09:00:00Z'},
        {'message_id': 'reply', 'sender': 'agent', 'audience': 'seller', 'text': 'first reply', 'timestamp': '2026-02-05T09:00:00Z'},
        {'message_id': 'newer', 'sender': 'seller', 'audience': 'shared_channel', 'text': 'newest', 'timestamp': '2026-02-05T09:01:00Z'},
    ], 'offer_messages': [
        {'message_id': 'relay', 'source_message_id': 'source', 'sender': 'agent', 'audience': 'seller',
         'text': 'relayed offer', 'timestamp': '2026-02-05T09:00:00Z'},
    ]}
    assert [item['text'] for item in visible_messages(state, 'seller')] == [
        'offer source', 'relayed offer', 'first reply', 'newest'
    ]

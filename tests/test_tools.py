import pytest
from datetime import datetime, timezone
from marketplace.storage import Storage
from marketplace.tools import MarketplaceTools


def setup(tmp_path):
    store = Storage(str(tmp_path / 'db.sqlite'))
    return store, MarketplaceTools(store,clock=lambda:datetime(2026,11,1,tzinfo=timezone.utc))


def grant_pair(tools,conversation_id,listing_id,buyer_id,seller_id):
    tools.record_consent(conversation_id,'buyer',True,'buyer-consent',listing_id,buyer_id,seller_id)
    tools.record_consent(conversation_id,'seller',True,'seller-consent',listing_id,buyer_id,seller_id)


def test_search_respects_hard_budget_and_source_listing(tmp_path):
    _, tools = setup(tmp_path)
    result = tools.search_listings({'price_range': [0, 26_000_000], 'location': 'HCM'})
    assert all(row['price_vnd'] <= 26_000_000 for row in result)
    assert 'AB21' not in {row['listing_id'] for row in result}


def test_search_keywords_are_accent_insensitive_and_combine_with_filters(tmp_path):
    _, tools = setup(tmp_path)
    assert {x['listing_id'] for x in tools.search_listings({'keywords': ['Honda', 'Lead']})} == {'LEAD19'}
    assert {x['listing_id'] for x in tools.search_listings({'keywords': ['ho chi minh'], 'price_range': [0, 22_000_000]})} >= {'LEAD19'}
    assert tools.search_listings({'keywords': ['this-keyword-does-not-exist']}) == []
    assert tools.search_listings({'keywords': ['Lead'], 'brand': ['Yamaha']}) == []


def test_bridge_requires_both_channel_consents_and_is_idempotent(tmp_path):
    store, tools = setup(tmp_path)
    tools.record_consent('c1','buyer',True,'b1','AB21','buyer-c1','seller-c1')
    with pytest.raises(ValueError, match='seller consent'):
        tools.create_chat_bridge('buyer-c1', 'seller-c1', 'AB21', 'c1')
    tools.record_consent('c1','seller',True,'s1','AB21','buyer-c1','seller-c1')
    a = tools.create_chat_bridge('buyer-c1', 'seller-c1', 'AB21', 'c1')
    b = tools.create_chat_bridge('buyer-c1', 'seller-c1', 'AB21', 'c1')
    assert a['channel_id'] == b['channel_id']
    assert store.count('bridges') == 1


def test_booking_requires_same_proposal_confirmed_by_both_and_deduplicates(tmp_path):
    store, tools = setup(tmp_path)
    grant_pair(tools,'c1','AB21','buyer-c1','seller-c1')
    bridge = tools.create_chat_bridge('buyer-c1', 'seller-c1', 'AB21', 'c1')
    proposal = {'listing_id': 'AB21', 'time': '2026-12-01T10:00:00+07:00', 'place': 'Cafe A'}
    tools.set_proposal('c1','AB21',proposal['time'],proposal['place'])
    tools.confirm_proposal('c1', 'buyer', proposal)
    with pytest.raises(ValueError, match='(?i)both'):
        tools.book_appointment(bridge['channel_id'], proposal['time'], proposal['place'], 'c1')
    tools.confirm_proposal('c1', 'seller', proposal)
    a = tools.book_appointment(bridge['channel_id'], proposal['time'], proposal['place'], 'c1')
    b = tools.book_appointment(bridge['channel_id'], proposal['time'], proposal['place'], 'c1')
    assert a['booking_id'] == b['booking_id']
    assert store.count('bookings') == 1


def test_location_aliases_match_ho_chi_minh_fixture_listings(tmp_path):
    _, tools = setup(tmp_path)
    results=tools.search_listings({'location':'TP.HCM','price_range':[0,26_000_000]})
    assert {x['listing_id'] for x in results} >= {'LEAD19','VISION20','JANUS22'}


def test_bridge_reads_durable_consents_instead_of_model_booleans(tmp_path):
    store, tools=setup(tmp_path)
    tools.record_consent('c1','buyer',True,'b1','AB21','buyer-c1','seller-c1')
    with pytest.raises(ValueError,match='seller consent'):
        tools.create_chat_bridge('buyer-c1','seller-c1','AB21','c1')
    tools.record_consent('c1','seller',True,'s1','AB21','buyer-c1','seller-c1')
    a=tools.create_chat_bridge('buyer-c1','seller-c1','AB21','c1')
    assert a['channel_id']


def test_booking_rejects_sold_listing_and_paperwork_hold(tmp_path):
    store,tools=setup(tmp_path)
    grant_pair(tools,'sold','SOLDAB','buyer-sold','seller-7')
    channel=tools.create_chat_bridge('buyer-sold','seller-7','SOLDAB','sold')['channel_id']
    tools.set_proposal('sold','SOLDAB','2026-12-01T10:00:00+07:00','Cafe A')
    tools.confirm_proposal('sold','buyer'); tools.confirm_proposal('sold','seller')
    with pytest.raises(ValueError,match='availability'):
        tools.book_appointment(channel,'2026-12-01T10:00:00+07:00','Cafe A','sold')
    store.close()
    store,tools=setup(tmp_path)
    grant_pair(tools,'c2','VISION20','buyer-c2','seller-c2')
    channel=tools.create_chat_bridge('buyer-c2','seller-c2','VISION20','c2')['channel_id']
    tools.create_handoff('c2','VISION20','Paperwork review','seller message m1','m1')
    tools.set_proposal('c2','VISION20','2026-12-01T10:00:00+07:00','Cafe A')
    tools.confirm_proposal('c2','buyer'); tools.confirm_proposal('c2','seller')
    with pytest.raises(ValueError,match='review'):
        tools.book_appointment(channel,'2026-12-01T10:00:00+07:00','Cafe A','c2')


def test_changed_proposal_invalidates_old_confirmations_and_booking_validates_time(tmp_path):
    _,tools=setup(tmp_path)
    grant_pair(tools,'c','AB21','buyer-c','seller-c1')
    channel=tools.create_chat_bridge('buyer-c','seller-c1','AB21','c')['channel_id']
    tools.set_proposal('c','AB21','2026-12-01T10:00:00+07:00','Cafe A')
    tools.confirm_proposal('c','buyer'); tools.confirm_proposal('c','seller')
    tools.set_proposal('c','AB21','2026-12-02T10:00:00+07:00','Cafe A')
    with pytest.raises(ValueError,match='(?i)both'):
        tools.book_appointment(channel,'2026-12-02T10:00:00+07:00','Cafe A','c')
    with pytest.raises(ValueError,match='timezone'):
        tools.set_proposal('c','AB21','2026-12-02T10:00:00','Cafe A')

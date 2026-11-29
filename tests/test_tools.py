import pytest
from marketplace.storage import Storage
from marketplace.tools import MarketplaceTools


def setup(tmp_path):
    store = Storage(str(tmp_path / 'db.sqlite'))
    return store, MarketplaceTools(store)


def test_search_respects_hard_budget_and_source_listing(tmp_path):
    _, tools = setup(tmp_path)
    result = tools.search_listings({'price_range': [0, 26_000_000], 'location': 'HCM'})
    assert all(row['price_vnd'] <= 26_000_000 for row in result)
    assert 'AB21' not in {row['listing_id'] for row in result}


def test_bridge_requires_both_channel_consents_and_is_idempotent(tmp_path):
    store, tools = setup(tmp_path)
    with pytest.raises(ValueError, match='consent'):
        tools.create_chat_bridge('buyer-c1', 'seller-c1', 'AB21', 'c1', {'buyer': True, 'seller': False})
    a = tools.create_chat_bridge('buyer-c1', 'seller-c1', 'AB21', 'c1', {'buyer': True, 'seller': True})
    b = tools.create_chat_bridge('buyer-c1', 'seller-c1', 'AB21', 'c1', {'buyer': True, 'seller': True})
    assert a['channel_id'] == b['channel_id']
    assert store.count('bridges') == 1


def test_booking_requires_same_proposal_confirmed_by_both_and_deduplicates(tmp_path):
    store, tools = setup(tmp_path)
    bridge = tools.create_chat_bridge('buyer-c1', 'seller-c1', 'AB21', 'c1', {'buyer': True, 'seller': True})
    proposal = {'listing_id': 'AB21', 'time': '2026-12-01T10:00:00+07:00', 'place': 'Cafe A'}
    tools.confirm_proposal('c1', 'buyer', proposal)
    with pytest.raises(ValueError, match='both'):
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

from marketplace.graph import Runtime
from marketplace.storage import Storage


def test_graph_persists_budget_and_search_on_same_lead(tmp_path):
    path=str(tmp_path/'lead.db')
    runtime=Runtime(Storage(path))
    result=runtime.invoke({'conversation_id':'lead-a','message_id':'m1','sender':'buyer','text':'Tìm xe Honda tối đa 26tr ở HCM'})
    assert result['constraints']['buyer_budget_vnd']==26_000_000
    assert all(x['price_vnd']<=26_000_000 for x in result['search_results'])
    runtime.storage.close()
    reopened=Runtime(Storage(path))
    assert reopened.storage.load_state('lead-a')['constraints']['buyer_budget_vnd']==26_000_000


def test_sold_listing_is_excluded_from_search_and_detail_preserves_availability(tmp_path):
    runtime=Runtime(Storage(str(tmp_path/'db.sqlite')))
    assert 'SOLDAB' not in {x['listing_id'] for x in runtime.tools.search_listings({})}
    assert runtime.tools.get_listing_detail('SOLDAB')['available'] is False

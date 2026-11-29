from tests.doubles import DeterministicConversationDouble
from marketplace.graph import Runtime
from marketplace.storage import Storage


def run_turn(runtime,cid,role,text,msg='m'):
    return runtime.invoke({'conversation_id':cid,'message_id':msg,'sender':role,'text':text})


def test_asking_about_listing_price_does_not_change_hard_budget(tmp_path):
    rt=Runtime(Storage(str(tmp_path/'x.db')),model=DeterministicConversationDouble())
    run_turn(rt,'lead-a','buyer','Ngân sách tối đa 26tr','m1')
    state=run_turn(rt,'lead-a','buyer','Con Air Blade 32tr còn không?','m2')
    assert state['constraints']['buyer_budget_vnd']==26_000_000
    assert state['facts']['mentioned_listing_price']['value']==32_000_000
    assert state['active_listing']['listing_id']=='AB21'
    assert state['facts']['mentioned_listing_price']['source_message_id']=='m2'


def test_decimal_budget_parses_comma_and_dot_not_integer_tail(tmp_path):
    rt=Runtime(Storage(str(tmp_path/'x.db')),model=DeterministicConversationDouble())
    state=run_turn(rt,'lead-b','buyer','Ngân sách tối đa 23.5tr','m1')
    assert state['constraints']['buyer_budget_vnd']==23_500_000
    state=run_turn(rt,'lead-c','buyer','Ngân sách tối đa 23,5 triệu','m1')
    assert state['constraints']['buyer_budget_vnd']==23_500_000


def test_listing_mapping_uses_matching_fixture_not_hardcoded_airblade(tmp_path):
    rt=Runtime(Storage(str(tmp_path/'x.db')),model=DeterministicConversationDouble())
    state=run_turn(rt,'lead-other','seller','Vision 2020 giá 24tr','m9')
    assert state['active_listing']['listing_id']=='VISION20'
    assert state['active_listing']['seller_id']=='seller-c2'
    assert state['facts']['seller_ask']['value']==24_000_000


def test_uncertain_listing_reference_preserves_budget_and_asks_to_clarify(tmp_path):
    rt=Runtime(Storage(str(tmp_path/'x.db')),model=DeterministicConversationDouble())
    run_turn(rt,'lead-a','buyer','Ngân sách tối đa 26tr','m1')
    state=run_turn(rt,'lead-a','buyer','Con xe 24tr còn không?','m2')
    assert state['constraints']['buyer_budget_vnd']==26_000_000
    assert state['active_listing'] is None
    assert state['open_questions']


def test_budget_phrase_uses_amount_near_budget_and_range_upper_bound(tmp_path):
    rt=Runtime(Storage(str(tmp_path/'x.db')),model=DeterministicConversationDouble())
    state=run_turn(rt,'mixed','buyer','32tr cao quá, mình chỉ mua tối đa 25-26tr thôi','m1')
    assert state['constraints']['buyer_budget_vnd']==26_000_000
    assert state['facts']['buyer_budget_cap']['value']==26_000_000
    state=run_turn(rt,'mixed','buyer','Con Air Blade 32tr còn không?','m2')
    assert state['constraints']['buyer_budget_vnd']==26_000_000
    assert state['facts']['mentioned_listing_price']['value']==32_000_000

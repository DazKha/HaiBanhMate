from pathlib import Path
from streamlit.testing.v1 import AppTest
import marketplace.graph as graph_module
from tests.doubles import DeterministicConversationDouble


def send(at,text,role='buyer'):
    next(widget for widget in at.chat_input if widget.key == f'{role}_input').set_value(text).run()
    assert not at.exception


def test_streamlit_chat_search_selection_and_role_consented_bridge(tmp_path,monkeypatch):
    monkeypatch.setenv('MARKETPLACE_DB',str(tmp_path/'ui.sqlite'))
    monkeypatch.setenv('DEEPSEEK_API_KEY','test-only')
    monkeypatch.delenv('MARKETPLACE_OFFLINE',raising=False)
    monkeypatch.setattr(graph_module,'DeepSeekAgent',lambda:DeterministicConversationDouble())
    at=AppTest.from_file(Path(__file__).resolve().parents[1]/'app.py',default_timeout=10).run()
    assert not at.exception
    assert at.title[0].value=='VuCar'
    assert {widget.key for widget in at.chat_input} == {'buyer_input', 'seller_input'}
    assert any('Tìm xe' in item.value for item in at.markdown)
    assert any('Dạ bạn có ưu tiên hãng' in item.value for item in at.markdown)
    send(at,'Tìm Honda tối đa 26tr ở HCM')
    runtime=at.session_state['runtime']; cid=at.session_state['conversation_id']; state=runtime.get_state(cid)
    assert state['last_search_results']
    send(at,'Mình chọn chiếc thứ hai')
    assert runtime.get_state(cid)['lead_stage']=='listing_selected'
    send(at,'Mình đồng ý mở chat trực tiếp')
    send(at,'Mình đồng ý chat trực tiếp',role='seller')
    state=runtime.get_state(cid)
    assert state['lead_stage']=='connected' and state['channel_id']


def test_scenario_picker_changes_thread(tmp_path, monkeypatch):
    monkeypatch.setenv('MARKETPLACE_DB', str(tmp_path/'scenarios.sqlite'))
    monkeypatch.setattr(graph_module, 'DeepSeekAgent', lambda: DeterministicConversationDouble())
    at = AppTest.from_file(Path(__file__).resolve().parents[1]/'app.py', default_timeout=10).run()
    assert any('Chào bạn, mình tìm xe tay ga' in item.value for item in at.markdown)
    next(widget for widget in at.selectbox if widget.label == 'Kịch bản').select('c2').run()
    assert at.session_state['conversation_id'].startswith('demo-c2-')
    assert at.session_state['scenario'] == 'c2'
    cid=at.session_state['conversation_id']
    assert any('con Vision bên bạn đăng' in item.value for item in at.markdown)
    state=at.session_state['runtime'].get_state(cid)
    assert state['demo_context_source']=='c2'
    assert sum(item.get('audience')=='demo_history' for item in state['recent_messages'])==5
    at.session_state['runtime'].ensure_demo_context(cid,'c2')
    assert at.session_state['runtime'].storage.conn.execute("SELECT COUNT(*) FROM events WHERE conversation_id=? AND event_type='DEMO_CONTEXT_IMPORTED'",(cid,)).fetchone()[0]==1


def test_existing_demo_run_backfills_historical_agent_audience(tmp_path, monkeypatch):
    monkeypatch.setenv('MARKETPLACE_DB', str(tmp_path/'backfill.sqlite'))
    monkeypatch.setattr(graph_module, 'DeepSeekAgent', lambda: DeterministicConversationDouble())
    at = AppTest.from_file(Path(__file__).resolve().parents[1]/'app.py', default_timeout=10).run()
    runtime = at.session_state['runtime']
    cid = at.session_state['conversation_id']
    state = runtime.get_state(cid)
    old = [{key: value for key, value in item.items() if key != 'fixture_audience'}
           for item in state['recent_messages']]
    runtime.graph.update_state(runtime.config(cid), {'recent_messages': old})
    updated = runtime.ensure_demo_context(cid, 'c1')
    agent = [item for item in updated['recent_messages'] if item['sender'] == 'agent']
    assert [item['fixture_audience'] for item in agent] == ['buyer', 'buyer']

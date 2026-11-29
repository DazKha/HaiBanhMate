from pathlib import Path
from streamlit.testing.v1 import AppTest
import marketplace.graph as graph_module
from tests.doubles import DeterministicConversationDouble


def send(at,text):
    at.chat_input[0].set_value(text).run()
    assert not at.exception


def test_streamlit_chat_search_selection_and_role_consented_bridge(tmp_path,monkeypatch):
    monkeypatch.setenv('MARKETPLACE_DB',str(tmp_path/'ui.sqlite'))
    monkeypatch.setenv('DEEPSEEK_API_KEY','test-only')
    monkeypatch.delenv('MARKETPLACE_OFFLINE',raising=False)
    monkeypatch.setattr(graph_module,'DeepSeekAgent',lambda:DeterministicConversationDouble())
    at=AppTest.from_file(Path(__file__).resolve().parents[1]/'app.py',default_timeout=10).run()
    assert not at.exception
    assert at.title[0].value=='VuCar'
    assert any('Tìm xe' in item.value for item in at.markdown)
    send(at,'Tìm Honda tối đa 26tr ở HCM')
    runtime=at.session_state['runtime']; state=runtime.get_state('demo-c1')
    assert state['last_search_results']
    send(at,'Mình chọn chiếc thứ hai')
    assert runtime.get_state('demo-c1')['lead_stage']=='listing_selected'
    send(at,'Mình đồng ý mở chat trực tiếp')
    next(widget for widget in at.selectbox if widget.label=='Đang dùng vai').select('seller').run()
    send(at,'Mình đồng ý chat trực tiếp')
    state=runtime.get_state('demo-c1')
    assert state['lead_stage']=='connected' and state['channel_id']


def test_scenario_picker_changes_thread(tmp_path, monkeypatch):
    monkeypatch.setenv('MARKETPLACE_DB', str(tmp_path/'scenarios.sqlite'))
    monkeypatch.setattr(graph_module, 'DeepSeekAgent', lambda: DeterministicConversationDouble())
    at = AppTest.from_file(Path(__file__).resolve().parents[1]/'app.py', default_timeout=10).run()
    next(widget for widget in at.selectbox if widget.label == 'Kịch bản').select('demo-c2').run()
    assert at.session_state['conversation_id'] == 'demo-c2'

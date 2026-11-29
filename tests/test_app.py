from pathlib import Path
from streamlit.testing.v1 import AppTest


def send(at,text):
    at.chat_input[0].set_value(text).run()
    assert not at.exception


def test_streamlit_chat_search_selection_and_role_consented_bridge(tmp_path,monkeypatch):
    monkeypatch.setenv('MARKETPLACE_DB',str(tmp_path/'ui.sqlite'))
    at=AppTest.from_file(Path(__file__).resolve().parents[1]/'app.py',default_timeout=10).run()
    assert not at.exception
    assert at.title[0].value=='🏍️ Marketplace Agent'
    send(at,'Tìm Honda tối đa 26tr ở HCM')
    runtime=at.session_state['runtime']; state=runtime.get_state('demo-c1')
    assert state['last_search_results']
    send(at,'Mình chọn chiếc thứ hai')
    assert runtime.get_state('demo-c1')['lead_stage']=='listing_selected'
    send(at,'Mình đồng ý mở chat trực tiếp')
    at.sidebar.selectbox[0].select('seller').run()
    send(at,'Mình đồng ý chat trực tiếp')
    state=runtime.get_state('demo-c1')
    assert state['lead_stage']=='connected' and state['channel_id']

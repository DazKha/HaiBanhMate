import streamlit as st
from marketplace.deepseek import load_env_file
load_env_file()
from marketplace.graph import Runtime
from marketplace.storage import Storage
from marketplace.tools import MarketplaceTools

st.set_page_config(page_title='VuCar Marketplace Agent',page_icon='🏍️',layout='wide')
st.title('🏍️ Marketplace Agent')
st.caption('Local demo · DeepSeek live model when configured · Phone numbers are never shared by the agent')
if 'runtime' not in st.session_state:
    st.session_state.runtime=Runtime()
if 'conversation_id' not in st.session_state: st.session_state.conversation_id='demo-c1'
runtime=st.session_state.runtime
if runtime.model:
    st.sidebar.caption(f"Model: {getattr(runtime.model, 'model', 'custom adapter')}")
else:
    st.sidebar.warning('DeepSeek unavailable; using offline fallback')
cid=st.sidebar.text_input('Lead / conversation ID',st.session_state.conversation_id)
st.session_state.conversation_id=cid
role=st.sidebar.selectbox('Demo participant', ['buyer','seller'])
state=runtime.storage.load_state(cid) or {}
if state.get('model_error'):
    st.warning(f"{state['model_error']}. Used offline fallback for this turn.")
for msg in state.get('recent_messages',[]):
    with st.chat_message(msg['sender'] if msg['sender'] in ('user','assistant') else 'user'):
        st.write(f"**{msg['sender']}** · {msg['text']}")
if answer:=st.chat_input('Nhập tin nhắn…'):
    result=runtime.invoke({'conversation_id':cid,'message_id':f'{cid}-{state.get("turn",0)+1}','sender':role,'text':answer})
    st.rerun()
state=runtime.storage.load_state(cid) or {}
if state.get('last_response'):
    with st.chat_message('assistant'): st.write(state['last_response'])
if state.get('search_results'):
    st.subheader('Tin đăng phù hợp'); st.dataframe(state['search_results'],hide_index=True,use_container_width=True)
with st.expander('Lead state and events'):
    st.json(state)
    st.json(runtime.storage.events(cid))
with st.expander('Feedback for last turn'):
    correction=st.text_input('Correction (optional)'); outcome=st.selectbox('Outcome',['unknown','booked','closed','dropped'])
    if st.button('Save feedback'):
        runtime.tools.log_event(cid,{'type':'FEEDBACK','turn':state.get('turn'),'correction':correction,'outcome':outcome,'state_ref':cid})
        st.success('Feedback saved')

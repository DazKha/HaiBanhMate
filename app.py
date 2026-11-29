"""Small local Streamlit chat for the marketplace lead graph."""
import uuid
import streamlit as st
from marketplace.deepseek import load_env_file
load_env_file()
from marketplace.graph import Runtime

st.set_page_config(page_title='VuCar Marketplace Agent',page_icon='🏍️',layout='wide')
st.title('🏍️ Marketplace Agent')
st.caption('Buyer/seller demo · Direct chat and appointment records are local simulations.')
if 'runtime' not in st.session_state: st.session_state.runtime=Runtime()
if 'conversation_id' not in st.session_state: st.session_state.conversation_id='demo-c1'
runtime=st.session_state.runtime
if runtime.model: st.sidebar.caption(f"Model: {getattr(runtime.model,'model','configured model')}")
else: st.sidebar.warning("Model unavailable: configure DEEPSEEK_API_KEY to process chat")
cid=st.sidebar.text_input('Lead / conversation ID',st.session_state.conversation_id)
st.session_state.conversation_id=cid
role=st.sidebar.selectbox('Demo participant',['buyer','seller'])
state=runtime.get_state(cid) or {}
if state.get('model_error'): st.warning(f"{state['model_error']}; this turn was saved without applying unverified changes.")

for msg in state.get('recent_messages',[]):
    speaker='assistant' if msg.get('sender')=='agent' else ('user' if msg.get('sender') in {'buyer','seller'} else 'assistant')
    with st.chat_message(speaker):
        audience='shared channel' if msg.get('audience')=='shared_channel' else msg.get('audience','assistant')
        st.caption(f"{msg.get('sender')} · {audience}")
        st.write(msg.get('text',''))

if answer:=st.chat_input('Nhập tin nhắn…'):
    runtime.invoke({'conversation_id':cid,'message_id':uuid.uuid4().hex,'sender':role,'text':answer,'channel_id':state.get('channel_id')})
    st.rerun()

state=runtime.get_state(cid) or {}
if state.get('last_search_results'):
    st.subheader('Tin đăng gần nhất')
    st.dataframe(state['last_search_results'],hide_index=True,use_container_width=True)
if state.get('active_listing'):
    st.caption(f"Tin đang trao đổi: {state['active_listing'].get('listing_id')} · seller {state['active_listing'].get('seller_id')}")
if state.get('channel_id'): st.success(f"Shared chat: {state['channel_id']}")
if state.get('pending_proposal'): st.info(f"Đề xuất lịch: {state['pending_proposal']['time']} · {state['pending_proposal']['place']} · {state['pending_proposal']['status']}")
if state.get('booking_id'): st.success(f"Viewing booked: {state['booking_id']}")

with st.expander('Lead state and events'):
    st.json(state)
    st.json(runtime.storage.events(cid))
    pending=runtime.storage.conn.execute("SELECT id,listing_id,reason,evidence FROM handoffs WHERE conversation_id=? AND status='pending'",(cid,)).fetchall()
    for item in pending:
        st.write(f"Pending review #{item['id']} · {item['listing_id']} · {item['reason']}")
        if st.button(f"Mark review complete #{item['id']}",key=f"resolve-{item['id']}"):
            runtime.resolve_handoff(cid,item['id'],'Reviewed by local demo operator')
            st.rerun()

with st.expander('Feedback for latest turn'):
    correction=st.text_input('Correction (optional)'); outcome=st.selectbox('Reported outcome',['unknown','booked','closed','dropped'])
    if st.button('Save feedback'):
        runtime.record_feedback(cid,correction,outcome)
        st.success('Feedback saved with turn, state version, and action.')

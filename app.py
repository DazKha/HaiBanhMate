"""Guided local demo for the VuCar marketplace agent."""

import uuid

import streamlit as st

from marketplace.deepseek import load_env_file
from marketplace.graph import Runtime
from marketplace.ui import journey_steps, listing_cards, visible_messages, price_gap

load_env_file()
st.set_page_config(page_title='VuCar · Demo', page_icon='🏍️', layout='wide', initial_sidebar_state='collapsed')

if 'runtime' not in st.session_state:
    st.session_state.runtime = Runtime()
if 'conversation_id' not in st.session_state:
    st.session_state.conversation_id = 'demo-c1'

runtime = st.session_state.runtime


def choose_scenario():
    st.session_state.conversation_id = st.session_state.scenario

st.title('VuCar')
st.caption('Trợ lý mua bán xe máy · Bản demo tương tác với người mua và người bán')
header_left, header_middle, header_right = st.columns([1.2, 1.7, 1], vertical_alignment='bottom')
with header_left:
    st.selectbox('Kịch bản', ['demo-c1', 'demo-c2', 'demo-c3', 'demo-happy'], key='scenario', on_change=choose_scenario)
with header_middle:
    cid = st.text_input('Cuộc trò chuyện', key='conversation_id', help='Dùng demo-c1, demo-c2, demo-c3 hoặc một ID mới để bắt đầu.')
with header_right:
    st.caption('Dữ liệu, kết nối và lịch hẹn được mô phỏng tại máy này.')

state = runtime.get_state(cid) or {}
role = 'buyer'
journey_col, chat_col, context_col = st.columns([1.2, 3.4, 1.7], gap='large')

with journey_col:
    st.subheader('Hành trình')
    for number, step in enumerate(journey_steps(state), 1):
        symbol = {'done': '✓', 'current': '●', 'upcoming': '○'}[step['status']]
        with st.container(border=step['status'] == 'current'):
            st.markdown(f"**{symbol} {number:02d} · {step['label']}**")
            if step['status'] == 'current':
                st.caption('Bước hiện tại')
    st.caption(f"Trạng thái lead: {state.get('lead_stage', 'new').replace('_', ' ')}")

with chat_col:
    top_left, top_right = st.columns([2, 1], vertical_alignment='bottom')
    with top_left:
        st.subheader('Trò chuyện')
    with top_right:
        role = st.selectbox('Đang dùng vai', ['buyer', 'seller'], format_func=lambda value: 'Người mua' if value == 'buyer' else 'Người bán')
    st.caption('Chọn vai để gửi tin nhắn và xem nội dung dành cho người tham gia đó.')
    if not state.get('recent_messages'):
        st.info('Bắt đầu bằng nhu cầu tìm xe, câu hỏi về tin đăng hoặc đề xuất xem xe.', title='Bắt đầu cuộc trò chuyện')
    for msg in visible_messages(state, role):
        sender = msg.get('sender')
        with st.chat_message('assistant' if sender == 'agent' else 'user', avatar=':material/smart_toy:' if sender == 'agent' else ':material/person:'):
            audience = msg.get('audience')
            label = 'Trợ lý' if sender == 'agent' else ('Người mua' if sender == 'buyer' else 'Người bán')
            visibility = 'Kênh chung' if audience == 'shared_channel' else 'Riêng với trợ lý' if sender != 'agent' else f'Gửi cho {"người mua" if audience == "buyer" else "người bán"}'
            st.caption(f'{label} · {visibility}')
            st.write(msg.get('text', ''))

    cards = listing_cards(state)
    if cards:
        st.markdown('#### Xe vừa tìm được')
        for card in cards[:6]:
            with st.container(border=True):
                st.markdown(f"**{card['title']} · {card['year']}**")
                st.write(f"{card['price']}  ·  {card['odo']}  ·  {card['location']}")
                availability = 'Còn bán' if card['available'] is True else 'Đã bán' if card['available'] is False else 'Chưa rõ tình trạng'
                st.caption(f"Mã tin {card['listing_id']} · {availability} · Giấy tờ: {card['paperwork']}")
    if answer := st.chat_input(f'Nhắn với vai {"người mua" if role == "buyer" else "người bán"}…'):
        runtime.invoke({'conversation_id': cid, 'message_id': uuid.uuid4().hex, 'sender': role,
                        'text': answer, 'channel_id': state.get('channel_id')})
        st.rerun()

with context_col:
    st.subheader('Tình trạng hiện tại')
    if state.get('model_error'):
        st.warning(f"Lượt này đã lưu nhưng mô hình chưa xử lý được: {state['model_error']}", title='Cần thử lại')
    elif not runtime.model:
        st.warning('Cần cấu hình DEEPSEEK_API_KEY để xử lý tin nhắn mới.', title='Mô hình chưa sẵn sàng')
    active = state.get('active_listing') or {}
    with st.container(border=True):
        st.caption('TIN ĐANG XEM')
        if active:
            st.markdown(f"**{active.get('brand', '')} {active.get('model', '')} · {active.get('year', 'Chưa rõ')}**")
            st.caption(f"Mã tin {active.get('listing_id', 'Chưa rõ')}")
        else:
            st.write('Chưa chọn xe')
    if gap := price_gap(state):
        st.info(gap, title='Chênh lệch giá')
    action = state.get('next_best_action') or {}
    if action:
        with st.container(border=True):
            st.caption('BƯỚC TIẾP THEO')
            st.write(action.get('reason') or action.get('type', 'Chưa rõ'))
    proposal = state.get('pending_proposal')
    if proposal:
        st.info(f"{proposal.get('time', 'Chưa rõ giờ')} · {proposal.get('place', 'Chưa rõ địa điểm')}", title='Đề xuất xem xe')
        confirmations = state.get('pending_confirmations') or {}
        st.caption('Xác nhận: ' + ', '.join(f"{name}: {item.get('status', 'chưa rõ')}" for name, item in confirmations.items()))
    if state.get('channel_id'):
        st.success('Đã mở kênh trò chuyện chung', title='Đã kết nối')
    if state.get('booking_id'):
        st.success(f"Mã lịch hẹn: {state['booking_id']}", title='Đã đặt lịch xem xe')
    unresolved = [risk for risk in state.get('risks', []) if risk.get('status') in {'pending_review', 'reported'}]
    if unresolved:
        st.warning(f'{len(unresolved)} vấn đề cần làm rõ', title='Cần kiểm tra')

    with st.expander('Vì sao? · Dữ liệu cho người đánh giá'):
        st.caption('Bản demo dùng vai giả lập. Lịch sử nhập từ nguồn không tự chứng minh có kênh chung.')
        st.markdown('**Lý do và bằng chứng**')
        st.json(action or {})
        st.markdown('**Trạng thái lead**')
        st.json(state)
        st.markdown('**Sự kiện đã lưu**')
        st.json(runtime.storage.events(cid))
        pending = runtime.storage.conn.execute(
            "SELECT id,listing_id,reason,evidence FROM handoffs WHERE conversation_id=? AND status='pending'", (cid,)
        ).fetchall()
        for item in pending:
            st.write(f"Cần kiểm tra #{item['id']} · {item['listing_id']} · {item['reason']}")
            if st.button(f"Đánh dấu đã kiểm tra #{item['id']}", key=f"resolve-{item['id']}"):
                runtime.resolve_handoff(cid, item['id'], 'Reviewed by local demo operator')
                st.rerun()
        st.markdown('**Phản hồi về lượt cuối**')
        correction = st.text_input('Điều chỉnh (không bắt buộc)')
        outcome = st.selectbox('Kết quả được báo lại', ['unknown', 'booked', 'closed', 'dropped'])
        if st.button('Lưu phản hồi'):
            runtime.record_feedback(cid, correction, outcome)
            st.success('Đã lưu phản hồi cùng lượt, trạng thái và hành động.')

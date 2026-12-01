"""Guided local demo for the VuCar marketplace agent."""

import uuid

import streamlit as st

from marketplace.deepseek import load_env_file
from marketplace.graph import Runtime
from marketplace.ui import activity_items, journey_steps, listing_cards, visible_messages, price_gap

load_env_file()
st.set_page_config(page_title='VuCar · Demo', page_icon='🏍️', layout='wide', initial_sidebar_state='collapsed')

if 'runtime' not in st.session_state:
    st.session_state.runtime = Runtime()
SCENARIOS = ['c1', 'c2', 'c3', 'happy']
scenario_labels = {'c1':'c1 · Hội thoại giá xe','c2':'c2 · Giấy tờ','c3':'c3 · Kết nối','happy':'Happy path'}


def apply_url_run():
    scenario = st.query_params.get('scenario')
    run_id = st.query_params.get('run')
    if scenario in SCENARIOS and run_id:
        st.session_state.scenario = scenario
        st.session_state.run_id = run_id
        st.session_state.conversation_id = f'demo-{scenario}-{run_id}'


if 'conversation_id' not in st.session_state:
    apply_url_run()
if ('conversation_id' not in st.session_state or
        st.session_state.get('scenario') not in SCENARIOS or
        not st.session_state.get('run_id')):
    st.session_state.scenario = 'c1'
    st.session_state.run_id = uuid.uuid4().hex[:12]
    st.session_state.conversation_id = f'demo-c1-{st.session_state.run_id}'
    st.query_params['scenario'] = 'c1'
    st.query_params['run'] = st.session_state.run_id

runtime = st.session_state.runtime


def choose_scenario():
    st.session_state.run_id = uuid.uuid4().hex[:12]
    st.session_state.conversation_id = f"demo-{st.session_state.scenario}-{st.session_state.run_id}"
    st.query_params['scenario'] = st.session_state.scenario
    st.query_params['run'] = st.session_state.run_id


def start_fresh_run():
    choose_scenario()

hero_title, hero_label = st.columns([4, 1], vertical_alignment='center')
with hero_title:
    st.title('VuCar')
    st.caption('Trợ lý mua bán xe máy · Trải nghiệm hành trình tìm xe đến hẹn xem')
with hero_label:
    st.badge('Bản demo tương tác', icon=':material/auto_awesome:', color='green')

with st.container(border=True):
    header_left, header_middle, header_right = st.columns([2, 1.15, 1.35], vertical_alignment='bottom', gap='large')
    with header_left:
        st.selectbox('Kịch bản', SCENARIOS,
                     format_func=lambda value: scenario_labels[value],
                     key='scenario', on_change=choose_scenario)
    with header_middle:
        st.button('Bắt đầu lượt thử mới', on_click=start_fresh_run, width='stretch', icon=':material/replay:')
    with header_right:
        st.caption(f"Lượt thử `{st.session_state.run_id}`")
        st.caption('Dữ liệu và hành động được mô phỏng tại máy này.')

cid = st.session_state.conversation_id
source_cid = st.session_state.scenario
if source_cid in {'c1', 'c2', 'c3'}:
    runtime.ensure_demo_context(cid, source_cid)
state = runtime.get_state(cid) or {}
role = 'buyer'
st.space('small')
journey_title, journey_stage = st.columns([3, 1], vertical_alignment='center')
with journey_title:
    st.subheader('Hành trình mua xe')
with journey_stage:
    st.caption(f"Trạng thái: {state.get('lead_stage', 'new').replace('_', ' ')}")
steps = journey_steps(state)
with st.grid(4, min_column_width=190, gap='medium') as journey_grid:
    for number, step in enumerate(steps, 1):
        with journey_grid.cell():
            with st.container(border=True, height='stretch'):
                icon = {'done': ':material/check_circle:', 'current': ':material/radio_button_checked:', 'upcoming': ':material/radio_button_unchecked:'}[step['status']]
                st.badge('Hoàn tất' if step['status'] == 'done' else 'Đang thực hiện' if step['status'] == 'current' else 'Sắp tới',
                         icon=icon, color='green' if step['status'] == 'done' else 'blue' if step['status'] == 'current' else 'gray')
                st.markdown(f"### {number:02d} · {step['label']}")

st.space('small')
st.subheader('Hai phía của cuộc trao đổi')
st.caption('Mỗi bên có cuộc trò chuyện riêng với trợ lý. Tin kênh chung chỉ xuất hiện sau khi kết nối thành công.')


def render_lane(lane_role, title):
    st.markdown(f'### {title}')
    st.badge('Kênh chung đã mở' if state.get('channel_id') else 'Riêng với trợ lý',
             icon=':material/forum:' if state.get('channel_id') else ':material/lock:',
             color='green' if state.get('channel_id') else 'gray')
    with st.container(border=True, height=510, autoscroll=True):
        messages = visible_messages(state, lane_role)
        empty_state = st.empty()
        if not messages:
            empty_state.info('Chưa có tin nhắn cho vai này.', title='Sẵn sàng trao đổi')
        for msg in messages:
            sender = msg.get('sender')
            audience = msg.get('audience')
            bubble_side = 'user' if sender == lane_role else 'assistant'
            avatar = ':material/smart_toy:' if sender == 'agent' else ':material/person:'
            with st.chat_message(bubble_side, avatar=avatar):
                sender_label = 'Trợ lý' if sender == 'agent' else 'Người mua' if sender == 'buyer' else 'Người bán'
                visibility = ('Bối cảnh lịch sử · người nhận giả định' if audience == 'demo_history' and sender == 'agent' else
                              'Bối cảnh lịch sử' if audience == 'demo_history' else
                              'Kênh chung' if audience == 'shared_channel' else 'Riêng với trợ lý')
                st.caption(f'{sender_label} · {visibility}')
                st.write(msg.get('text', ''))
        pending_slot = st.empty()
    answer = st.chat_input(f'Nhắn với vai {title.lower()}…', key=f'{lane_role}_input', submit_mode='disable')
    return answer, pending_slot, empty_state


buyer_col, seller_col = st.columns(2, gap='large')
with buyer_col:
    buyer_answer, buyer_pending, buyer_empty = render_lane('buyer', 'Người mua')
with seller_col:
    seller_answer, seller_pending, seller_empty = render_lane('seller', 'Người bán')

if buyer_answer or seller_answer:
    sender, answer, pending_slot, empty_state = (
        ('buyer', buyer_answer, buyer_pending, buyer_empty) if buyer_answer else
        ('seller', seller_answer, seller_pending, seller_empty)
    )
    empty_state.empty()
    with pending_slot.container():
        with st.chat_message('user', avatar=':material/person:'):
            st.caption(f'{"Người mua" if sender == "buyer" else "Người bán"} · Vừa gửi')
            st.write(answer)
        with st.chat_message('assistant', avatar=':material/smart_toy:'):
            with st.status(':shimmer[Đang soạn câu trả lời…]', type='compact'):
                runtime.invoke({'conversation_id': cid, 'message_id': uuid.uuid4().hex, 'sender': sender,
                                'text': answer, 'channel_id': state.get('channel_id')})
    st.rerun()

st.space('small')
st.subheader('Hoạt động của agent')
events = runtime.storage.events(cid)
activity = activity_items(events)
if activity:
    with st.grid(4, min_column_width=190, gap='medium') as activity_grid:
        for item in activity:
            with activity_grid.cell():
                with st.container(border=True, height='stretch'):
                    st.badge(item['label'], icon=':material/bolt:', color='blue')
                    st.caption(item['detail'])
else:
    st.caption('Các lần tìm xe, chuyển lời, kết nối và đặt lịch sẽ xuất hiện ở đây.')

cards = listing_cards(state)
if cards:
    st.subheader('Xe phù hợp vừa tìm được')
    with st.grid(3, min_column_width=220, gap='medium') as grid:
        for card in cards[:6]:
            with grid.cell():
                with st.container(border=True, height='stretch'):
                    st.badge('Còn bán' if card['available'] is True else 'Đã bán' if card['available'] is False else 'Chưa rõ tình trạng',
                             color='green' if card['available'] is True else 'red' if card['available'] is False else 'gray')
                    st.markdown(f"### {card['title']}")
                    st.caption(f"Đời {card['year']} · Mã tin {card['listing_id']}")
                    st.markdown(f"**{card['price']}**")
                    st.write(f"ODO {card['odo']}  ·  {card['location']}")
                    paperwork_label = {'ready': 'Sẵn sàng', 'pending_original_record': 'Đang chờ hồ sơ gốc'}.get(card['paperwork'], card['paperwork'])
                    st.caption(f"Giấy tờ: {paperwork_label}")

st.caption('Lịch sử mẫu là bối cảnh demo; chỉ kênh được tạo thành công mới là chat chung.')
context_col = st.container(border=True)
with context_col:
    st.subheader('Tóm tắt lead')
    st.caption('Thông tin và hành động được ghi nhận trong lượt thử này')
    if state.get('storage_error'):
        st.warning(f"Lượt này chưa lưu được dữ liệu xử lý: {state['storage_error']}", title='Lỗi lưu trữ')
    elif state.get('model_error'):
        st.warning(f"Lượt này đã lưu nhưng mô hình chưa xử lý được: {state['model_error']}", title='Cần thử lại')
    elif not runtime.model:
        st.warning('Cần cấu hình DEEPSEEK_API_KEY để xử lý tin nhắn mới.', title='Mô hình chưa sẵn sàng')
    active = state.get('active_listing') or {}
    with st.container(border=True):
        st.badge('Tin đang trao đổi', icon=':material/two_wheeler:', color='blue')
        if active:
            st.markdown(f"### {active.get('brand', '')} {active.get('model', '')}")
            st.write(f"Đời {active.get('year', 'Chưa rõ')} · Mã tin {active.get('listing_id', 'Chưa rõ')}")
        else:
            st.markdown('### Chưa chọn xe')
            st.caption('Xe được chọn sẽ hiện ở đây sau khi người mua xác nhận.')
    if gap := price_gap(state):
        st.info(gap, title='Chênh lệch giá')
    action = state.get('next_best_action') or {}
    if action:
        with st.container(border=True):
            st.badge('Bước tiếp theo', icon=':material/arrow_forward:', color='green')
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

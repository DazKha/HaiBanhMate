"""Guided local demo for HaiBanhMate, a Vucar assignment prototype."""

import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import streamlit as st

from marketplace.deepseek import load_env_file
from marketplace.graph import Runtime
from marketplace.ui import activity_items, journey_steps, listing_cards, visible_messages, price_gap

load_env_file()
st.set_page_config(page_title='HaiBanhMate · Bản demo', page_icon='🏍️', layout='wide', initial_sidebar_state='collapsed')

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


def send_local_message(sender, text):
    """Quick actions use the same envelope and semantic extraction as chat."""
    current = runtime.get_state(cid) or {}
    runtime.invoke({'conversation_id': cid, 'message_id': uuid.uuid4().hex, 'sender': sender,
                    'text': text, 'channel_id': current.get('channel_id')})
    st.rerun()


def choose_scenario():
    st.session_state.run_id = uuid.uuid4().hex[:12]
    st.session_state.conversation_id = f"demo-{st.session_state.scenario}-{st.session_state.run_id}"
    st.query_params['scenario'] = st.session_state.scenario
    st.query_params['run'] = st.session_state.run_id


def start_fresh_run():
    choose_scenario()

hero_title, hero_label = st.columns([4, 1], vertical_alignment='center')
with hero_title:
    st.title('HaiBanhMate')
    st.caption('Trợ lý đồng hành mua bán xe máy · Bản mẫu độc lập trong bài đánh giá Vucar')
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
active = state.get('active_listing') or {}
transcript = runtime.storage.get_conversation_history(cid)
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

active = state.get('active_listing') or {}
current_offer = state.get('current_offer') or runtime.storage.latest_offer(cid, active.get('listing_id'))
price_agreement = state.get('current_price_agreement') or runtime.storage.current_price_agreement(cid, active.get('listing_id'))
proposal = state.get('pending_proposal') or runtime.tools.current_proposal(cid)
coordination_tasks = runtime.storage.coordination_tasks(cid, listing_id=active.get('listing_id')) if active else []
pending_tasks = [task for task in coordination_tasks if task.get('status') == 'pending']
pending_handoffs = runtime.storage.conn.execute(
    "SELECT id,listing_id,reason FROM handoffs WHERE conversation_id=? AND status='pending'", (cid,)
).fetchall()
consents = state.get('channel_consents') or {}
missing_consent = [who for who in ('buyer', 'seller') if consents.get(who, {}).get('status') != 'granted'] if active else []
confirmations = state.get('pending_confirmations') or {}
missing_confirmations = [who for who in ('buyer', 'seller') if proposal and confirmations.get(who, {}).get('proposal_id') != proposal.get('proposal_id')]
if state.get('booking_id'):
    deal_status = 'Booking confirmed'
    blocker, next_actor = 'Không còn blocker cho lịch đã đặt', 'Hai bên'
elif pending_handoffs:
    deal_status = 'Review needed'
    blocker, next_actor = pending_handoffs[0]['reason'], 'Người vận hành demo'
elif missing_consent and state.get('connection_request'):
    deal_status = 'Consent required'
    blocker, next_actor = 'Cần đồng ý mở chat marketplace cho đúng tin', ', '.join(missing_consent)
elif proposal and missing_confirmations:
    deal_status = 'Awaiting confirmation'
    blocker, next_actor = 'Chờ xác nhận đề xuất hiện tại', ', '.join(missing_confirmations)
elif current_offer and current_offer.get('status') == 'seller_countered' and not current_offer.get('buyer_response_status'):
    deal_status = 'Waiting for buyer'
    blocker, next_actor = f"Người bán đề nghị {current_offer.get('counter_amount_vnd', 0) / 1_000_000:g} triệu ₫", 'Người mua'
elif price_agreement and price_agreement.get('price_agreement_status') == 'agreed':
    deal_status = 'Price agreed'
    blocker, next_actor = 'Hai bên đã thống nhất giá; có thể bàn bước tiếp theo', 'Hai bên'
elif current_offer and current_offer.get('buyer_response_status') in {'buyer_accepted_counter', 'buyer_declined_counter'}:
    deal_status = 'Waiting for seller'
    blocker, next_actor = 'Đã chuyển phản hồi của người mua trong demo', 'Người bán'
elif current_offer and current_offer.get('status') in {'awaiting_seller', 'seller_acknowledged'}:
    deal_status = 'Waiting for seller'
    blocker, next_actor = 'Đề nghị giá đang chờ phản hồi', 'Người bán'
elif pending_tasks:
    task = pending_tasks[-1]
    deal_status = 'Waiting for seller' if task['target_participant'] == 'seller' else 'Waiting for buyer'
    blocker, next_actor = task['task_type'].replace('_', ' '), task['target_participant']
elif proposal:
    deal_status = 'Viewing proposed'
    blocker, next_actor = 'Đề xuất chưa phải lịch đã đặt', 'Hai bên'
elif price_agreement and price_agreement.get('price_agreement_status') == 'superseded':
    deal_status = 'Price changed'
    blocker, next_actor = 'Mức giá cũ đã được thay bằng đề nghị mới', 'Người mua và người bán'
else:
    deal_status = (state.get('lead_stage') or 'new').replace('_', ' ').title()
    blocker, next_actor = 'Chưa có blocker đã ghi nhận', 'Người mua'

with st.container(border=True):
    st.subheader('Thỏa thuận hiện tại')
    identity = f"{active.get('brand', '')} {active.get('model', '')} · {active.get('listing_id', '')}" if active else 'Chưa chọn xe'
    details = runtime.tools.get_listing_detail(active['listing_id']) if active.get('listing_id') else {}
    top = st.columns([2, 1, 1, 1, 1, 1], gap='medium')
    top[0].markdown(f"**Xe**\n\n{identity}")
    top[1].markdown(f"**Giá đăng**\n\n{details.get('price_vnd', 0) / 1_000_000:g} triệu ₫" if details else '**Giá đăng**\n\nChưa rõ')
    top[2].markdown(f"**Đề nghị mua**\n\n{current_offer.get('amount_vnd', 0) / 1_000_000:g} triệu ₫" if current_offer else '**Đề nghị mua**\n\nChưa có')
    top[3].markdown(f"**Giá người bán đưa lại**\n\n{current_offer.get('counter_amount_vnd', 0) / 1_000_000:g} triệu ₫" if current_offer and current_offer.get('counter_amount_vnd') else '**Giá người bán đưa lại**\n\nChưa có')
    if price_agreement:
        agreement_amount = price_agreement.get('agreed_price_vnd')
        agreement_status = 'Đã thống nhất' if price_agreement.get('price_agreement_status') == 'agreed' else 'Đã thay đổi'
        top[4].markdown(f"**Giá đã thống nhất**\n\n{agreement_amount / 1_000_000:g} triệu ₫ · {agreement_status}" if agreement_amount else '**Giá đã thống nhất**\n\nChưa có')
    else:
        top[4].markdown('**Giá đã thống nhất**\n\nChưa có')
    top[5].markdown(f"**Trạng thái**\n\n{deal_status}")
    bottom = st.columns([2, 1], gap='medium')
    bottom[0].caption(f"Blocker: {blocker}")
    bottom[1].caption(f"Bước kế tiếp: {next_actor}")

st.space('small')
st.subheader('Hai phía của cuộc trao đổi')
st.caption('Mỗi bên có cuộc trò chuyện riêng với trợ lý. Tin kênh chung chỉ xuất hiện sau khi kết nối thành công.')


def render_lane(lane_role, title):
    st.markdown(f'### {title}')
    st.badge('Kênh chung đã mở' if state.get('channel_id') else 'Riêng với trợ lý',
             icon=':material/forum:' if state.get('channel_id') else ':material/lock:',
             color='green' if state.get('channel_id') else 'gray')
    with st.container(border=True, height=510, autoscroll=False):
        messages = visible_messages(transcript, lane_role)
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
st.subheader('Tác vụ nhanh')
st.caption('Các thao tác này gửi tin nhắn qua cùng bộ trích xuất ngữ nghĩa và kiểm tra quyền như chat thường.')
buyer_actions, seller_actions = st.columns(2, gap='large')
with buyer_actions:
    st.markdown('#### Người mua')
    if active:
        if st.button('Hỏi tình trạng giấy tờ', key=f'paperwork-{cid}', width='stretch'):
            send_local_message('buyer', f"Mình muốn hỏi người bán tin {active['listing_id']}: giấy tờ gốc đã sẵn sàng chưa? Hỏi người bán giúp mình.")
        if st.button('Xin mở chat marketplace', key=f'connect-{cid}', width='stretch'):
            send_local_message('buyer', f"Mình đồng ý mở chat marketplace trực tiếp cho tin {active['listing_id']}; nhờ hỏi người bán có đồng ý mở kênh này không.")
        with st.form(f'offer-form-{cid}'):
            offer_millions = st.number_input('Đề nghị giá (triệu ₫)', min_value=1, max_value=2000, value=20, step=1)
            if st.form_submit_button('Chuyển đề nghị cho người bán', width='stretch'):
                send_local_message('buyer', f"Mình muốn thương lượng {offer_millions} triệu cho tin {active['listing_id']}; hãy chuyển đề nghị này cho người bán.")
        if (current_offer and current_offer.get('status') == 'seller_countered'
                and not current_offer.get('buyer_response_status') and current_offer.get('counter_amount_vnd')):
            counter = current_offer['counter_amount_vnd']
            if st.button(f'Chấp nhận mức {counter / 1_000_000:g} triệu của người bán', key=f'accept-counter-{cid}', width='stretch'):
                send_local_message('buyer', f"Mình đồng ý mức người bán vừa đề nghị là {counter / 1_000_000:g} triệu cho tin {active['listing_id']} để tiếp tục trao đổi; chưa xác nhận mua bán.")
        if proposal and not state.get('booking_id') and 'buyer' in missing_confirmations and state.get('channel_id'):
            if st.button('Xác nhận lịch xem hiện tại', key=f'buyer-confirm-{cid}', width='stretch'):
                send_local_message('buyer', f"Mình xác nhận xem tin {proposal['listing_id']} lúc {proposal['time']} tại {proposal['place']}.")
        with st.form(f'viewing-form-{cid}'):
            local_now = datetime.now(ZoneInfo('Asia/Ho_Chi_Minh'))
            view_date = st.date_input('Ngày xem xe', value=local_now.date() + timedelta(days=1), min_value=local_now.date())
            view_time = st.time_input('Giờ xem xe', value=datetime.strptime('10:00', '%H:%M').time())
            view_place = st.text_input('Địa điểm', placeholder='Ví dụ: Quán cà phê A')
            if st.form_submit_button('Đề xuất lịch xem', width='stretch') and view_place.strip():
                iso_time = f"{view_date.isoformat()}T{view_time.hour:02d}:{view_time.minute:02d}:00+07:00"
                send_local_message('buyer', f"Mình đề xuất xem tin {active['listing_id']} vào {iso_time} tại {view_place.strip()}.")
        if proposal and not state.get('channel_id'):
            st.caption('Cần mở chat marketplace trước khi xác nhận đề xuất xem xe.')
    else:
        st.caption('Chọn một tin đăng để mở tác vụ phù hợp.')

with seller_actions:
    st.markdown('#### Người bán')
    if price_agreement and price_agreement.get('price_agreement_status') == 'agreed':
        st.success(f"Hai bên đã thống nhất mức {price_agreement.get('agreed_price_vnd', 0) / 1_000_000:g} triệu ₫ cho tin {price_agreement.get('listing_id')}.")
        st.caption('Khi cả hai sẵn sàng, có thể mở chat trên nền tảng hoặc phối hợp hẹn xem xe.')
    elif active and current_offer and current_offer.get('status') in {'awaiting_seller', 'seller_acknowledged'}:
        amount = current_offer['amount_vnd'] / 1_000_000
        if st.button(f'Đồng ý đề nghị {amount:g} triệu', key=f'seller-accept-{cid}', width='stretch'):
            send_local_message('seller', f"Mình đồng ý đề nghị {amount:g} triệu cho tin {active['listing_id']}.")
        with st.form(f'counter-form-{cid}'):
            counter_millions = st.number_input('Mức giá người bán đề nghị lại (triệu ₫)', min_value=1, max_value=2000, value=max(1, int(amount)), step=1)
            if st.form_submit_button('Gửi mức giá khác', width='stretch'):
                send_local_message('seller', f"Mình chưa đồng ý mức {amount:g} triệu; mình đề nghị {counter_millions} triệu cho tin {active['listing_id']}.")
    elif (current_offer and current_offer.get('status') == 'seller_countered'
            and current_offer.get('buyer_response_status') == 'buyer_declined_counter'):
        original = current_offer['amount_vnd'] / 1_000_000
        st.info('Người mua chưa đồng ý mức bạn đề nghị. Bạn có thể điều chỉnh giá hoặc nhận lại đề nghị ban đầu.')
        if st.button(f'Đồng ý đề nghị ban đầu {original:g} triệu', key=f'seller-accept-original-{cid}', width='stretch'):
            send_local_message('seller', f"Mình đồng ý với đề nghị ban đầu {original:g} triệu cho tin {active['listing_id']}.")
        with st.form(f'recounter-form-{cid}'):
            revised_millions = st.number_input('Mức giá mới (triệu ₫)', min_value=1, max_value=2000,
                                               value=max(1, int(current_offer['counter_amount_vnd'] / 1_000_000)), step=1)
            if st.form_submit_button('Đề nghị lại mức giá này', width='stretch'):
                send_local_message('seller', f"Mình xin đề nghị lại {revised_millions} triệu cho tin {active['listing_id']}.")
    elif current_offer and current_offer.get('status') == 'seller_countered':
        st.info('Đã chuyển mức giá người bán đề nghị lại cho người mua. Đang chờ quyết định của người mua.')
    else:
        st.caption('Đề nghị giá từ người mua sẽ xuất hiện ở đây.')
    if proposal and not state.get('booking_id') and 'seller' in missing_confirmations and state.get('channel_id'):
        if st.button('Xác nhận lịch xem hiện tại', key=f'seller-confirm-{cid}', width='stretch'):
            send_local_message('seller', f"Mình xác nhận lịch xem tin {proposal['listing_id']} lúc {proposal['time']} tại {proposal['place']}.")
    elif proposal and not state.get('channel_id'):
        st.caption('Sau khi chat được mở, người bán có thể xác nhận đề xuất trong kênh chung.')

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

with st.expander('Bối cảnh HaiBanhMate đang ghi nhớ'):
    summary = (state.get('summary') or '').strip()
    st.write(summary if summary else 'Chưa có phần tóm tắt hội thoại cũ. Các lượt gần đây và thông tin đã xác nhận vẫn được giữ riêng.')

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
                    if st.button('Chọn tin này', key=f"select-{cid}-{card['listing_id']}", width='stretch'):
                        send_local_message('buyer', f"Mình muốn xem chi tiết tin đăng {card['listing_id']} {card['title']} đời {card['year']}.")

st.caption('Lịch sử mẫu là bối cảnh demo; chỉ tin nhắn được ghi nhận trong kênh chung mới hiển thị cho cả hai bên.')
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

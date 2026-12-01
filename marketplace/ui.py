"""Pure display mapping for the local Streamlit demo."""

from datetime import datetime, timezone


def journey_steps(state: dict) -> list[dict]:
    """Derive visible progress from recorded lead state, never from message text."""
    found = bool(state.get('last_search_results') or state.get('active_listing'))
    inspected = bool(state.get('active_listing'))
    connected = bool(state.get('channel_id'))
    booked = bool(state.get('booking_id'))
    completed = [found, inspected, connected, booked]
    labels = ['Tìm xe', 'Xem chi tiết', 'Kết nối', 'Hẹn xem xe']
    first_open = next((i for i, done in enumerate(completed) if not done), None)
    return [{'label': label, 'status': 'done' if completed[i] else 'current' if i == first_open else 'upcoming'}
            for i, label in enumerate(labels)]


def _money(value):
    if value is None:
        return 'Chưa rõ'
    millions = value / 1_000_000
    return f'{millions:g} triệu ₫'


def listing_cards(state: dict) -> list[dict]:
    """Format only listing attributes observed through this thread's tool results."""
    cards = []
    for item in state.get('last_search_results') or []:
        name = ' '.join(str(item[key]) for key in ('brand', 'model') if item.get(key)) or 'Xe chưa rõ tên'
        cards.append({
            'listing_id': item.get('listing_id', 'Chưa rõ'),
            'title': name,
            'year': item.get('year', 'Chưa rõ'),
            'price': _money(item.get('price_vnd')),
            'odo': f"{item['odo_km']:,} km" if item.get('odo_km') is not None else 'Chưa rõ',
            'location': item.get('location') or 'Chưa rõ',
            'paperwork': item.get('paperwork') or 'Chưa rõ',
            'available': item.get('available'),
        })
    return cards


def price_gap(state: dict) -> str | None:
    """Explain a known asking-price gap for the current listing only."""
    listing_id = (state.get('active_listing') or {}).get('listing_id')
    budget = (state.get('constraints') or {}).get('buyer_budget_vnd')
    match = next((item for item in state.get('last_search_results') or [] if item.get('listing_id') == listing_id), None)
    if not match or not isinstance(budget, int) or not isinstance(match.get('price_vnd'), int):
        return None
    gap = match['price_vnd'] - budget
    return f'Giá đăng cao hơn ngân sách {_money(gap)}' if gap > 0 else None


def visible_messages(history, role: str) -> list[dict]:
    """Filter a full persisted transcript by its recorded audience."""
    if isinstance(history, dict):
        # Keep the pure helper compatible with older state-only callers. The
        # Streamlit app passes Storage.get_conversation_history() directly.
        recent = list(history.get('recent_messages') or [])
        positions = {item.get('message_id'): index for index, item in enumerate(recent)}
        raw_messages = list(recent)
        raw_messages.extend(list(history.get('offer_messages') or []))
        raw_messages.extend(list(history.get('coordination_messages') or []))
    else:
        recent = []
        positions = {}
        raw_messages = list(history or [])

    ordered = []
    seen = set()
    for index, item in enumerate(raw_messages):
        message_id = item.get('message_id')
        conversation_id = item.get('conversation_id', '')
        key = (conversation_id, str(message_id)) if message_id else None
        if key and key in seen:
            continue
        if key:
            seen.add(key)
        source_position = positions.get(item.get('source_message_id'), len(recent) + index)
        ordered.append((item, (source_position, index)))

    def chronology(entry):
        message, position = entry
        raw = message.get('timestamp')
        try:
            when = datetime.fromisoformat(raw.replace('Z', '+00:00')).astimezone(timezone.utc)
        except (AttributeError, TypeError, ValueError):
            when = datetime.min.replace(tzinfo=timezone.utc)
        persisted_order = message.get('history_order')
        if isinstance(persisted_order, (int, float)):
            return 0, persisted_order, position
        return 1, when, position

    visible = []
    for message, _ in sorted(ordered, key=chronology):
        sender = message.get('sender')
        audience = message.get('audience')
        if audience == 'demo_history':
            if sender == role or (sender == 'agent' and message.get('fixture_audience') == role):
                visible.append(message)
        elif audience == 'shared_channel' or sender == role or (sender == 'agent' and audience == role):
            visible.append(message)
    return visible


def activity_items(events: list[dict], limit: int = 8) -> list[dict]:
    """Summarize durable tool and handoff events for the reviewer strip."""
    tool_labels = {
        'search_listings': 'Tìm tin đăng',
        'get_listing_detail': 'Xem chi tiết xe',
        'create_chat_bridge': 'Tạo kênh chung',
        'book_appointment': 'Đặt lịch xem xe',
    }
    items = []
    for event in events:
        kind = event.get('event_type')
        payload = event.get('payload') or {}
        coordination_labels = {
            'chat_consent': 'Yêu cầu đồng ý mở chat',
            'chat_consent_result': 'Kết quả đồng ý mở chat',
            'verification': 'Câu hỏi đã chuyển',
            'viewing_proposal': 'Đề xuất xem xe',
            'viewing_confirmation': 'Xác nhận lịch xem',
            'booking_notice': 'Đặt lịch xem xe',
            'verification_response': 'Người bán đã cập nhật',
        }
        task_type = payload.get('coordination_task_type')
        if kind == 'AGENT_ACTION' and task_type:
            key = task_type.split(':', 1)[0]
            label = coordination_labels.get(task_type, coordination_labels.get(key, 'Chuyển thông tin'))
            items.append({'label': label, 'detail': payload.get('text', 'Đã tạo tin nhắn trong demo'), 'id': event.get('id')})
        elif kind == 'STATE_UPDATE' and payload.get('action') == 'coordination_response':
            label = 'Người bán đã phản hồi' if payload.get('task_type', '').startswith('verification:') else 'Đã cập nhật trạng thái consent'
            items.append({'label': label, 'detail': payload.get('status', 'Đã ghi nhận'), 'id': event.get('id')})
        elif kind == 'STATE_UPDATE' and payload.get('action') == 'price_agreed':
            amount = payload.get('agreed_price_vnd')
            items.append({'label': 'Hai bên đã thống nhất giá',
                          'detail': f"{amount / 1_000_000:g} triệu ₫ · {payload.get('listing_id', '')}" if amount else 'Đã ghi nhận trong hội thoại',
                          'id': event.get('id')})
        elif kind == 'STATE_UPDATE' and payload.get('action') == 'seller_reaffirmed_price_agreement':
            amount = payload.get('agreed_price_vnd')
            items.append({'label': 'Người bán xác nhận lại giá',
                          'detail': f"{amount / 1_000_000:g} triệu ₫ · Đã cập nhật cho người mua" if amount else 'Đã ghi nhận',
                          'id': event.get('id')})
        elif kind == 'STATE_UPDATE' and payload.get('action') == 'price_agreement_superseded':
            items.append({'label': 'Mức giá đã thay đổi', 'detail': 'Đang chờ hai bên xác nhận mức mới', 'id': event.get('id')})
        elif kind == 'TOOL_RESULT' and payload.get('tool') in tool_labels:
            items.append({'label': tool_labels[payload['tool']], 'detail': payload.get('status') or 'Đã ghi nhận', 'id': event.get('id')})
        elif kind == 'AGENT_ACTION' and str(payload.get('message_id', '')).startswith('offer-buyer-response-'):
            items.append({'label': 'Đã chuyển quyết định giá của người mua', 'detail': 'Đã tạo tin nhắn cho người bán trong demo', 'id': event.get('id')})
        elif kind == 'AGENT_ACTION' and str(payload.get('message_id', '')).startswith('offer-response-'):
            items.append({'label': 'Đã chuyển phản hồi giá của người bán', 'detail': 'Đã tạo tin nhắn cho người mua trong demo', 'id': event.get('id')})
        elif kind == 'AGENT_ACTION' and str(payload.get('message_id', '')).startswith('offer-'):
            items.append({'label': 'Chuyển đề nghị giá', 'detail': 'Đã tạo tin nhắn cho người bán trong demo', 'id': event.get('id')})
        elif kind in {'HANDOFF', 'ESCALATION'}:
            items.append({'label': 'Chuyển kiểm tra thủ công', 'detail': payload.get('reason') or 'Cần người xử lý', 'id': event.get('id')})
    return items[-limit:]

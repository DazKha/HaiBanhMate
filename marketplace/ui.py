"""Pure display mapping for the local Streamlit demo."""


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


def visible_messages(state: dict, role: str) -> list[dict]:
    """Show participant-private turns only to their intended local demo role."""
    visible = []
    for message in state.get('recent_messages') or []:
        sender = message.get('sender')
        audience = message.get('audience')
        if audience == 'shared_channel' or (sender == role and audience != 'shared_channel') or (sender == 'agent' and audience == role):
            visible.append(message)
    return visible

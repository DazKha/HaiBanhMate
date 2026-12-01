"""Unseeded live synthetic search-to-booking run; writes observed results."""
import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from marketplace.deepseek import DeepSeekAgent, PROMPT_VERSION, load_env_file
from marketplace.graph import Runtime
from marketplace.storage import Storage


def run():
    load_env_file(str(ROOT / '.env'))
    scenario = [json.loads(line) for line in (ROOT / 'eval/synthetic_happy_path.jsonl').read_text().splitlines()]
    clock = lambda: datetime(2026, 11, 1, tzinfo=timezone.utc)
    model = DeepSeekAgent()
    steps = []
    with tempfile.TemporaryDirectory(prefix='vucar-live-journey-') as directory:
        runtime = Runtime(Storage(str(Path(directory) / 'journey.sqlite3')), model=model, clock=clock)
        try:
            for index, item in enumerate(scenario, 1):
                prior = runtime.get_state('live-journey') or {}
                state = runtime.invoke({
                    'conversation_id': 'live-journey', 'message_id': f'live-{index}',
                    'sender': item['sender'], 'text': item['text'],
                    'timestamp': '2026-11-01T09:00:00+07:00',
                    'channel_id': prior.get('channel_id'),
                })
                steps.append({
                    'step': index, 'semantic_status': state.get('semantic_status'),
                    'model_status': state.get('model_status'),
                    'lead_stage': state.get('lead_stage'),
                    'listing_id': (state.get('active_listing') or {}).get('listing_id'),
                    'action': (state.get('last_action') or {}).get('type'),
                    'tool': (state.get('tool_result') or {}).get('tool'),
                    'tool_status': (state.get('tool_result') or {}).get('status'),
                    'tool_result': (state.get('tool_result') or {}).get('result'),
                    'proposal': state.get('pending_proposal'),
                    'confirmations': state.get('pending_confirmations'),
                    'confirmation_response': state.get('confirmation_response'),
                    'assistant_reply': state.get('assistant_reply'),
                })
            final = runtime.get_state('live-journey') or {}
            result = {
                'mode': 'live-deepseek-unseeded', 'prompt_version': PROMPT_VERSION,
                'harness_seeded_steps': [], 'steps': steps,
                'lead_stage': final.get('lead_stage'),
                'channel_present': bool(final.get('channel_id')),
                'booking_present': bool(final.get('booking_id')),
                'booking_rows': runtime.storage.count('bookings'),
                'provider_calls': model.metrics['calls'],
                'passed': bool(final.get('booking_id') and runtime.storage.count('bookings') == 1),
            }
        finally:
            runtime.close()
    (ROOT / 'eval/live_journey_results.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return result


if __name__ == '__main__':
    if not run()['passed']:
        sys.exit(2)

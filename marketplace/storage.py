import json, sqlite3
from pathlib import Path

class Storage:
    def __init__(self, path='marketplace.sqlite3'):
        self.path = path
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript('''
        CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, conversation_id TEXT, event_type TEXT, payload TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS bridges(channel_id TEXT PRIMARY KEY, conversation_id TEXT, buyer_id TEXT, seller_id TEXT, listing_id TEXT, idem_key TEXT UNIQUE);
        CREATE TABLE IF NOT EXISTS bookings(booking_id TEXT PRIMARY KEY, channel_id TEXT, conversation_id TEXT, listing_id TEXT, time TEXT, place TEXT, idem_key TEXT UNIQUE);
        CREATE TABLE IF NOT EXISTS confirmations(conversation_id TEXT, participant TEXT, proposal TEXT, PRIMARY KEY(conversation_id, participant));
        CREATE TABLE IF NOT EXISTS leads(conversation_id TEXT PRIMARY KEY, state TEXT, summary TEXT DEFAULT '');
        ''')
        self.conn.commit()
    def count(self, table): return self.conn.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]
    def event(self, conversation_id, event_type, payload):
        self.conn.execute('INSERT INTO events(conversation_id,event_type,payload) VALUES(?,?,?)',(conversation_id,event_type,json.dumps(payload,ensure_ascii=False)))
        self.conn.commit()
    def events(self, conversation_id):
        return [dict(r) for r in self.conn.execute('SELECT * FROM events WHERE conversation_id=? ORDER BY id',(conversation_id,))]
    def save_state(self, conversation_id, state):
        self.conn.execute('INSERT INTO leads(conversation_id,state) VALUES(?,?) ON CONFLICT(conversation_id) DO UPDATE SET state=excluded.state',(conversation_id,json.dumps(state,ensure_ascii=False)))
        self.conn.commit()
    def load_state(self, conversation_id):
        row=self.conn.execute('SELECT state FROM leads WHERE conversation_id=?',(conversation_id,)).fetchone()
        return json.loads(row['state']) if row else None
    def close(self): self.conn.close()

"""SQLite event and transactional action store; graph checkpoint owns lead state."""
import json, sqlite3

class Storage:
    def __init__(self,path='marketplace.sqlite3'):
        self.path=path
        self.conn=sqlite3.connect(path,check_same_thread=False,isolation_level=None)
        self.conn.row_factory=sqlite3.Row
        self.conn.execute('PRAGMA foreign_keys=ON'); self.conn.execute('PRAGMA journal_mode=WAL')
        self.conn.execute('PRAGMA busy_timeout=5000')
        self.conn.executescript('''
        CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY,conversation_id TEXT NOT NULL,event_type TEXT NOT NULL,payload TEXT NOT NULL,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE INDEX IF NOT EXISTS events_conversation ON events(conversation_id,id);
        CREATE TABLE IF NOT EXISTS consents(conversation_id TEXT NOT NULL,participant TEXT NOT NULL,status TEXT NOT NULL,source_message_id TEXT NOT NULL,listing_id TEXT NOT NULL,buyer_id TEXT NOT NULL,seller_id TEXT NOT NULL,updated_at TEXT DEFAULT CURRENT_TIMESTAMP,PRIMARY KEY(conversation_id,participant,listing_id,buyer_id,seller_id));
        CREATE TABLE IF NOT EXISTS bridges(channel_id TEXT PRIMARY KEY,conversation_id TEXT NOT NULL,buyer_id TEXT NOT NULL,seller_id TEXT NOT NULL,listing_id TEXT NOT NULL,idem_key TEXT UNIQUE NOT NULL);
        CREATE TABLE IF NOT EXISTS proposals(conversation_id TEXT PRIMARY KEY,proposal_id TEXT NOT NULL,listing_id TEXT NOT NULL,time TEXT NOT NULL,place TEXT NOT NULL,status TEXT NOT NULL,source_message_id TEXT NOT NULL,updated_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS confirmations(conversation_id TEXT NOT NULL,participant TEXT NOT NULL,proposal_id TEXT NOT NULL,source_message_id TEXT NOT NULL,PRIMARY KEY(conversation_id,participant));
        CREATE TABLE IF NOT EXISTS bookings(booking_id TEXT PRIMARY KEY,channel_id TEXT NOT NULL,conversation_id TEXT NOT NULL,listing_id TEXT NOT NULL,time TEXT NOT NULL,place TEXT NOT NULL,idem_key TEXT UNIQUE NOT NULL,status TEXT NOT NULL DEFAULT 'confirmed');
        CREATE TABLE IF NOT EXISTS handoffs(id INTEGER PRIMARY KEY,conversation_id TEXT NOT NULL,listing_id TEXT,reason TEXT NOT NULL,evidence TEXT NOT NULL,source_message_id TEXT,status TEXT NOT NULL DEFAULT 'pending',created_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS feedback(id INTEGER PRIMARY KEY,conversation_id TEXT NOT NULL,turn INTEGER,state_version INTEGER,action TEXT,correction TEXT,outcome TEXT,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS offers(id INTEGER PRIMARY KEY,conversation_id TEXT NOT NULL,listing_id TEXT NOT NULL,amount_vnd INTEGER NOT NULL,source_message_id TEXT NOT NULL,seller_id TEXT NOT NULL,idem_key TEXT UNIQUE NOT NULL,status TEXT NOT NULL DEFAULT 'awaiting_seller',seller_response_message_id TEXT,seller_response_text TEXT,counter_amount_vnd INTEGER,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
        ''')
        offer_columns={row['name'] for row in self.conn.execute('PRAGMA table_info(offers)').fetchall()}
        for name,definition in (('status',"TEXT NOT NULL DEFAULT 'awaiting_seller'"),('seller_response_message_id','TEXT'),('seller_response_text','TEXT'),('counter_amount_vnd','INTEGER')):
            if name not in offer_columns:
                self.conn.execute(f'ALTER TABLE offers ADD COLUMN {name} {definition}')
        self._migrate_consent_scope()
    def _migrate_consent_scope(self):
        """Scope legacy consent rows to their last known bridge, or archive them unused."""
        columns=self.conn.execute('PRAGMA table_info(consents)').fetchall()
        primary_key={row['name'] for row in columns if row['pk']}
        needed={'listing_id','buyer_id','seller_id'}
        if not needed.issubset({row['name'] for row in columns}):
            self.conn.execute('ALTER TABLE consents RENAME TO consents_legacy')
            self.conn.execute('''CREATE TABLE consents(
                conversation_id TEXT NOT NULL,participant TEXT NOT NULL,status TEXT NOT NULL,
                source_message_id TEXT NOT NULL,listing_id TEXT NOT NULL,buyer_id TEXT NOT NULL,
                seller_id TEXT NOT NULL,updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY(conversation_id,participant,listing_id,buyer_id,seller_id))''')
            columns=[]
        elif primary_key!={'conversation_id','participant','listing_id','buyer_id','seller_id'}:
            self.conn.execute('ALTER TABLE consents RENAME TO consents_legacy')
            self.conn.execute('''CREATE TABLE consents(
                conversation_id TEXT NOT NULL,participant TEXT NOT NULL,status TEXT NOT NULL,
                source_message_id TEXT NOT NULL,listing_id TEXT NOT NULL,buyer_id TEXT NOT NULL,
                seller_id TEXT NOT NULL,updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY(conversation_id,participant,listing_id,buyer_id,seller_id))''')
        # Legacy consent rows have no listing or participant IDs; a bridge alone
        # cannot prove that the current row still refers to its context.
    def count(self,table):
        if table not in {'events','bridges','bookings','confirmations','consents','proposals','handoffs','feedback','offers'}: raise ValueError('Unsupported table')
        return self.conn.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]
    def relay_offer(self,conversation_id,listing_id,amount_vnd,source_message_id,seller_id):
        idem_key=f'{conversation_id}:{listing_id}:{amount_vnd}'
        self.conn.execute('BEGIN IMMEDIATE')
        try:
            self.conn.execute('INSERT OR IGNORE INTO offers(conversation_id,listing_id,amount_vnd,source_message_id,seller_id,idem_key) VALUES(?,?,?,?,?,?)',
                              (conversation_id,listing_id,amount_vnd,source_message_id,seller_id,idem_key))
            row=self.conn.execute('SELECT * FROM offers WHERE idem_key=?',(idem_key,)).fetchone()
            self.conn.execute('COMMIT')
        except Exception:
            self.conn.execute('ROLLBACK')
            raise
        return dict(row)
    def latest_offer(self,conversation_id):
        row=self.conn.execute('SELECT * FROM offers WHERE conversation_id=? ORDER BY id DESC LIMIT 1',(conversation_id,)).fetchone()
        return dict(row) if row else None
    def record_offer_response(self,offer_id,status,message_id,evidence_text,counter_amount_vnd=None):
        if status not in {'seller_accepted','seller_declined','seller_countered','seller_acknowledged'}:
            raise ValueError('Unsupported offer response')
        if status=='seller_countered' and (not isinstance(counter_amount_vnd,int) or counter_amount_vnd<=0):
            raise ValueError('Counteroffer amount is required')
        cur=self.conn.execute("UPDATE offers SET status=?,seller_response_message_id=?,seller_response_text=?,counter_amount_vnd=? WHERE id=? AND (status='awaiting_seller' OR (status='seller_acknowledged' AND ?!='seller_acknowledged'))",
                              (status,message_id,evidence_text,counter_amount_vnd,offer_id,status))
        row=self.conn.execute('SELECT * FROM offers WHERE id=?',(offer_id,)).fetchone()
        return {'updated':cur.rowcount==1,'offer':dict(row) if row else None}
    def event(self,conversation_id,event_type,payload):
        return self.conn.execute('INSERT INTO events(conversation_id,event_type,payload) VALUES(?,?,?)',(conversation_id,event_type,json.dumps(payload,ensure_ascii=False,default=str))).lastrowid
    def has_message(self,conversation_id,message_id):
        return self.conn.execute("SELECT 1 FROM events WHERE conversation_id=? AND json_extract(payload,'$.message_id')=? LIMIT 1",(conversation_id,message_id)).fetchone() is not None
    def message_by_id(self,conversation_id,message_id):
        row=self.conn.execute("SELECT payload FROM events WHERE conversation_id=? AND event_type IN ('USER_MESSAGE','AGENT_ACTION') AND json_extract(payload,'$.message_id')=? ORDER BY id DESC LIMIT 1",(conversation_id,message_id)).fetchone()
        return json.loads(row['payload']) if row else None
    def events(self,conversation_id):
        rows=self.conn.execute('SELECT * FROM events WHERE conversation_id=? ORDER BY id',(conversation_id,)).fetchall()
        return [{**dict(r),'payload':json.loads(r['payload'])} for r in rows]
    def save_feedback(self,conversation_id,turn,state_version,action,correction,outcome):
        cur=self.conn.execute('INSERT INTO feedback(conversation_id,turn,state_version,action,correction,outcome) VALUES(?,?,?,?,?,?)',(conversation_id,turn,state_version,json.dumps(action,ensure_ascii=False),correction,outcome))
        self.event(conversation_id,'FEEDBACK',{'feedback_id':cur.lastrowid,'turn':turn,'state_version':state_version,'action':action,'correction':correction,'outcome':outcome})
        return cur.lastrowid
    def close(self): self.conn.close()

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
        CREATE TABLE IF NOT EXISTS offers(id INTEGER PRIMARY KEY,conversation_id TEXT NOT NULL,listing_id TEXT NOT NULL,amount_vnd INTEGER NOT NULL,source_message_id TEXT NOT NULL,seller_id TEXT NOT NULL,idem_key TEXT UNIQUE NOT NULL,status TEXT NOT NULL DEFAULT 'awaiting_seller',seller_response_message_id TEXT,seller_response_text TEXT,counter_amount_vnd INTEGER,created_at TEXT DEFAULT CURRENT_TIMESTAMP,price_agreement_status TEXT,agreed_price_vnd INTEGER,price_agreement_source_message_id TEXT,price_agreement_superseded_by_message_id TEXT,seller_reaffirmation_message_id TEXT,seller_reaffirmation_text TEXT);
        CREATE TABLE IF NOT EXISTS coordination_tasks(task_id TEXT PRIMARY KEY,conversation_id TEXT NOT NULL,task_type TEXT NOT NULL,listing_id TEXT NOT NULL,source_participant TEXT NOT NULL,target_participant TEXT NOT NULL,source_message_id TEXT NOT NULL,evidence_text TEXT NOT NULL,status TEXT NOT NULL DEFAULT 'pending',response_source_message_id TEXT,response_evidence_text TEXT,response_status TEXT,proposal_id TEXT,created_at TEXT DEFAULT CURRENT_TIMESTAMP,updated_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE INDEX IF NOT EXISTS coordination_pending ON coordination_tasks(conversation_id,listing_id,status);
        CREATE TABLE IF NOT EXISTS coordination_outbox(message_id TEXT PRIMARY KEY,conversation_id TEXT NOT NULL,task_id TEXT NOT NULL,payload TEXT NOT NULL,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
        ''')
        offer_columns={row['name'] for row in self.conn.execute('PRAGMA table_info(offers)').fetchall()}
        for name,definition in (('status',"TEXT NOT NULL DEFAULT 'awaiting_seller'"),('seller_response_message_id','TEXT'),('seller_response_text','TEXT'),('counter_amount_vnd','INTEGER'),('buyer_response_status','TEXT'),('buyer_response_message_id','TEXT'),('buyer_response_text','TEXT'),('buyer_accepted_amount_vnd','INTEGER'),('price_agreement_status','TEXT'),('agreed_price_vnd','INTEGER'),('price_agreement_source_message_id','TEXT'),('price_agreement_superseded_by_message_id','TEXT'),('seller_reaffirmation_message_id','TEXT'),('seller_reaffirmation_text','TEXT')):
            if name not in offer_columns:
                self.conn.execute(f'ALTER TABLE offers ADD COLUMN {name} {definition}')
        # Earlier builds already persisted a buyer's acceptance of a seller
        # counter. Promote that evidence into the explicit agreement milestone.
        self.conn.execute("""UPDATE offers SET price_agreement_status='agreed',
            agreed_price_vnd=counter_amount_vnd,
            price_agreement_source_message_id=buyer_response_message_id
            WHERE buyer_response_status='buyer_accepted_counter'
              AND price_agreement_status IS NULL AND counter_amount_vnd IS NOT NULL""")
        coordination_columns={row['name'] for row in self.conn.execute('PRAGMA table_info(coordination_tasks)').fetchall()}
        if 'proposal_id' not in coordination_columns:
            self.conn.execute('ALTER TABLE coordination_tasks ADD COLUMN proposal_id TEXT')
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
        if table not in {'events','bridges','bookings','confirmations','consents','proposals','handoffs','feedback','offers','coordination_tasks','coordination_outbox'}: raise ValueError('Unsupported table')
        return self.conn.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]
    def save_coordination_task(self,task,message):
        """Atomically persist one idempotent task and its local recipient message."""
        self.conn.execute('BEGIN IMMEDIATE')
        try:
            cursor=self.conn.execute('''INSERT OR IGNORE INTO coordination_tasks
                (task_id,conversation_id,task_type,listing_id,source_participant,target_participant,source_message_id,evidence_text,status,proposal_id)
                VALUES(?,?,?,?,?,?,?,?,?,?)''',(
                task['task_id'],task['conversation_id'],task['task_type'],task['listing_id'],
                task['source_participant'],task['target_participant'],task['source_message_id'],task['evidence_text'],task.get('status','pending'),task.get('proposal_id')))
            created=cursor.rowcount==1
            if created and message:
                self.conn.execute('INSERT INTO coordination_outbox(message_id,conversation_id,task_id,payload) VALUES(?,?,?,?)',
                    (message['message_id'],task['conversation_id'],task['task_id'],json.dumps(message,ensure_ascii=False,default=str)))
            row=self.conn.execute('SELECT * FROM coordination_tasks WHERE task_id=?',(task['task_id'],)).fetchone()
            outbound=self.conn.execute('SELECT payload FROM coordination_outbox WHERE task_id=?',(task['task_id'],)).fetchone()
            self.conn.execute('COMMIT')
            return {'created':created,'task':dict(row),'message':json.loads(outbound['payload']) if outbound else None}
        except Exception:
            self.conn.execute('ROLLBACK')
            raise
    def coordination_task(self,task_id):
        row=self.conn.execute('SELECT * FROM coordination_tasks WHERE task_id=?',(task_id,)).fetchone()
        return dict(row) if row else None
    def coordination_tasks(self,conversation_id,listing_id=None,status=None,task_type=None,proposal_id=None):
        query='SELECT * FROM coordination_tasks WHERE conversation_id=?'; values=[conversation_id]
        if listing_id is not None: query+=' AND listing_id=?'; values.append(listing_id)
        if status is not None: query+=' AND status=?'; values.append(status)
        if task_type is not None: query+=' AND task_type=?'; values.append(task_type)
        if proposal_id is not None: query+=' AND proposal_id=?'; values.append(proposal_id)
        query+=' ORDER BY created_at,rowid'
        return [dict(row) for row in self.conn.execute(query,values).fetchall()]
    def coordination_messages(self,conversation_id):
        rows=self.conn.execute('SELECT payload FROM coordination_outbox WHERE conversation_id=? ORDER BY rowid',(conversation_id,)).fetchall()
        return [json.loads(row['payload']) for row in rows]
    def offer_messages(self,conversation_id):
        rows=self.conn.execute('''SELECT payload FROM events WHERE conversation_id=? AND event_type='AGENT_ACTION'
            AND (json_extract(payload,'$.message_id') LIKE 'offer-%' OR json_extract(payload,'$.message_id') LIKE 'offer-response-%') ORDER BY id''',(conversation_id,)).fetchall()
        return [json.loads(row['payload']) for row in rows]
    def resolve_coordination_task(self,conversation_id,task_id,status,response_source_message_id,response_evidence_text,response_status):
        if status not in {'pending','resolved','partial','declined','ambiguous','deferred','refused','cancelled'}:
            raise ValueError('Unsupported coordination task status')
        cur=self.conn.execute('''UPDATE coordination_tasks SET status=?,response_source_message_id=?,response_evidence_text=?,response_status=?,updated_at=CURRENT_TIMESTAMP
            WHERE conversation_id=? AND task_id=? AND status IN ('pending','deferred') ''',
            (status,response_source_message_id,response_evidence_text,response_status,conversation_id,task_id))
        row=self.coordination_task(task_id)
        return {'updated':cur.rowcount==1,'task':row}
    def cancel_coordination_tasks(self,conversation_id,listing_id,task_types=None):
        query="UPDATE coordination_tasks SET status='cancelled',updated_at=CURRENT_TIMESTAMP WHERE conversation_id=? AND listing_id=? AND status='pending'"
        values=[conversation_id,listing_id]
        if task_types:
            placeholders=','.join('?' for _ in task_types)
            query+=f' AND task_type IN ({placeholders})'; values.extend(task_types)
        return self.conn.execute(query,values).rowcount
    def complete_coordination_tasks(self,conversation_id,listing_id,proposal_id,source_message_id,evidence_text):
        return self.conn.execute('''UPDATE coordination_tasks SET status='resolved',response_source_message_id=?,response_evidence_text=?,
            response_status='completed_by_booking',updated_at=CURRENT_TIMESTAMP WHERE conversation_id=? AND listing_id=? AND proposal_id=?
            AND status='pending' AND task_type IN ('viewing_proposal','viewing_confirmation')''',
            (source_message_id,evidence_text,conversation_id,listing_id,proposal_id)).rowcount
    def relay_offer(self,conversation_id,listing_id,amount_vnd,source_message_id,seller_id):
        idem_key=f'{conversation_id}:{listing_id}:{amount_vnd}'
        self.conn.execute('BEGIN IMMEDIATE')
        try:
            existing=self.conn.execute('SELECT * FROM offers WHERE idem_key=?',(idem_key,)).fetchone()
            if existing:
                self.conn.execute('COMMIT')
                return dict(existing)
            self.supersede_price_agreements(conversation_id,listing_id,source_message_id,'new_buyer_offer',except_amount_vnd=amount_vnd)
            self.conn.execute('INSERT OR IGNORE INTO offers(conversation_id,listing_id,amount_vnd,source_message_id,seller_id,idem_key) VALUES(?,?,?,?,?,?)',
                              (conversation_id,listing_id,amount_vnd,source_message_id,seller_id,idem_key))
            row=self.conn.execute('SELECT * FROM offers WHERE idem_key=?',(idem_key,)).fetchone()
            self.conn.execute('COMMIT')
        except Exception:
            self.conn.execute('ROLLBACK')
            raise
        return dict(row)
    def latest_offer(self,conversation_id,listing_id=None):
        query='SELECT * FROM offers WHERE conversation_id=?'; values=[conversation_id]
        if listing_id is not None: query+=' AND listing_id=?'; values.append(listing_id)
        row=self.conn.execute(query+' ORDER BY id DESC LIMIT 1',values).fetchone()
        return dict(row) if row else None
    def supersede_price_agreements(self,conversation_id,listing_id,source_message_id,reason='listing_changed',except_amount_vnd=None):
        query="SELECT id,agreed_price_vnd FROM offers WHERE conversation_id=? AND listing_id=? AND price_agreement_status='agreed'"
        values=[conversation_id,listing_id]
        if except_amount_vnd is not None:
            query+=' AND agreed_price_vnd!=?'; values.append(except_amount_vnd)
        rows=self.conn.execute(query,values).fetchall()
        for row in rows:
            self.conn.execute("UPDATE offers SET price_agreement_status='superseded',price_agreement_superseded_by_message_id=? WHERE id=? AND price_agreement_status='agreed'",
                              (source_message_id,row['id']))
            self.event(conversation_id,'STATE_UPDATE',{'action':'price_agreement_superseded','offer_id':row['id'],
                'listing_id':listing_id,'agreed_price_vnd':row['agreed_price_vnd'],
                'source_message_id':source_message_id,'reason':reason})
        return len(rows)
    def current_price_agreement(self,conversation_id,listing_id=None):
        query="SELECT * FROM offers WHERE conversation_id=? AND price_agreement_status IN ('agreed','superseded')"
        values=[conversation_id]
        if listing_id is not None: query+=' AND listing_id=?'; values.append(listing_id)
        row=self.conn.execute(query+' ORDER BY id DESC LIMIT 1',values).fetchone()
        offer=dict(row) if row else None
        if not offer: return None
        return {key:offer.get(key) for key in ('id','listing_id','price_agreement_status','agreed_price_vnd',
            'price_agreement_source_message_id','price_agreement_superseded_by_message_id')}
    def record_offer_response(self,offer_id,status,message_id,evidence_text,counter_amount_vnd=None):
        if status not in {'seller_accepted','seller_declined','seller_countered','seller_acknowledged'}:
            raise ValueError('Unsupported offer response')
        if status=='seller_countered' and (not isinstance(counter_amount_vnd,int) or counter_amount_vnd<=0):
            raise ValueError('Counteroffer amount is required')
        previous=self.conn.execute('SELECT * FROM offers WHERE id=?',(offer_id,)).fetchone()
        if not previous: return {'updated':False,'offer':None}
        previous=dict(previous)
        agreement_superseded=previous.get('price_agreement_status')=='agreed' and status in {'seller_declined','seller_countered'}
        if status=='seller_countered':
            cur=self.conn.execute("""UPDATE offers SET status=?,seller_response_message_id=?,seller_response_text=?,counter_amount_vnd=?,
                buyer_response_status=NULL,buyer_response_message_id=NULL,buyer_response_text=NULL,buyer_accepted_amount_vnd=NULL,
                price_agreement_status=CASE WHEN price_agreement_status='agreed' THEN 'superseded' ELSE price_agreement_status END,
                price_agreement_superseded_by_message_id=CASE WHEN price_agreement_status='agreed' THEN ? ELSE price_agreement_superseded_by_message_id END,
                seller_reaffirmation_message_id=NULL,seller_reaffirmation_text=NULL
                WHERE id=? AND (status IN ('awaiting_seller','seller_acknowledged') OR
                (status='seller_countered' AND (buyer_response_status IS NULL OR buyer_response_status='buyer_declined_counter')) OR
                price_agreement_status='agreed')""",
                (status,message_id,evidence_text,counter_amount_vnd,message_id,offer_id))
        elif status=='seller_accepted':
            cur=self.conn.execute("""UPDATE offers SET status=?,seller_response_message_id=?,seller_response_text=?,counter_amount_vnd=NULL,
                price_agreement_status='agreed',agreed_price_vnd=amount_vnd,price_agreement_source_message_id=?,
                price_agreement_superseded_by_message_id=NULL,seller_reaffirmation_message_id=NULL,seller_reaffirmation_text=NULL
                WHERE id=? AND (status IN ('awaiting_seller','seller_acknowledged') OR
                (status='seller_countered' AND buyer_response_status='buyer_declined_counter'))""",
                (status,message_id,evidence_text,message_id,offer_id))
        elif status=='seller_declined':
            cur=self.conn.execute("""UPDATE offers SET status=?,seller_response_message_id=?,seller_response_text=?,
                price_agreement_status=CASE WHEN price_agreement_status='agreed' THEN 'superseded' ELSE price_agreement_status END,
                price_agreement_superseded_by_message_id=CASE WHEN price_agreement_status='agreed' THEN ? ELSE price_agreement_superseded_by_message_id END
                WHERE id=? AND (status IN ('awaiting_seller','seller_acknowledged') OR price_agreement_status='agreed')""",
                (status,message_id,evidence_text,message_id,offer_id))
        else:
            cur=self.conn.execute("UPDATE offers SET status=?,seller_response_message_id=?,seller_response_text=? WHERE id=? AND status IN ('awaiting_seller','seller_acknowledged')",
                                  (status,message_id,evidence_text,offer_id))
        if cur.rowcount==1:
            fresh=self.conn.execute('SELECT * FROM offers WHERE id=?',(offer_id,)).fetchone()
            fresh=dict(fresh)
            if agreement_superseded:
                self.event(fresh['conversation_id'],'STATE_UPDATE',{'action':'price_agreement_superseded','offer_id':offer_id,
                    'listing_id':fresh['listing_id'],'agreed_price_vnd':previous.get('agreed_price_vnd'),
                    'source_message_id':message_id,'reason':'seller_changed_price'})
            if status=='seller_accepted':
                self.event(fresh['conversation_id'],'STATE_UPDATE',{'action':'price_agreed','offer_id':offer_id,
                    'listing_id':fresh['listing_id'],'agreed_price_vnd':fresh['agreed_price_vnd'],
                    'source_message_id':message_id,'buyer_offer_source_message_id':fresh['source_message_id']})
        row=self.conn.execute('SELECT * FROM offers WHERE id=?',(offer_id,)).fetchone()
        return {'updated':cur.rowcount==1,'offer':dict(row) if row else None}
    def record_buyer_offer_response(self,offer_id,status,message_id,evidence_text,amount_vnd):
        if status not in {'buyer_accepted_counter','buyer_declined_counter'}:
            raise ValueError('Unsupported buyer offer response')
        if not isinstance(amount_vnd,int) or amount_vnd<=0:
            raise ValueError('Buyer response amount is required')
        accepted=status=='buyer_accepted_counter'
        cur=self.conn.execute('''UPDATE offers SET buyer_response_status=?,buyer_response_message_id=?,buyer_response_text=?,buyer_accepted_amount_vnd=?,
            price_agreement_status=CASE WHEN ? THEN 'agreed' ELSE price_agreement_status END,
            agreed_price_vnd=CASE WHEN ? THEN counter_amount_vnd ELSE agreed_price_vnd END,
            price_agreement_source_message_id=CASE WHEN ? THEN ? ELSE price_agreement_source_message_id END,
            price_agreement_superseded_by_message_id=CASE WHEN ? THEN NULL ELSE price_agreement_superseded_by_message_id END,
            seller_reaffirmation_message_id=CASE WHEN ? THEN NULL ELSE seller_reaffirmation_message_id END,
            seller_reaffirmation_text=CASE WHEN ? THEN NULL ELSE seller_reaffirmation_text END
            WHERE id=? AND status='seller_countered' AND counter_amount_vnd=? AND buyer_response_status IS NULL''',
            (status,message_id,evidence_text,amount_vnd,accepted,accepted,accepted,message_id,accepted,accepted,accepted,offer_id,amount_vnd))
        row=self.conn.execute('SELECT * FROM offers WHERE id=?',(offer_id,)).fetchone()
        if cur.rowcount==1 and accepted:
            offer=dict(row)
            self.event(offer['conversation_id'],'STATE_UPDATE',{'action':'price_agreed','offer_id':offer_id,
                'listing_id':offer['listing_id'],'agreed_price_vnd':offer['agreed_price_vnd'],
                'source_message_id':message_id,'seller_counter_source_message_id':offer.get('seller_response_message_id')})
        return {'updated':cur.rowcount==1,'offer':dict(row) if row else None}
    def record_seller_reaffirmation(self,offer_id,message_id,evidence_text,notification=None):
        nested=self.conn.in_transaction
        if nested: self.conn.execute('SAVEPOINT seller_reaffirmation')
        else: self.conn.execute('BEGIN IMMEDIATE')
        try:
            row=self.conn.execute("""SELECT * FROM offers WHERE id=? AND price_agreement_status='agreed'
                AND buyer_response_status='buyer_accepted_counter'
                AND price_agreement_source_message_id=buyer_response_message_id""",(offer_id,)).fetchone()
            if not row:
                self.conn.execute('RELEASE SAVEPOINT seller_reaffirmation' if nested else 'COMMIT')
                return {'updated':False,'offer':None,'notification_created':False,'notification':None}
            offer=dict(row); first=not offer.get('seller_reaffirmation_message_id')
            if first:
                updated=self.conn.execute('UPDATE offers SET seller_reaffirmation_message_id=?,seller_reaffirmation_text=? WHERE id=? AND seller_reaffirmation_message_id IS NULL',
                                          (message_id,evidence_text,offer_id)).rowcount==1
                if updated:
                    self.event(offer['conversation_id'],'STATE_UPDATE',{'action':'seller_reaffirmed_price_agreement','offer_id':offer_id,
                        'listing_id':offer['listing_id'],'agreed_price_vnd':offer['agreed_price_vnd'],
                        'source_message_id':message_id,'agreement_source_message_id':offer['price_agreement_source_message_id']})
                else:
                    first=False
            notification_created=False
            if first and notification and not self.has_message(offer['conversation_id'],notification['message_id']):
                self.event(offer['conversation_id'],'AGENT_ACTION',notification)
                notification_created=True
            row=self.conn.execute('SELECT * FROM offers WHERE id=?',(offer_id,)).fetchone()
            self.conn.execute('RELEASE SAVEPOINT seller_reaffirmation' if nested else 'COMMIT')
            return {'updated':True,'offer':dict(row) if row else None,'notification_created':notification_created,
                    'notification':notification if notification_created else None,'first_reaffirmation':first}
        except Exception:
            if nested:
                self.conn.execute('ROLLBACK TO SAVEPOINT seller_reaffirmation')
                self.conn.execute('RELEASE SAVEPOINT seller_reaffirmation')
            else:
                self.conn.execute('ROLLBACK')
            raise
    def event(self,conversation_id,event_type,payload):
        return self.conn.execute('INSERT INTO events(conversation_id,event_type,payload) VALUES(?,?,?)',(conversation_id,event_type,json.dumps(payload,ensure_ascii=False,default=str))).lastrowid
    def has_message(self,conversation_id,message_id):
        return self.conn.execute("SELECT 1 FROM events WHERE conversation_id=? AND json_extract(payload,'$.message_id')=? LIMIT 1",(conversation_id,message_id)).fetchone() is not None
    def message_by_id(self,conversation_id,message_id):
        row=self.conn.execute("SELECT payload FROM events WHERE conversation_id=? AND event_type IN ('USER_MESSAGE','AGENT_ACTION') AND json_extract(payload,'$.message_id')=? ORDER BY id DESC LIMIT 1",(conversation_id,message_id)).fetchone()
        return json.loads(row['payload']) if row else None
    def get_conversation_history(self,conversation_id):
        """Return persisted user-visible messages, independent of compacted graph memory."""
        allowed_audiences={'buyer','seller','shared_channel','demo_history'}
        rows=self.conn.execute("SELECT id,event_type,payload FROM events WHERE conversation_id=? AND event_type IN ('USER_MESSAGE','AGENT_ACTION') ORDER BY id",
                               (conversation_id,)).fetchall()
        messages=[]; seen=set(); event_order={}
        for row in rows:
            message=json.loads(row['payload']); message_id=message.get('message_id')
            if not message_id: continue
            if row['event_type']=='USER_MESSAGE':
                if message.get('sender') not in {'buyer','seller'}: continue
            elif (message.get('sender')!='agent' or not message.get('text') or
                  message.get('audience') not in allowed_audiences):
                continue
            key=(conversation_id,str(message_id))
            if key in seen: continue
            seen.add(key); event_order[str(message_id)]=row['id']
            messages.append({**message,'conversation_id':conversation_id,'history_order':row['id']})
        # The outbox is the durable source for coordination messages. Include a
        # row even if a crash happened between its commit and event projection.
        outbox=self.conn.execute('SELECT rowid,payload FROM coordination_outbox WHERE conversation_id=? ORDER BY rowid',
                                 (conversation_id,)).fetchall()
        last_order=max((row['id'] for row in rows),default=0)
        for index,row in enumerate(outbox,1):
            message=json.loads(row['payload']); message_id=message.get('message_id')
            key=(conversation_id,str(message_id))
            if not message_id or key in seen or message.get('audience') not in allowed_audiences: continue
            source_order=event_order.get(str(message.get('source_message_id')))
            order=source_order+0.5+index/1000 if source_order is not None else last_order+index/1000
            seen.add(key)
            messages.append({**message,'conversation_id':conversation_id,'history_order':order})
        return sorted(messages,key=lambda message:message.get('history_order',0))
    def events(self,conversation_id):
        rows=self.conn.execute('SELECT * FROM events WHERE conversation_id=? ORDER BY id',(conversation_id,)).fetchall()
        return [{**dict(r),'payload':json.loads(r['payload'])} for r in rows]
    def save_feedback(self,conversation_id,turn,state_version,action,correction,outcome):
        cur=self.conn.execute('INSERT INTO feedback(conversation_id,turn,state_version,action,correction,outcome) VALUES(?,?,?,?,?,?)',(conversation_id,turn,state_version,json.dumps(action,ensure_ascii=False),correction,outcome))
        self.event(conversation_id,'FEEDBACK',{'feedback_id':cur.lastrowid,'turn':turn,'state_version':state_version,'action':action,'correction':correction,'outcome':outcome})
        return cur.lastrowid
    def close(self): self.conn.close()

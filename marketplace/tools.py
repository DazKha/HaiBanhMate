"""Fixture search and guarded, idempotent marketplace actions."""
import hashlib, json, unicodedata
from datetime import datetime, timezone
from pathlib import Path
from .storage import Storage

class MarketplaceTools:
    def __init__(self,storage:Storage,listings_path='data/listings.json',clock=None):
        self.storage=storage; path=Path(listings_path)
        if not path.is_absolute(): path=Path(__file__).resolve().parents[1]/path
        self.listings=json.loads(path.read_text())
        self.clock=clock or (lambda:datetime.now(timezone.utc))
    def _listing(self,listing_id):
        item=next((x for x in self.listings if x['listing_id']==listing_id),None)
        if not item: raise ValueError('Unknown listing')
        return item
    def search_listings(self,query):
        out=[]
        for x in self.listings:
            if not x['available']: continue
            if query.get('brand') and x['brand'].lower() not in [v.lower() for v in query['brand'] if v]: continue
            if query.get('model') and query['model'].lower() not in x['model'].lower(): continue
            if query.get('year_range') and not(query['year_range'][0]<=x['year']<=query['year_range'][1]): continue
            if query.get('price_range') and not(query['price_range'][0]<=x['price_vnd']<=query['price_range'][1]): continue
            if query.get('location') and not self._location_matches(query['location'],x['location']): continue
            searchable=' '.join(str(x.get(key) or '') for key in ('listing_id','brand','model','year','location','paperwork'))
            if self._location_matches('HCM',x['location']): searchable+=' ho chi minh sai gon'
            if any(self._normalize_keyword(word) not in self._normalize_keyword(searchable)
                   for word in query.get('keywords',[]) if isinstance(word,str) and word.strip()): continue
            out.append({k:x[k] for k in ('listing_id','brand','model','year','price_vnd','odo_km','location','paperwork','available','seller_id')})
        return out
    @staticmethod
    def _normalize_keyword(value):
        return ''.join(c for c in unicodedata.normalize('NFKD',value.casefold()) if not unicodedata.combining(c)).replace('đ','d').strip()
    @staticmethod
    def _location_matches(requested,listing):
        def canon(v):
            v=''.join(c for c in unicodedata.normalize('NFKD',v.lower()) if not unicodedata.combining(c)).replace('đ','d')
            v=v.replace('tp.','').replace('thanh pho','').replace('city','').replace('province','').replace('tinh','').replace(' ','').replace('-','').replace('.','')
            return 'hcm' if v in {'hcm','hochiminh','hochiminhcity','saigon'} else ('thuduc' if v=='thuduc' else v)
        return canon(requested) in canon(listing) or canon(listing) in canon(requested)
    def get_listing_detail(self,listing_id): return self._listing(listing_id).copy()
    def log_event(self,conversation_id,event):
        kind=event.get('type','AGENT_ACTION'); self.storage.event(conversation_id,kind,event); return {'status':'logged'}
    def record_consent(self,conversation_id,participant,status,source_message_id,listing_id,buyer_id,seller_id):
        if participant not in {'buyer','seller'}: raise ValueError('Unknown participant')
        if isinstance(status,bool): status='granted' if status else 'refused'
        if status not in {'granted','refused','pending','unclear','conditional'}: raise ValueError('Unknown consent status')
        if not all((listing_id,buyer_id,seller_id)): raise ValueError('Consent must be scoped to a buyer/seller/listing context')
        self.storage.conn.execute('''INSERT INTO consents(conversation_id,participant,status,source_message_id,listing_id,buyer_id,seller_id)
            VALUES(?,?,?,?,?,?,?) ON CONFLICT(conversation_id,participant,listing_id,buyer_id,seller_id)
            DO UPDATE SET status=excluded.status,source_message_id=excluded.source_message_id,updated_at=CURRENT_TIMESTAMP''',
            (conversation_id,participant,status,source_message_id,listing_id,buyer_id,seller_id))
        self.storage.event(conversation_id,'CONSENT',{'participant':participant,'status':status,'source_message_id':source_message_id,'listing_id':listing_id,'buyer_id':buyer_id,'seller_id':seller_id})
    def consent_state(self,conversation_id,listing_id=None,buyer_id=None,seller_id=None):
        if not all((listing_id,buyer_id,seller_id)): return {}
        return {r['participant']:{'status':r['status'],'source_message_id':r['source_message_id'],'listing_id':r['listing_id'],'buyer_id':r['buyer_id'],'seller_id':r['seller_id']} for r in self.storage.conn.execute(
            'SELECT participant,status,source_message_id,listing_id,buyer_id,seller_id FROM consents WHERE conversation_id=? AND listing_id=? AND buyer_id=? AND seller_id=?',
            (conversation_id,listing_id,buyer_id,seller_id))}
    def bridge(self,channel_id):
        row=self.storage.conn.execute('SELECT * FROM bridges WHERE channel_id=?',(channel_id,)).fetchone()
        return dict(row) if row else None
    def create_chat_bridge(self,buyer_id,seller_id,listing_id,conversation_id):
        item=self._listing(listing_id)
        if item['seller_id']!=seller_id: raise ValueError('Seller does not match listing')
        consent=self.consent_state(conversation_id,listing_id,buyer_id,seller_id)
        if consent.get('buyer',{}).get('status')!='granted': raise ValueError('Missing buyer consent')
        if consent.get('seller',{}).get('status')!='granted': raise ValueError('Missing seller consent')
        key=hashlib.sha256(f'{conversation_id}:{buyer_id}:{seller_id}:{listing_id}'.encode()).hexdigest()
        self.storage.conn.execute('BEGIN IMMEDIATE')
        try:
            row=self.storage.conn.execute('SELECT channel_id FROM bridges WHERE idem_key=?',(key,)).fetchone()
            if row: self.storage.conn.commit(); return {'channel_id':row[0],'status':'existing'}
            cid='ch_'+key[:12]
            self.storage.conn.execute('INSERT INTO bridges(channel_id,conversation_id,buyer_id,seller_id,listing_id,idem_key) VALUES(?,?,?,?,?,?)',(cid,conversation_id,buyer_id,seller_id,listing_id,key))
            self.storage.conn.commit(); return {'channel_id':cid,'status':'created'}
        except Exception: self.storage.conn.rollback(); raise
    def existing_bridge(self,conversation_id,listing_id):
        row=self.storage.conn.execute('SELECT * FROM bridges WHERE conversation_id=? AND listing_id=?',(conversation_id,listing_id)).fetchone()
        return dict(row) if row else None
    def existing_booking(self,channel_id,listing_id,time,place):
        try: normalized=self._parse_time(time).isoformat()
        except ValueError:return None
        key=hashlib.sha256(f'{channel_id}:{listing_id}:{normalized}:{place.strip().casefold()}'.encode()).hexdigest()
        row=self.storage.conn.execute('SELECT * FROM bookings WHERE idem_key=?',(key,)).fetchone()
        return dict(row) if row else None
    def set_proposal(self,conversation_id,listing_id,time,place,source_message_id='agent',*,
                     actor=None,active_listing_id=None,source_text=None,evidence_text=None):
        """Persist a viewing proposal through the shared, idempotent service.

        Runtime semantic application and the book_appointment tool both use
        this method. If a caller supplies conversation evidence, all proposal
        writes are checked against the trusted actor, current listing and an
        exact quote from the current source message.
        """
        evidence_supplied=any(value is not None for value in (actor,active_listing_id,source_text,evidence_text))
        if evidence_supplied:
            if actor not in {'buyer','seller'}: raise ValueError('Proposal actor must be the current buyer or seller')
            if not listing_id or active_listing_id!=listing_id: raise ValueError('Proposal listing must match the active listing')
            if not source_message_id or not isinstance(source_text,str) or not isinstance(evidence_text,str) or not evidence_text.strip():
                raise ValueError('Proposal requires an exact source quote from the current message')
            if evidence_text.strip().casefold() not in source_text.casefold():
                raise ValueError('Proposal source quote does not match the current message')
            if not isinstance(place,str) or len(place.strip())<3:
                raise ValueError('Proposal place must be specific')
        item=self._listing(listing_id)
        parsed=self._parse_time(time)
        if not isinstance(place,str) or len(place.strip())<3: raise ValueError('A specific viewing place is required')
        normalized=parsed.isoformat()
        proposal_id=hashlib.sha256(f'{listing_id}|{normalized}|{place.strip().casefold()}'.encode()).hexdigest()
        conn=self.storage.conn; owns_transaction=not conn.in_transaction
        if owns_transaction: conn.execute('BEGIN IMMEDIATE')
        try:
            old=conn.execute('SELECT proposal_id,status,listing_id,place FROM proposals WHERE conversation_id=?',(conversation_id,)).fetchone()
            prior_place_support=bool(old and old['status']!='invalidated' and old['listing_id']==listing_id
                                     and old['place'].strip().casefold()==place.strip().casefold())
            quoted_place_support=bool(evidence_supplied and place.strip().casefold() in evidence_text.casefold())
            if evidence_supplied and not prior_place_support and not quoted_place_support:
                raise ValueError('Proposal place is not supported by the current source quote or current proposal')
            if old and old['proposal_id']==proposal_id and old['status']!='invalidated':
                current=self.current_proposal(conversation_id)
                if owns_transaction: conn.commit()
                return {**current,'application_status':'unchanged'}
            status='pending'
            conn.execute('''INSERT INTO proposals VALUES(?,?,?,?,?,?,?,CURRENT_TIMESTAMP) ON CONFLICT(conversation_id) DO UPDATE SET proposal_id=excluded.proposal_id,listing_id=excluded.listing_id,time=excluded.time,place=excluded.place,status=excluded.status,source_message_id=excluded.source_message_id,updated_at=CURRENT_TIMESTAMP''',(conversation_id,proposal_id,listing_id,normalized,place.strip(),status,source_message_id))
            if old:
                conn.execute('DELETE FROM confirmations WHERE conversation_id=?',(conversation_id,))
            self.storage.event(conversation_id,'PROPOSAL',{'proposal_id':proposal_id,'listing_id':listing_id,'time':normalized,'place':place.strip(),'status':status,'source_message_id':source_message_id})
            result={**self.current_proposal(conversation_id),'application_status':'saved'}
            if owns_transaction: conn.commit()
            return result
        except Exception:
            if owns_transaction and conn.in_transaction: conn.rollback()
            raise
    def _parse_time(self,value):
        try: dt=datetime.fromisoformat(value.replace('Z','+00:00'))
        except Exception as e: raise ValueError('Viewing time must be an ISO timestamp with timezone') from e
        if dt.tzinfo is None or dt.utcoffset() is None: raise ValueError('Viewing time must include a timezone')
        if dt <= self.clock(): raise ValueError('Viewing time must be in the future')
        return dt
    def current_proposal(self,conversation_id):
        row=self.storage.conn.execute('SELECT * FROM proposals WHERE conversation_id=?',(conversation_id,)).fetchone()
        return dict(row) if row else None
    def confirm_proposal(self,conversation_id,participant,proposal=None,source_message_id=''):
        if participant not in {'buyer','seller'}: raise ValueError('Unknown participant')
        current=self.current_proposal(conversation_id)
        if not current: raise ValueError('No pending viewing proposal')
        bridge=self.storage.conn.execute('SELECT * FROM bridges WHERE conversation_id=? AND listing_id=? ORDER BY rowid DESC LIMIT 1',(conversation_id,current['listing_id'])).fetchone()
        if not bridge: raise ValueError('Current listing has no shared channel')
        consents=self.consent_state(conversation_id,current['listing_id'],bridge['buyer_id'],bridge['seller_id'])
        if any(consents.get(p,{}).get('status')!='granted' for p in ('buyer','seller')): raise ValueError('Both participants must retain channel consent')
        if proposal is not None:
            expected={'listing_id':current['listing_id'],'time':current['time'],'place':current['place']}
            if any(proposal.get(k)!=v for k,v in expected.items()): raise ValueError('Confirmation does not match current proposal')
        self.storage.conn.execute('INSERT INTO confirmations VALUES(?,?,?,?) ON CONFLICT(conversation_id,participant) DO UPDATE SET proposal_id=excluded.proposal_id,source_message_id=excluded.source_message_id',(conversation_id,participant,current['proposal_id'],source_message_id))
        rows=self.storage.conn.execute('SELECT participant,proposal_id FROM confirmations WHERE conversation_id=?',(conversation_id,)).fetchall()
        if {r['participant'] for r in rows}=={'buyer','seller'} and all(r['proposal_id']==current['proposal_id'] for r in rows):
            self.storage.conn.execute("UPDATE proposals SET status='confirmed' WHERE conversation_id=?",(conversation_id,))
        self.storage.event(conversation_id,'CONFIRMATION',{'participant':participant,'proposal_id':current['proposal_id'],'source_message_id':source_message_id})
        return self.current_proposal(conversation_id)
    def clear_confirmation(self,conversation_id,participant,proposal_id,status,source_message_id):
        self.storage.conn.execute('DELETE FROM confirmations WHERE conversation_id=? AND participant=? AND proposal_id=?',(conversation_id,participant,proposal_id))
        current=self.current_proposal(conversation_id)
        if current and current['proposal_id']==proposal_id and current['status']=='confirmed':
            self.storage.conn.execute("UPDATE proposals SET status='pending' WHERE conversation_id=?",(conversation_id,))
        self.storage.event(conversation_id,'CONFIRMATION_RESPONSE',{'participant':participant,'proposal_id':proposal_id,'status':status,'source_message_id':source_message_id})
    def create_handoff(self,conversation_id,listing_id,reason,evidence,source_message_id=None):
        row=self.storage.conn.execute("SELECT id,reason FROM handoffs WHERE conversation_id=? AND listing_id IS ? AND status='pending' ORDER BY id LIMIT 1",(conversation_id,listing_id)).fetchone()
        if row:
            old=self.storage.conn.execute('SELECT evidence FROM handoffs WHERE id=?',(row['id'],)).fetchone(); prior=json.loads(old['evidence'])
            if not isinstance(prior,list): prior=[prior]
            appended=evidence if row['reason']==reason else {'reason':reason,'evidence':evidence,'source_message_id':source_message_id}
            if appended not in prior:
                prior.append(appended); self.storage.conn.execute('UPDATE handoffs SET evidence=? WHERE id=?',(json.dumps(prior,ensure_ascii=False),row['id']))
                self.storage.event(conversation_id,'HANDOFF_EVIDENCE',{'handoff_id':row['id'],'reason':reason,'evidence':evidence,'source_message_id':source_message_id})
            return row['id']
        cur=self.storage.conn.execute('INSERT INTO handoffs(conversation_id,listing_id,reason,evidence,source_message_id) VALUES(?,?,?,?,?)',(conversation_id,listing_id,reason,json.dumps(evidence,ensure_ascii=False),source_message_id))
        self.storage.event(conversation_id,'HANDOFF',{'handoff_id':cur.lastrowid,'listing_id':listing_id,'reason':reason,'evidence':evidence,'status':'pending'})
        return cur.lastrowid
    def resolve_handoff(self,handoff_id,resolution):
        row=self.storage.conn.execute("SELECT conversation_id,listing_id FROM handoffs WHERE id=? AND status='pending'",(handoff_id,)).fetchone()
        if not row: return {'handoff_id':handoff_id,'status':'not_pending'}
        self.storage.conn.execute("UPDATE handoffs SET status='resolved' WHERE id=?",(handoff_id,))
        self.storage.event(row['conversation_id'],'HANDOFF_RESOLVED',{'handoff_id':handoff_id,'listing_id':row['listing_id'],'resolution':resolution})
        return {'handoff_id':handoff_id,'resolution':resolution,'status':'resolved'}
    def invalidate_proposal(self,conversation_id,reason):
        current=self.current_proposal(conversation_id)
        if not current or current['status']=='booked':return
        self.storage.conn.execute("UPDATE proposals SET status='invalidated' WHERE conversation_id=?",(conversation_id,))
        self.storage.conn.execute('DELETE FROM confirmations WHERE conversation_id=?',(conversation_id,))
        self.storage.event(conversation_id,'PROPOSAL_INVALIDATED',{'proposal_id':current['proposal_id'],'reason':reason})
    def book_appointment(self,channel_id,time,place,conversation_id,listing_id=None):
        parsed=self._parse_time(time); place=place.strip() if isinstance(place,str) else ''
        if len(place)<3: raise ValueError('A specific viewing place is required')
        bridge=self.storage.conn.execute('SELECT * FROM bridges WHERE channel_id=?',(channel_id,)).fetchone()
        if not bridge or bridge['conversation_id']!=conversation_id: raise ValueError('Channel does not belong to this lead')
        listing_id=listing_id or bridge['listing_id']
        if bridge['listing_id']!=listing_id: raise ValueError('Channel listing mismatch')
        key=hashlib.sha256(f'{channel_id}:{listing_id}:{parsed.isoformat()}:{place.casefold()}'.encode()).hexdigest()
        existing=self.storage.conn.execute('SELECT booking_id FROM bookings WHERE idem_key=?',(key,)).fetchone()
        if existing: return {'booking_id':existing['booking_id'],'status':'existing'}
        consents=self.consent_state(conversation_id,listing_id,bridge['buyer_id'],bridge['seller_id'])
        if any(consents.get(p,{}).get('status')!='granted' for p in ('buyer','seller')): raise ValueError('Both participants must retain channel consent')
        current=self.current_proposal(conversation_id)
        if not current or current['listing_id']!=listing_id or current['time']!=parsed.isoformat() or current['place']!=place: raise ValueError('Booking does not match current proposal')
        if current['status']!='confirmed': raise ValueError('Both participants must confirm the current proposal')
        item=self._listing(listing_id)
        if not item['available']: raise ValueError('Listing availability is false')
        hold=self.storage.conn.execute("SELECT id FROM handoffs WHERE conversation_id=? AND listing_id=? AND status='pending'",(conversation_id,listing_id)).fetchone()
        if hold: raise ValueError('Listing is on paperwork review hold')
        self.storage.conn.execute('BEGIN IMMEDIATE')
        try:
            row=self.storage.conn.execute('SELECT booking_id FROM bookings WHERE idem_key=?',(key,)).fetchone()
            if row: self.storage.conn.commit(); return {'booking_id':row['booking_id'],'status':'existing'}
            bid='bk_'+key[:12]
            self.storage.conn.execute('INSERT INTO bookings(booking_id,channel_id,conversation_id,listing_id,time,place,idem_key,status) VALUES(?,?,?,?,?,?,?,?)',(bid,channel_id,conversation_id,listing_id,parsed.isoformat(),place,key,'confirmed'))
            self.storage.conn.execute("UPDATE proposals SET status='booked' WHERE conversation_id=?",(conversation_id,))
            self.storage.conn.commit(); return {'booking_id':bid,'status':'confirmed'}
        except Exception: self.storage.conn.rollback(); raise

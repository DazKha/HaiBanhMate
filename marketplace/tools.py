import hashlib, json, unicodedata
from pathlib import Path
from .storage import Storage

class MarketplaceTools:
    def __init__(self, storage: Storage, listings_path='data/listings.json'):
        self.storage=storage
        self.listings=json.loads(Path(listings_path).read_text())
    def search_listings(self, query):
        out=[]
        for x in self.listings:
            if not x['available']: continue
            if 'brand' in query and x['brand'].lower() not in [v.lower() for v in query['brand'] if v]: continue
            if 'model' in query and query['model'].lower() not in x['model'].lower(): continue
            if 'year_range' in query and not(query['year_range'][0] <= x['year'] <= query['year_range'][1]): continue
            if 'price_range' in query and not(query['price_range'][0] <= x['price_vnd'] <= query['price_range'][1]): continue
            if 'location' in query and not self._location_matches(query['location'],x['location']): continue
            out.append({k:x[k] for k in ('listing_id','brand','model','year','price_vnd','odo_km','location','paperwork')})
        return out
    @staticmethod
    def _location_matches(requested, listing):
        def canon(value):
            value=''.join(c for c in unicodedata.normalize('NFKD',value.lower()) if not unicodedata.combining(c)).replace('đ','d').replace('tp.','').replace('thành phố','').replace('city','').replace('province','').replace('tỉnh','').replace(' ','').replace('-','').replace('.','')
            if value in {'hcm','hochiminh','hochiminhcity','saigon','sai gon'}: return 'hcm'
            if value in {'thuduc'}: return 'thuduc'
            return value
        return canon(requested) in canon(listing) or canon(listing) in canon(requested)
    def get_listing_detail(self, listing_id):
        item=next((x for x in self.listings if x['listing_id']==listing_id),None)
        if not item: raise ValueError('Unknown listing')
        return item.copy()
    def create_chat_bridge(self,buyer_id,seller_id,listing_id,conversation_id,consents):
        item=self.get_listing_detail(listing_id)
        if item['seller_id'] != seller_id: raise ValueError('Seller does not match listing')
        if not (consents.get('buyer') and consents.get('seller')): raise ValueError('Both participants must consent to the channel')
        key=hashlib.sha256(f'{conversation_id}:{buyer_id}:{seller_id}:{listing_id}'.encode()).hexdigest()
        row=self.storage.conn.execute('SELECT channel_id FROM bridges WHERE idem_key=?',(key,)).fetchone()
        if row:return {'channel_id':row[0],'status':'existing'}
        cid='ch_'+key[:12]
        self.storage.conn.execute('INSERT INTO bridges VALUES(?,?,?,?,?,?)',(cid,conversation_id,buyer_id,seller_id,listing_id,key)); self.storage.conn.commit()
        self.storage.event(conversation_id,'TOOL_RESULT',{'tool':'create_chat_bridge','channel_id':cid,'listing_id':listing_id})
        return {'channel_id':cid,'status':'created'}
    def confirm_proposal(self,conversation_id,participant,proposal):
        if participant not in ('buyer','seller'): raise ValueError('Unknown participant')
        encoded=json.dumps(proposal,sort_keys=True)
        self.storage.conn.execute('INSERT INTO confirmations VALUES(?,?,?) ON CONFLICT(conversation_id,participant) DO UPDATE SET proposal=excluded.proposal',(conversation_id,participant,encoded)); self.storage.conn.commit()
    def book_appointment(self,channel_id,time,place,conversation_id):
        bridge=self.storage.conn.execute('SELECT * FROM bridges WHERE channel_id=?',(channel_id,)).fetchone()
        if not bridge or bridge['conversation_id'] != conversation_id: raise ValueError('Unknown channel')
        proposal={'listing_id':bridge['listing_id'],'time':time,'place':place}
        encoded=json.dumps(proposal,sort_keys=True)
        rows=self.storage.conn.execute('SELECT participant,proposal FROM confirmations WHERE conversation_id=?',(conversation_id,)).fetchall()
        if {r['participant'] for r in rows}!={'buyer','seller'} or any(r['proposal']!=encoded for r in rows): raise ValueError('both participants must confirm the same proposal')
        key=hashlib.sha256(f'{channel_id}:{encoded}'.encode()).hexdigest()
        row=self.storage.conn.execute('SELECT booking_id FROM bookings WHERE idem_key=?',(key,)).fetchone()
        if row:return {'booking_id':row[0],'status':'existing'}
        bid='bk_'+key[:12]
        self.storage.conn.execute('INSERT INTO bookings VALUES(?,?,?,?,?,?,?)',(bid,channel_id,conversation_id,bridge['listing_id'],time,place,key)); self.storage.conn.commit()
        self.storage.event(conversation_id,'TOOL_RESULT',{'tool':'book_appointment','booking_id':bid,'proposal':proposal})
        return {'booking_id':bid,'status':'confirmed'}
    def log_event(self,conversation_id,event):
        self.storage.event(conversation_id,event.get('type','AGENT_ACTION'),event)
        return {'status':'logged'}

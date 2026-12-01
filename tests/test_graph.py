from tests.doubles import DeterministicConversationDouble
from marketplace.graph import Runtime
from marketplace.storage import Storage


def test_graph_persists_budget_and_search_on_same_lead(tmp_path):
    path=str(tmp_path/'lead.db')
    runtime=Runtime(Storage(path),model=DeterministicConversationDouble())
    result=runtime.invoke({'conversation_id':'lead-a','message_id':'m1','sender':'buyer','text':'Tìm xe Honda tối đa 26tr ở HCM'})
    assert result['constraints']['buyer_budget_vnd']==26_000_000
    assert all(x['price_vnd']<=26_000_000 for x in result['search_results'])
    runtime.close()
    reopened=Runtime(Storage(path),model=DeterministicConversationDouble())
    assert reopened.get_state('lead-a')['constraints']['buyer_budget_vnd']==26_000_000


def test_sold_listing_is_excluded_from_search_and_detail_preserves_availability(tmp_path):
    runtime=Runtime(Storage(str(tmp_path/'db.sqlite')),model=DeterministicConversationDouble())
    assert 'SOLDAB' not in {x['listing_id'] for x in runtime.tools.search_listings({})}
    assert runtime.tools.get_listing_detail('SOLDAB')['available'] is False


def test_checkpoint_is_authoritative_and_assistant_turn_is_persisted(tmp_path):
    path=str(tmp_path/'checkpoint.db')
    rt=Runtime(Storage(path),model=DeterministicConversationDouble())
    result=rt.invoke({'conversation_id':'persist','message_id':'m1','sender':'buyer','text':'Xin chào'})
    assert any(m['sender']=='agent' for m in result['recent_messages'])
    assert rt.get_state('persist')['state_version']==1
    rt.close()
    reopened=Runtime(Storage(path),model=DeterministicConversationDouble())
    state=reopened.get_state('persist')
    assert state['recent_messages'][-1]['sender']=='agent'
    assert state['conversation_id']=='persist'


def test_rolling_summary_accumulates_across_multiple_compactions(tmp_path,monkeypatch):
    monkeypatch.setenv('MEMORY_RECENT_WINDOW','4')
    rt=Runtime(Storage(str(tmp_path/'summary.db')),model=DeterministicConversationDouble())
    for i in range(8):
        rt.invoke({'conversation_id':'memory','message_id':f'm{i}','sender':'buyer','text':f'Message unique-{i}'})
    state=rt.get_state('memory')
    assert state['summary'].count('unique-')>=4
    assert 'unique-0' in state['summary'] and 'unique-7' not in state['summary']


def test_search_continues_after_paperwork_handoff_and_clears_stale_action(tmp_path):
    rt=Runtime(Storage(str(tmp_path/'handoff.db')),model=DeterministicConversationDouble())
    rt.invoke({'conversation_id':'c2','message_id':'paper','sender':'seller','text':'Vision 2020 giấy tờ đang chờ rút hồ sơ gốc'})
    state=rt.invoke({'conversation_id':'c2','message_id':'search','sender':'buyer','text':'Ngân sách tối đa 26tr, tìm Honda ở HCM'})
    assert state['tool_result']['tool']=='search_listings'
    assert state['search_results']
    assert state['next_best_action']['type']!='handoff'


def test_chat_messages_share_channel_after_bridge_but_prior_history_is_not_retroactive(tmp_path):
    rt=Runtime(Storage(str(tmp_path/'shared.db')),model=DeterministicConversationDouble())
    state=rt.invoke({'conversation_id':'c1','message_id':'m','sender':'buyer','text':'Ngân sách 26tr, Honda'})
    assert state['last_audience']=='buyer'
    rt.invoke({'conversation_id':'c1','message_id':'pick','sender':'buyer','text':'Mình chọn chiếc Air Blade 2021'})
    rt.invoke({'conversation_id':'c1','message_id':'consent-b','sender':'buyer','text':'Mình đồng ý mở chat trực tiếp'})
    connected=rt.invoke({'conversation_id':'c1','message_id':'consent-s','sender':'seller','text':'Đồng ý chat trực tiếp'})
    assert connected.get('channel_id')
    state=rt.invoke({'conversation_id':'c1','message_id':'shared','sender':'seller','text':'Mình có thể gặp thứ bảy','channel_id':connected['channel_id']})
    assert state['last_audience']=='shared_channel'
    assert state['recent_messages'][-2]['audience']=='shared_channel'


def test_full_happy_path_from_search_to_confirmed_booking(tmp_path):
    rt=Runtime(Storage(str(tmp_path/'happy.db')),model=DeterministicConversationDouble(),clock=lambda:__import__('datetime').datetime.fromisoformat('2026-11-01T00:00:00+00:00'))
    cid='happy'
    results=rt.invoke({'conversation_id':cid,'message_id':'m1','sender':'buyer','text':'Tìm Honda tối đa 26tr ở HCM'})
    assert results['search_results']
    rt.invoke({'conversation_id':cid,'message_id':'m2','sender':'buyer','text':'Mình chọn chiếc thứ hai'})
    selected=rt.get_state(cid)['active_listing']
    assert selected['listing_id']==results['search_results'][1]['listing_id']
    rt.invoke({'conversation_id':cid,'message_id':'m3','sender':'buyer','text':'Mình đồng ý mở chat trực tiếp'})
    connected=rt.invoke({'conversation_id':cid,'message_id':'m4','sender':'seller','text':'Đồng ý chat trực tiếp'})
    assert connected['channel_id'] and connected['lead_stage']=='connected'
    class BookingModel(DeterministicConversationDouble):
        def __call__(self,state):
            text=state['input']['text']
            if 'đề xuất lịch' in text.lower():
                state['tool_request']={'name':'book_appointment','args':{'listing_id':selected['listing_id'],'time':'2026-12-05T10:00:00+07:00','place':'Quán cà phê A'}}
            elif state.get('tool_result'):
                state['tool_request']=None; state['last_response']='Đề xuất đã lưu, chờ xác nhận hai bên.'
            else: state['tool_request']=None; state['last_response']='Đã ghi nhận.'
            return state
    rt.model=BookingModel()
    proposed=rt.invoke({'conversation_id':cid,'message_id':'m5','sender':'buyer','text':'Đề xuất lịch xem xe thứ bảy lúc 10 giờ ở Quán cà phê A'})
    assert proposed['pending_proposal']['status']=='pending'
    rt.model=DeterministicConversationDouble()
    halfway=rt.invoke({'conversation_id':cid,'message_id':'m6','sender':'buyer','text':'Mình xác nhận lịch'})
    assert halfway.get('booking_id') is None and halfway['pending_proposal']['status']=='pending'
    booked=rt.invoke({'conversation_id':cid,'message_id':'m7','sender':'seller','text':'Mình xác nhận lịch'})
    assert booked['lead_stage']=='booked' and booked['booking_id']
    retry=rt.tools.book_appointment(connected['channel_id'],'2026-12-05T10:00:00+07:00','Quán cà phê A',cid,selected['listing_id'])
    assert retry['booking_id']==booked['booking_id'] and retry['status']=='existing'


def test_tool_failure_keeps_accurate_pending_result(tmp_path):
    rt=Runtime(Storage(str(tmp_path/'failure.db')),model=DeterministicConversationDouble())
    rt.tools.get_listing_detail=lambda _listing: (_ for _ in ()).throw(TimeoutError('fixture timeout'))
    result=rt.invoke({'conversation_id':'fail','message_id':'m1','sender':'buyer','text':'Mình chọn Air Blade 2021'})
    assert result['tool_result']['status']=='failed'
    assert 'chưa hoàn tất' in result['last_response']
    tool_results = [event for event in rt.storage.events('fail') if event['event_type'] == 'TOOL_RESULT']
    assert len(tool_results) == 1


def test_buyer_consent_requests_seller_without_opening_chat_early(tmp_path):
    class PrematureBridgeModel(DeterministicConversationDouble):
        def __call__(self,state):
            if state['input']['message_id']=='m3':
                listing=state['active_listing']['listing_id']
                return {'reply':'Đang mở chat.','action':'create_chat_bridge','args':{'listing_id':listing}}
            if (state.get('tool_result') or {}).get('status')=='pending':
                return {'reply':'Đang chờ người bán đồng ý.','action':'respond'}
            return super().__call__(state)

    rt=Runtime(Storage(str(tmp_path/'consent-wait.db')),model=PrematureBridgeModel())
    cid='consent-wait'
    rt.invoke({'conversation_id':cid,'message_id':'m1','sender':'buyer','text':'Tìm Honda tối đa 26tr ở HCM'})
    rt.invoke({'conversation_id':cid,'message_id':'m2','sender':'buyer','text':'Mình chọn chiếc thứ hai'})
    state=rt.invoke({'conversation_id':cid,'message_id':'m3','sender':'buyer','text':'Mình đồng ý mở chat trực tiếp'})
    assert state['channel_consents']['buyer']['status']=='granted'
    assert state['channel_consents'].get('seller',{}).get('status')!='granted'
    assert state['channel_id'] is None
    assert state['lead_stage']=='awaiting_channel_consent'
    pending = next(item for item in rt.storage.coordination_tasks(cid, task_type='chat_consent')
                   if item['target_participant']=='seller')
    assert pending['status']=='pending'
    assert any(item.get('coordination_task_type')=='chat_consent'
               for item in rt.storage.coordination_messages(cid))
    assert 'chưa hoàn tất thao tác' not in state['last_response']
    assert rt.storage.conn.execute('SELECT 1 FROM bridges WHERE conversation_id=?',(cid,)).fetchone() is None


def test_viewing_request_without_channel_is_saved_and_asks_for_chat_consent(tmp_path):
    class ScheduleWithoutChannelModel(DeterministicConversationDouble):
        def __call__(self, state):
            if state['input']['message_id'] == 'schedule':
                listing = state['active_listing']['listing_id']
                return {'reply':'Đang sắp xếp lịch.','action':'book_appointment','args':{
                    'listing_id':listing,'time':'2026-12-06T15:00:00+07:00','place':'Quận 7, TP.HCM'}}
            return super().__call__(state)

    from datetime import datetime, timezone
    rt=Runtime(Storage(str(tmp_path/'viewing-needs-channel.db')),model=ScheduleWithoutChannelModel(),
               clock=lambda:datetime(2026,12,1,tzinfo=timezone.utc))
    cid='viewing-needs-channel'
    rt.invoke({'conversation_id':cid,'message_id':'search','sender':'buyer','text':'Tìm Honda tối đa 32tr ở HCM'})
    rt.invoke({'conversation_id':cid,'message_id':'select','sender':'buyer','text':'Mình chọn Air Blade 2021'})
    state=rt.invoke({'conversation_id':cid,'message_id':'schedule','sender':'buyer',
                      'text':'Chiều thứ Bảy 6/12 khoảng 15h, tại quận 7, TP.HCM'})
    assert state['tool_result']['status']=='pending'
    assert state['pending_proposal']['time']=='2026-12-06T15:00:00+07:00'
    assert state.get('booking_id') is None
    assert 'đồng ý mở chat' in state['last_response']
    assert state['channel_id'] is None
    assert state['booking_status']=='pending_channel_consent'
    assert rt.storage.count('bookings')==0
    rt.close()


def test_feedback_records_turn_action_and_state_version(tmp_path):
    rt=Runtime(Storage(str(tmp_path/'feedback.db')),model=DeterministicConversationDouble())
    state=rt.invoke({'conversation_id':'feedback','message_id':'m1','sender':'buyer','text':'Xin chào'})
    record=rt.storage.save_feedback('feedback',state['turn'],state['state_version'],state['last_action'],'wrong','dropped')
    row=rt.storage.conn.execute('select * from feedback where id=?',(record,)).fetchone()
    assert row['turn']==state['turn'] and row['state_version']==state['state_version']


def test_completed_booking_is_reconciled_if_tool_raises_after_commit(tmp_path):
    from datetime import datetime, timezone
    rt=Runtime(Storage(str(tmp_path/'reconcile.db')),model=DeterministicConversationDouble(),clock=lambda:datetime(2026,11,1,tzinfo=timezone.utc))
    cid='reconcile'
    rt.invoke({'conversation_id':cid,'message_id':'m1','sender':'buyer','text':'Mình chọn Air Blade 2021'})
    rt.invoke({'conversation_id':cid,'message_id':'m2','sender':'buyer','text':'Mình đồng ý mở chat trực tiếp'})
    state=rt.invoke({'conversation_id':cid,'message_id':'m3','sender':'seller','text':'Mình đồng ý chat trực tiếp'})
    proposal='2026-12-05T10:00:00+07:00'; place='Quán cà phê A'; listing=state['active_listing']['listing_id']
    rt.tools.set_proposal(cid,listing,proposal,place)
    rt.tools.confirm_proposal(cid,'buyer',source_message_id='b')
    rt.tools.confirm_proposal(cid,'seller',source_message_id='s')
    original=rt.tools.book_appointment
    def committed_then_timeout(*args,**kwargs):
        result=original(*args,**kwargs)
        raise TimeoutError('lost response after commit')
    rt.tools.book_appointment=committed_then_timeout
    class RetryModel(DeterministicConversationDouble):
        def __call__(self,state): return {'reply':'Booking retry','action':'book_appointment','args':{'listing_id':listing,'time':proposal,'place':place}}
    rt.model=RetryModel()
    result=rt.invoke({'conversation_id':cid,'message_id':'m4','sender':'buyer','text':'retry booking'})
    assert result['lead_stage']=='booked' and result['booking_id']
    assert rt.storage.count('bookings')==1


def test_successful_model_turn_clears_previous_model_error(tmp_path):
    rt=Runtime(Storage(str(tmp_path/'model-error.db')),model=DeterministicConversationDouble())
    class Failing(DeterministicConversationDouble):
        def __call__(self,state): raise RuntimeError('no raw details')
    rt.model=Failing()
    first=rt.invoke({'conversation_id':'model-error','message_id':'m1','sender':'buyer','text':'hello'})
    assert first['model_error']
    class Successful(DeterministicConversationDouble):
        def __call__(self,state): return {'reply':'Live response okay','action':'respond','reason':'successful test response','evidence':[state['input']['message_id']]}
    rt.model=Successful()
    second=rt.invoke({'conversation_id':'model-error','message_id':'m2','sender':'buyer','text':'hello again'})
    assert second['model_error'] is None
    assert second['last_response']=='Live response okay'


def test_switching_active_listing_invalidates_pending_proposal(tmp_path):
    from datetime import datetime, timezone
    rt=Runtime(Storage(str(tmp_path/'listing-switch.db')),model=DeterministicConversationDouble(),clock=lambda:datetime(2026,11,1,tzinfo=timezone.utc))
    cid='switch'
    rt.invoke({'conversation_id':cid,'message_id':'m1','sender':'buyer','text':'Mình chọn Air Blade 2021'})
    rt.invoke({'conversation_id':cid,'message_id':'m2','sender':'buyer','text':'Mình đồng ý mở chat trực tiếp'})
    rt.invoke({'conversation_id':cid,'message_id':'m3','sender':'seller','text':'Mình đồng ý chat trực tiếp'})
    rt.tools.set_proposal(cid,'AB21','2026-12-05T10:00:00+07:00','Quán cà phê A')
    rt.tools.confirm_proposal(cid,'buyer',source_message_id='buyer-confirm')
    rt.tools.confirm_proposal(cid,'seller',source_message_id='seller-confirm')
    state=rt.invoke({'conversation_id':cid,'message_id':'m4','sender':'buyer','text':'Mình đổi sang Vision 2020'})
    proposal=rt.tools.current_proposal(cid)
    assert proposal['status']=='invalidated'
    assert not rt.storage.conn.execute('select 1 from confirmations where conversation_id=?',(cid,)).fetchone()
    assert state['active_listing']['listing_id']=='VISION20'


def test_finalize_handles_list_valued_search_results_without_crashing(tmp_path):
    rt=Runtime(Storage(str(tmp_path/'finalize-list.db')),model=DeterministicConversationDouble())
    state=rt._initial('list-result')
    state.update({'input':{'conversation_id':'list-result','message_id':'m1','sender':'buyer','timestamp':'2026-11-01T00:00:00+00:00'},'tool_result':{'tool':'search_listings','result':[{'listing_id':'AB21'}]},'last_response':'Found one.'})
    result=rt.finalize(state)
    assert result['last_action']['type']=='search_listings'

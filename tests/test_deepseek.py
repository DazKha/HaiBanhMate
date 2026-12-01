from marketplace.deepseek import DeepSeekAgent

class FakeClient:
    def __init__(self, answer): self.answer=answer; self.kwargs=None
    class Chat:
        def __init__(self, outer): self.outer=outer; self.completions=self
        def create(self, **kwargs):
            self.outer.kwargs=kwargs
            if isinstance(self.outer.answer,list): return self.outer.answer.pop(0)
            return self.outer.answer
    @property
    def chat(self): return self.Chat(self)

class Obj:
    def __init__(self, **kwargs): self.__dict__.update(kwargs)


def test_model_tool_call_becomes_graph_tool_request_without_executing_it():
    fn=Obj(name='search_listings',arguments='{"price_range":[0,26000000]}')
    call=Obj(function=fn,id='call-1')
    msg=Obj(content=None,tool_calls=[call])
    client=FakeClient(Obj(choices=[Obj(message=msg)]))
    agent=DeepSeekAgent('unit-model','not-a-real-secret',client=client)
    state={'input':{'text':'Honda tối đa 26tr','sender':'buyer'},'constraints':{'buyer_budget_vnd':26000000},'facts':{},'risks':[]}
    result=agent(state)
    assert result['tool_request']['name']=='search_listings'
    assert result['tool_request']['args']['price_range']==[0,26000000]
    assert client.kwargs['model']=='unit-model'
    assert client.kwargs['tools']


def test_model_text_response_becomes_user_facing_reply():
    msg=Obj(content='Mình sẽ tìm xe phù hợp.',tool_calls=None)
    agent=DeepSeekAgent('unit-model','not-a-real-secret',client=FakeClient(Obj(choices=[Obj(message=msg)])))
    result=agent({'input':{'text':'Tìm xe','sender':'buyer'},'constraints':{},'facts':{},'risks':[]})
    assert result['last_response']=='Mình sẽ tìm xe phù hợp.'
    assert not result.get('tool_request')


def test_runtime_does_not_store_raw_provider_error_text(tmp_path):
    from marketplace.graph import Runtime
    from marketplace.storage import Storage
    from tests.doubles import empty_semantic_update
    class Broken:
        def extract(self, _context): return empty_semantic_update()
        def __call__(self, state): raise RuntimeError('provider echoed secret-token-123')
    runtime=Runtime(Storage(str(tmp_path/'safe.db')),model=Broken())
    result=runtime.invoke({'conversation_id':'safe','message_id':'m','sender':'buyer','text':'hello'})
    assert result['model_error']=='RuntimeError: model request failed'
    assert 'secret-token-123' not in str(result)


def test_followup_after_tool_result_can_choose_another_tool():
    msg=Obj(content='Encontré opciones dentro ngân sách.',tool_calls=None)
    client=FakeClient(Obj(choices=[Obj(message=msg)]))
    agent=DeepSeekAgent('unit-model','not-a-real-secret',client=client)
    state={'input':{'text':'Tìm xe','sender':'buyer'},'constraints':{},'facts':{},'risks':[],'tool_result':{'tool':'search_listings','result':[]}}
    result=agent(state)
    assert client.kwargs['tool_choice']=='auto'
    assert result['last_response']=='Encontré opciones dentro ngân sách.'


def test_semantic_extraction_uses_provider_json_mode_and_validates_schema():
    import json
    from tests.doubles import empty_semantic_update
    from marketplace.deepseek import DeepSeekAgent
    answer=json.dumps(empty_semantic_update())
    client=FakeClient(Obj(choices=[Obj(message=Obj(content=answer,tool_calls=None))]))
    agent=DeepSeekAgent('unit-model','not-a-real-secret',client=client)
    result=agent.extract({'actor':'buyer','current_message':{'text':'Mình nâng ngân sách lên 28 triệu'}})
    assert result.intents == []
    assert client.kwargs['response_format']=={'type':'json_object'}
    assert agent.metrics['calls']==1


def test_semantic_extraction_retries_once_for_missing_schema_fields():
    import json
    from tests.doubles import empty_semantic_update
    from marketplace.deepseek import DeepSeekAgent
    invalid=Obj(choices=[Obj(message=Obj(content='{"intents":[]}',tool_calls=None))])
    valid=Obj(choices=[Obj(message=Obj(content=json.dumps(empty_semantic_update()),tool_calls=None))])
    agent=DeepSeekAgent('unit-model','not-a-real-secret',client=FakeClient([invalid,valid]))
    result=agent.extract({'actor':'buyer'})
    assert result.intents==[]
    assert agent.metrics['calls']==2


def test_summary_compaction_uses_json_output_and_accumulates_context():
    from marketplace.deepseek import DeepSeekAgent
    answer=Obj(choices=[Obj(message=Obj(content='{"summary":"old choice; new open question"}',tool_calls=None))])
    client=FakeClient(answer)
    agent=DeepSeekAgent('unit-model','not-a-real-secret',client=client)
    summary=agent.compact_summary('old choice',[{'sender':'buyer','text':'new open question'}],{'risks':[]})
    assert summary=='old choice; new open question'
    assert client.kwargs['response_format']=={'type':'json_object'}
    assert client.kwargs['max_tokens']==1500


def test_live_configuration_can_disable_automatic_invalid_output_retry():
    from marketplace.deepseek import DeepSeekAgent
    invalid=Obj(choices=[Obj(message=Obj(content='{"intents":[]}',tool_calls=None))])
    client=FakeClient(invalid)
    agent=DeepSeekAgent('unit-model','not-a-real-secret',client=client,retry_invalid_output=False)
    try:
        agent.extract({'actor':'buyer'})
    except ValueError:
        pass
    else:
        raise AssertionError('Invalid semantic output should fail without retry')
    assert agent.metrics['calls']==1


def test_tool_result_followup_can_issue_valid_second_provider_tool_call():
    fn=Obj(name='get_listing_detail',arguments='{"listing_id":"LEAD19"}')
    call=Obj(function=fn,id='call-2')
    msg=Obj(content=None,tool_calls=[call])
    client=FakeClient(Obj(choices=[Obj(message=msg)]))
    agent=DeepSeekAgent('unit-model','not-a-real-secret',client=client)
    state={'input':{'text':'Mình chọn chiếc này','sender':'buyer','message_id':'m2'},'constraints':{},'facts':{},'risks':[],
           'recent_messages':[], 'tool_result':{'tool':'search_listings','result':[{'listing_id':'LEAD19'}]},
           'model_tool_call':{'id':'call-1','name':'search_listings','arguments':{'brand':['Honda']}}, 'tool_rounds':1}
    result=agent(state)
    assert result['tool_request']['name']=='get_listing_detail'
    assert client.kwargs['tool_choice']=='auto'
    assert client.kwargs['messages'][-2]['role']=='assistant'
    assert client.kwargs['messages'][-1]['tool_call_id']=='call-1'


def test_textual_tool_marker_is_not_treated_as_provider_tool_call():
    msg=Obj(content='<tool_call>search_listings{"brands":["Honda"],"max_price_vnd":26000000,"location":"Hồ Chí Minh"}</tool_call>',tool_calls=None)
    agent=DeepSeekAgent('unit-model','not-a-real-secret',client=FakeClient(Obj(choices=[Obj(message=msg)])))
    result=agent({'input':{'text':'tìm xe','sender':'buyer','message_id':'m'},'constraints':{'buyer_budget_vnd':26000000},'facts':{},'risks':[],'recent_messages':[]})
    assert result['tool_request'] is None
    assert result['last_response'].startswith('<tool_call>')


def test_followup_uses_paired_provider_tool_call_and_result_messages():
    msg=Obj(content='Đã kiểm tra xong.',tool_calls=None)
    client=FakeClient(Obj(choices=[Obj(message=msg)]))
    agent=DeepSeekAgent('unit-model','not-a-real-secret',client=client)
    state={'input':{'text':'Tìm xe','sender':'buyer'},'constraints':{},'facts':{},'risks':[],
           'tool_result':{'tool':'search_listings','result':[{'listing_id':'AB21'}]},
           'model_tool_call':{'id':'call-x','name':'search_listings','arguments':{'brand':['Honda']}}}
    agent(state)
    msgs=client.kwargs['messages']
    assert msgs[-2]['role']=='assistant' and msgs[-2]['tool_calls'][0]['id']=='call-x'
    assert msgs[-1]['role']=='tool' and msgs[-1]['tool_call_id']=='call-x'
    assert client.kwargs['parallel_tool_calls'] is False


def test_semantic_prompt_uses_scoped_proposal_context_without_exact_case_examples():
    from marketplace.deepseek import SEMANTIC_SYSTEM
    from marketplace.schemas import ProposalChange
    assert 'viewing_confirmation_context.current_proposal' in SEMANTIC_SYSTEM
    assert 'Matching terms alone never prove agreement' in SEMANTIC_SYSTEM
    assert 'Mình xác nhận xem LEAD19 ngày 5/12/2026 lúc 10:00 tại Quán cà phê A.' not in SEMANTIC_SYSTEM
    assert ProposalChange.model_json_schema()['properties']['operation']['enum'] == ['propose', 'change', 'repeat', 'unclear']


def test_response_consistency_check_is_structured_and_repair_has_no_tools():
    import json

    consistency = Obj(choices=[Obj(message=Obj(content=json.dumps({
        'consistent': False, 'unsupported_claims': ['booking id missing'],
    }), tool_calls=None))])
    repaired = Obj(choices=[Obj(message=Obj(content='Lịch chưa được đặt.'), tool_calls=None)])
    client = FakeClient([consistency, repaired])
    agent = DeepSeekAgent('unit-model', 'not-a-real-secret', client=client)
    result = agent.check_response_consistency('Lịch đã được đặt.', {'booking': {'committed': False}})
    assert result == {'consistent': False, 'unsupported_claims': ['booking id missing']}
    text = agent.regenerate_response({'current_message': {'text': 'hello'}}, 'Lịch đã được đặt.', {'booking': {'committed': False}})
    assert text == 'Lịch chưa được đặt.'
    assert 'tools' not in client.kwargs
    assert agent.metrics['calls'] == 2

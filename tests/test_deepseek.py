from marketplace.deepseek import DeepSeekAgent

class FakeClient:
    def __init__(self, answer): self.answer=answer; self.kwargs=None
    class Chat:
        def __init__(self, outer): self.outer=outer; self.completions=self
        def create(self, **kwargs): self.outer.kwargs=kwargs; return self.outer.answer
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
    class Broken:
        def __call__(self, state): raise RuntimeError('provider echoed secret-token-123')
    runtime=Runtime(Storage(str(tmp_path/'safe.db')),model=Broken())
    result=runtime.invoke({'conversation_id':'safe','message_id':'m','sender':'buyer','text':'hello'})
    assert result['model_error']=='RuntimeError: model request failed'
    assert 'secret-token-123' not in str(result)


def test_followup_after_tool_result_cannot_request_another_tool():
    msg=Obj(content='Encontré opciones dentro ngân sách.',tool_calls=None)
    client=FakeClient(Obj(choices=[Obj(message=msg)]))
    agent=DeepSeekAgent('unit-model','not-a-real-secret',client=client)
    state={'input':{'text':'Tìm xe','sender':'buyer'},'constraints':{},'facts':{},'risks':[],'tool_result':{'tool':'search_listings','result':[]}}
    result=agent(state)
    assert client.kwargs['tool_choice']=='none'
    assert result['last_response']=='Encontré opciones dentro ngân sách.'


def test_textual_deepseek_tool_marker_is_normalized_to_schema():
    msg=Obj(content='<tool_call>search_listings{"brands":["Honda"],"max_price_vnd":26000000,"location":"Hồ Chí Minh"}</tool_call>',tool_calls=None)
    agent=DeepSeekAgent('unit-model','not-a-real-secret',client=FakeClient(Obj(choices=[Obj(message=msg)])))
    result=agent({'input':{'text':'tìm xe','sender':'buyer'},'constraints':{'buyer_budget_vnd':26000000},'facts':{},'risks':[]})
    assert result['tool_request']['name']=='search_listings'
    assert result['tool_request']['args']=={'brand':['Honda'],'price_range':[0,26000000],'location':'Hồ Chí Minh'}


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

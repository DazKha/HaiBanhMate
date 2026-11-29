from eval.happy_path import run


def test_synthetic_chat_to_viewing_happy_path_runs_end_to_end():
    result=run()
    assert result['passed']
    assert result['booking_rows']==1
    assert result['search_brands']==['Honda']
    assert result['lead_stage']=='booked'

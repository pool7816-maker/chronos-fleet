"""Only supplied synthetic candidates are rendered; no DB/private data."""
from copy import deepcopy

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import ui.broker_candidate_panel as panel


def candidates():
    return {'contract':'chronos.broker_trade_candidates.v1','state':'REVIEW_REQUIRED','reviewed_at':'2026-11-07T03:00:00Z',
        'source_manifest_sha256':'PRIVATE_SOURCE','financial_import_allowed':False,'canonical_write':False,
        'original_opening_changed':False,'counts':{'candidates':1,'possible_matches':1,'blocked':1},
        'candidates':[{'observational_candidate_id':'PRIVATE_NATIVE_ID','provider':'MERITZ','symbol':'NVDA',
            'order_day':'2026-11-06','quantity':'0.000194','average_price':'123.456789','gross_amount':'0.023951',
            'currency':'USD','fee_usd':None,'action':'BUY','state':'POSSIBLE_MATCH','missing_codes':['FEE_UNKNOWN'],
            'possible_existing_trade_ids':[123456]}]}


def app():
    from copy import deepcopy
    from tests.test_broker_candidate_ui import candidates
    from ui.broker_candidate_panel import render_broker_candidate_panel
    import streamlit as st
    def load():
        st.session_state['candidate_calls'] = st.session_state.get('candidate_calls', 0) + 1
        if st.session_state.get('candidate_fail'):
            raise ValueError('PRIVATE_FAILURE_BODY')
        value = candidates()
        st.session_state['original_candidate'] = deepcopy(value)
        return value
    render_broker_candidate_panel(load_candidates=load)


@pytest.fixture(autouse=True)
def labels(monkeypatch):
    monkeypatch.setattr(panel, '_candidate_labels', lambda: {'REVIEW_REQUIRED':'검토 필요','POSSIBLE_MATCH':'기존 기록 대조 필요',
        'BUY':'매수','FEE_UNKNOWN':'수수료 미확인'})


def test_candidate_reader_is_explicit_and_formats_without_source_precision_loss():
    at = AppTest.from_function(app).run()
    assert not at.exception and 'candidate_calls' not in at.session_state and not at.dataframe
    at.run()
    assert 'candidate_calls' not in at.session_state
    at.button[0].click().run()
    assert not at.exception and at.session_state['candidate_calls'] == 1
    frame = at.dataframe[0].value
    assert frame['증권사'].tolist() == ['메리츠']
    assert frame['수량'].tolist() == ['0.00'] and frame['평균 단가'].tolist() == ['123.46']
    assert frame['체결 금액'].tolist() == ['0.02'] and frame['수수료 USD'].tolist() == ['미확인']
    assert frame['대조 상태'].tolist() == ['기존 기록 대조 필요']
    assert frame['기존 기록 후보 수'].tolist() == [1]
    assert 'PRIVATE' not in frame.to_json(force_ascii=False) and '123456' not in frame.to_json()
    assert at.session_state['broker_candidates_cached'] == at.session_state['original_candidate']
    assert at.session_state['broker_candidates_cached']['candidates'][0]['quantity'] == '0.000194'
    at.run()
    assert at.session_state['candidate_calls'] == 1


def test_failed_candidate_read_clears_old_results_and_hides_raw_failure():
    at = AppTest.from_function(app).run()
    at.button[0].click().run()
    at.session_state['candidate_fail'] = True
    at.button[0].click().run()
    assert not at.exception and not at.dataframe and 'broker_candidates_cached' not in at.session_state
    assert 'PRIVATE_FAILURE_BODY' not in at.error[0].value


def test_ambiguous_existing_matches_are_included_in_review_count(monkeypatch):
    def ambiguous():
        result = candidates()
        result['counts'].update(possible_matches=0, ambiguous_matches=2, blocked=0)
        return result
    def ambiguous_app():
        import streamlit as st
        from ui.broker_candidate_panel import render_broker_candidate_panel
        render_broker_candidate_panel(load_candidates=st.session_state['loader'])
    at = AppTest.from_function(ambiguous_app)
    at.session_state['loader'] = ambiguous
    at.run().button[0].click().run()
    assert not at.exception
    assert at.metric[1].value == '2' and at.metric[2].label == '차단된 후보'

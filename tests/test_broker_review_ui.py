"""Real Streamlit clicks using synthetic review only."""
from streamlit.testing.v1 import AppTest


def app():
    from tests.test_broker_review import make_review
    from ui.broker_review_panel import render_broker_review_panel
    import streamlit as st
    def load():
        st.session_state['calls'] = st.session_state.get('calls', 0) + 1
        if st.session_state.get('fail'):
            raise ValueError('PRIVATE_ERROR_VALUE')
        return make_review()
    render_broker_review_panel(load_review=load)


def test_no_load_on_render_or_rerun_and_explicit_click_shows_review():
    at = AppTest.from_function(app).run()
    assert not at.exception and 'calls' not in at.session_state
    at.run()
    assert 'calls' not in at.session_state
    at.button[0].click().run()
    assert not at.exception and at.session_state['calls'] == 1
    assert len(at.dataframe) == 5
    periods = at.dataframe[3].value
    assert periods['요청 시작일'].tolist() == ['2026-10-01'] * 3
    assert periods['요청 종료일'].tolist() == ['2026-11-20'] * 3
    assert periods['일자 기준'].tolist() == ['결제일(KST)', '주문시각의 날짜(KST)', '주문시각의 날짜(KST)']
    assert at.session_state['broker_review_cached']['contract'] == 'chronos.broker_review.v1'
    at.run()
    assert at.session_state['calls'] == 1


def test_read_failure_clears_previous_review_and_hides_raw_error():
    at = AppTest.from_function(app).run()
    at.button[0].click().run()
    assert len(at.dataframe) == 5
    at.session_state['fail'] = True
    at.button[0].click().run()
    assert not at.exception and at.session_state['calls'] == 2
    assert 'broker_review_cached' not in at.session_state
    assert not at.dataframe and len(at.error) == 1
    assert 'PRIVATE_ERROR_VALUE' not in at.error[0].value


def legacy_cached_app():
    from tests.test_broker_review import make_review
    from ui.broker_review_panel import render_broker_review_panel
    import streamlit as st
    review = make_review()
    review.pop('query_periods')
    st.session_state['broker_review_cached'] = review
    def no_load():
        raise AssertionError('Legacy cache render must not reload')
    render_broker_review_panel(load_review=no_load)


def test_older_cached_review_without_periods_keeps_rendering_without_read():
    at = AppTest.from_function(legacy_cached_app).run()
    assert not at.exception and len(at.dataframe) == 4
    assert any('조회 기간은 미확인' in item.value for item in at.caption)


def precision_app():
    from copy import deepcopy
    from tests.test_broker_review import make_review
    from ui.broker_review_panel import render_broker_review_panel
    import streamlit as st
    review = make_review()
    review['cash'][0]['amount'] = '1234.5678'
    st.session_state['original_review'] = deepcopy(review)
    render_broker_review_panel(load_review=lambda: review)


def test_display_names_and_two_decimals_do_not_change_source_or_small_difference_state():
    at = AppTest.from_function(precision_app).run()
    at.button[0].click().run()
    assert not at.exception
    original = at.session_state['original_review']
    assert at.session_state['broker_review_cached'] == original
    for frame in at.dataframe:
        values = frame.value
        assert '계좌 별칭' not in values.columns
        assert not any(value in ('M', 'T01') for value in values.to_numpy().flat)
        if '증권사' in values.columns:
            assert set(values['증권사']) <= {'메리츠', '토스'}
    positions, comparison, coverage, periods, cash = [item.value for item in at.dataframe]
    assert positions['수량'].tolist() == ['203.00', '1.00']
    small = comparison.loc[comparison['종목'] == 'NVDA'].iloc[0]
    assert small['차이'] == '0.00' and small['상태'] == '수량 차이'
    assert next(row for row in original['comparison'] if row['ticker'] == 'NVDA')['delta'] == '0.000194'
    assert cash['금액'].iloc[0] == '1,234.57'
    assert coverage['행 수'].tolist() == [1, 1, 1, 1, 0, 0, 0]
    assert any('원본 정밀도' in caption.value for caption in at.caption)


def multiple_accounts_app():
    from copy import deepcopy
    from tests.test_broker_review import make_review
    from ui.broker_review_panel import render_broker_review_panel
    review = make_review()
    account = deepcopy(review['accounts'][1])
    account['alias'] = 'T02'
    review['accounts'].append(account)
    position = deepcopy(review['positions'][1])
    position['alias'] = 'T02'
    review['positions'].append(position)
    render_broker_review_panel(load_review=lambda: review)


def test_multiple_accounts_under_one_broker_keep_distinct_display_names():
    at = AppTest.from_function(multiple_accounts_app).run()
    at.button[0].click().run()
    assert not at.exception
    assert at.dataframe[0].value['증권사'].tolist() == ['메리츠', '토스1', '토스2']
    assert set(at.dataframe[2].value['증권사']) == {'메리츠', '토스1'}
    assert set(at.dataframe[3].value['증권사']) == {'토스1'}

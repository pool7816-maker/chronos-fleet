"""Streamlit checks using synthetic FX review projections only."""
import json

import pytest
from streamlit.testing.v1 import AppTest


def fx_review():
    start, end = "2021-11-08", "2026-11-08"
    coverage = {
        "meritz": {
            "date_basis": "BROKER_TRANSACTION_DATE", "status": "COMPLETE", "row_count": 1,
            "windows": [{"from_date": start, "to_date": end, "status": "COMPLETE", "row_count": 1}],
            "gaps": [], "issues": [],
        },
        "toss": {
            "date_basis": "KST_SETTLEMENT_DATE", "status": "PARTIAL", "row_count": 2,
            "windows": [{"from_date": "2022-01-01", "to_date": end, "status": "COMPLETE", "row_count": 2}],
            "gaps": [{"from_date": start, "to_date": "2021-12-31"}],
            "issues": ["COVERAGE_GAP", "PRIVATE_UNEXPECTED_CODE"],
        },
    }
    meritz = {
        "provider": "meritz", "direction": "FOREIGN_BUY", "day": "2026-11-08",
        "date_basis": "BROKER_TRANSACTION_DATE", "currency": "USD", "amount_krw": "146788",
        "amount_fx": "100.125", "applied_rate": "1467.8887", "state": "BROKER_REPORTED_EXCHANGE",
        "native_id": "PRIVATE_NATIVE_ID",
    }
    toss_usd = {
        "provider": "toss", "direction": "EXCHANGE_IN", "day": "2026-11-07",
        "date_basis": "KST_SETTLEMENT_DATE", "currency": "USD", "amount_krw": None,
        "amount_fx": "2.009", "applied_rate": "1480.1234", "state": "UNPAIRED_CURRENCY_LEG",
    }
    toss_krw = {
        **toss_usd, "direction": "EXCHANGE_OUT", "currency": "KRW", "amount_krw": "3000",
        "amount_fx": None, "applied_rate": None, "state": "CANCELLATION_REVIEW",
    }
    return {
        "contract": "chronos.broker_fx_review.v1", "from_date": start, "to_date": end, "status": "PARTIAL",
        "coverage": coverage, "rows": [meritz, toss_usd, toss_krw], "canonical_write": False,
        "financial_import_allowed": False, "account_id": "PRIVATE_ACCOUNT",
    }


def app():
    import streamlit as st

    from tests.test_broker_fx_review_ui import fx_review
    from ui.broker_fx_review_panel import render_broker_fx_review_panel

    def load():
        st.session_state["fx_calls"] = st.session_state.get("fx_calls", 0) + 1
        if st.session_state.get("fx_error"):
            raise ValueError("PRIVATE_FAILURE_BODY")
        return st.session_state.get("fx_dto", fx_review())

    render_broker_fx_review_panel(load_review=load)


def test_explicit_review_formats_both_providers_and_individual_currency_rows():
    at = AppTest.from_function(app).run()
    assert not at.exception and "fx_calls" not in at.session_state and not at.dataframe
    at.run()
    assert "fx_calls" not in at.session_state
    assert len(at.button) == 1

    at.button[0].click().run()
    assert not at.exception and at.session_state["fx_calls"] == 1
    coverage, rows = (element.value for element in at.dataframe)
    assert coverage["조회 상태"].tolist() == ["조회 완료", "조회 완료", "미확인 구간"]
    assert rows["증권사"].tolist() == ["메리츠", "토스", "토스"]
    assert rows["통화"].tolist() == ["USD", "USD", "KRW"]
    assert rows["원화 금액"].tolist() == ["146,788.00", "—", "3,000.00"]
    assert rows["외화 금액"].tolist() == ["100.13", "2.01", "—"]
    assert rows["적용환율"].tolist() == ["1,467.89", "1,480.12", "—"]
    assert rows["검토 상태"].tolist() == ["증권사 환전 내역", "통화별 행 · 연결 미확인", "취소 확인 필요"]
    assert at.warning
    assert "PRIVATE" not in json.dumps(at.session_state["broker_fx_review_cached"])
    assert fx_review()["rows"][1]["applied_rate"] == "1480.1234"

    at.run()
    assert at.session_state["fx_calls"] == 1


def test_failed_reader_clears_previous_result_and_hides_exception():
    at = AppTest.from_function(app).run()
    at.button[0].click().run()
    at.session_state["fx_error"] = True
    at.button[0].click().run()
    assert not at.exception and not at.dataframe
    assert "broker_fx_review_cached" not in at.session_state
    assert "PRIVATE" not in at.error[0].value


@pytest.mark.parametrize("change", [
    {"contract": "private.v0"}, {"financial_import_allowed": True}, {"canonical_write": True},
    {"from_date": "2026-12-31"},
])
def test_rejects_wrong_dto_authority_and_date_range(change):
    at = AppTest.from_function(app)
    at.session_state["fx_dto"] = {**fx_review(), **change}
    at.run().button[0].click().run()
    assert not at.exception and not at.dataframe and at.error


def test_unverified_toss_pair_is_never_projected_as_a_two_currency_row():
    at = AppTest.from_function(app)
    result = fx_review()
    result["rows"][1]["amount_krw"] = "3000"
    at.session_state["fx_dto"] = result
    at.run().button[0].click().run()
    assert not at.exception and not at.dataframe and at.error

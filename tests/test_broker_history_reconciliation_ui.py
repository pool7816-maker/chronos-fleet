"""Tests use synthetic broker and ledger comparison projections only."""
import json

import pytest
from streamlit.testing.v1 import AppTest

from broker_history_reconciliation import CONTRACT, KIND_LABELS, STATE_LABELS


def history_review():
    start, end = "2021-11-08", "2026-11-08"
    coverage = {
        "meritz": {
            "date_basis": "BROKER_TRANSACTION_DATE", "status": "COMPLETE", "row_count": 2,
            "windows": [{"from_date": start, "to_date": end, "status": "COMPLETE", "row_count": 2}],
            "gaps": [], "issues": [],
        },
        "toss": {
            "date_basis": "KST_SETTLEMENT_DATE", "status": "PARTIAL", "row_count": 3,
            "windows": [{"from_date": "2022-01-01", "to_date": end, "status": "COMPLETE", "row_count": 3}],
            "gaps": [{"from_date": start, "to_date": "2021-12-31"}],
            "issues": ["COVERAGE_GAP", "PRIVATE_UNEXPECTED_REASON"],
        },
    }
    trade = {
        "provider": "meritz", "state": "POSSIBLE_MATCH", "day_candidates": ["2026-11-03", "2026-11-05"],
        "ticker": "BAC", "action": "BUY", "quantity": "3.0005", "unit_price": "54.445",
        "currency": "USD", "kind": "TRADE", "candidate_count": 1, "amount": "163.3500",
        "net_amount": "163.3545", "amount_krw": "236430.50", "commission": "0.0045", "tax": "0",
        "evidence_ref": "PRIVATE_NATIVE_ID", "possible_ledger_ids": [87654], "ledger_id": 87654,
    }
    deposit = {
        **trade, "provider": "toss", "state": "NON_TRADE", "day_candidates": ["2026-11-06"],
        "ticker": None, "action": None, "quantity": None, "unit_price": None, "currency": "KRW",
        "kind": "DEPOSIT", "candidate_count": 0, "amount": "85000", "net_amount": "85000",
        "amount_krw": None, "commission": None, "tax": None,
    }
    return {
        "contract": CONTRACT, "status": "PARTIAL", "from_date": start, "to_date": end,
        "coverage": coverage, "canonical_write": False, "financial_import_allowed": False,
        "completeness_certified": False,
        "source_rows": [
            trade, {**trade, "state": "AMBIGUOUS_MATCH", "candidate_count": 2}, deposit,
            {**deposit, "state": "CANCELLATION"}, {**trade, "state": "SOURCE_ONLY", "provider": "toss"},
        ],
        "ledger_rows": [{**trade, "provider": "ledger", "state": "LEDGER_ONLY", "candidate_count": 0}],
        "account_id": "PRIVATE_ACCOUNT_ID",
    }


def app():
    import streamlit as st

    from tests.test_broker_history_reconciliation_ui import history_review
    from ui.broker_history_reconciliation_panel import render_broker_history_reconciliation_panel

    def load():
        st.session_state["history_calls"] = st.session_state.get("history_calls", 0) + 1
        if st.session_state.get("history_error"):
            raise ValueError("PRIVATE_FAILURE")
        return st.session_state.get("history_dto", history_review())

    render_broker_history_reconciliation_panel(load_review=load)


def test_explicit_reader_formats_scope_rows_without_projecting_native_ids():
    at = AppTest.from_function(app).run()
    at.run()
    assert not at.exception and not at.dataframe and "history_calls" not in at.session_state
    assert len(at.button) == 1 and not at.selectbox

    at.button[0].click().run()
    assert not at.exception and at.session_state["history_calls"] == 1
    coverage, rows = (element.value for element in at.dataframe)
    assert coverage["조회 상태"].tolist() == ["조회 완료", "조회 완료", "미확인 구간"]
    assert rows["자료"].tolist() == ["메리츠", "메리츠", "토스", "토스", "토스", "기존 장부"]
    assert rows["날짜 후보"].iloc[0] == "2026-11-03 · 2026-11-05"
    assert rows["단가"].iloc[0] == "54.45"
    assert rows["원천 금액"].iloc[2] == "85,000.00"
    assert rows["원천 정산액"].iloc[0] == "163.35"
    assert rows["대응 후보"].tolist()[:2] == ["1", "2"]
    assert rows["대조 상태"].tolist() == [STATE_LABELS[row["state"]] for row in
                                        history_review()["source_rows"] + history_review()["ledger_rows"]]
    cache = json.dumps(at.session_state["broker_history_reconciliation_cached"])
    assert "PRIVATE" not in cache and "87654" not in cache


def test_structured_filters_narrow_rows_without_reloading():
    at = AppTest.from_function(app).run().button[0].click().run()
    at.selectbox[0].select("DEPOSIT").run()
    assert at.dataframe[-1].value["거래 유형"].tolist() == [KIND_LABELS["DEPOSIT"]] * 2
    at.selectbox[1].select("CANCELLATION").run()
    assert at.dataframe[-1].value["대조 상태"].tolist() == [STATE_LABELS["CANCELLATION"]]
    assert at.session_state["history_calls"] == 1


def test_failed_read_clears_cached_rows_and_hides_exception():
    at = AppTest.from_function(app).run().button[0].click().run()
    at.session_state["history_error"] = True
    at.button[0].click().run()
    assert not at.exception and not at.dataframe
    assert "broker_history_reconciliation_cached" not in at.session_state
    assert "PRIVATE" not in at.error[0].value


@pytest.mark.parametrize("changes", [
    {"canonical_write": True}, {"financial_import_allowed": True}, {"completeness_certified": True},
    {"contract": "private.v0"}, {"source_rows": None},
])
def test_rejects_non_review_authority_or_invalid_dto(changes):
    at = AppTest.from_function(app)
    at.session_state["history_dto"] = {**history_review(), **changes}
    at.run().button[0].click().run()
    assert not at.exception and not at.dataframe and at.error


def test_source_coverage_gap_is_visible_even_when_projection_completed():
    at = AppTest.from_function(app)
    at.session_state["history_dto"] = {**history_review(), "status": "COMPLETE"}
    at.run().button[0].click().run()
    assert not at.exception and at.warning
    assert "미확인 구간" in at.dataframe[0].value["조회 상태"].tolist()


def test_dividend_comparison_is_opt_in_and_keeps_money_basis_and_private_fields_separate():
    at = AppTest.from_function(app)
    at.session_state["history_dto"] = {**history_review(), "dividend_review": [{
        "provider": "meritz", "day": "2026-11-06", "ticker": "GDE",
        "basis": "MERITZ_FOREIGN_AMOUNT", "currency": None, "broker_amount": "7.1250",
        "ledger_amount": "7.125", "candidate_count": 1, "status": "MERITZ_AMOUNT_REVIEW",
        "raw_id": "PRIVATE_DIVIDEND_ID", "memo": "PRIVATE_DIVIDEND_MEMO",
    }]}
    at.run().button[0].click().run()
    assert not at.exception and len(at.dataframe) == 2
    at.checkbox(key="broker_history_reconciliation_dividend_review").check().run()
    assert not at.exception and at.session_state["history_calls"] == 1
    dividends = at.dataframe[-1].value
    assert dividends["자료"].tolist() == ["메리츠"]
    assert dividends["일자 기준"].tolist() == ["거래일"]
    assert dividends["통화"].tolist() == ["미확인"]
    assert dividends["증권사 금액"].tolist() == dividends["기존 원장 USD 순입금"].tolist() == ["7.13"]
    assert dividends["검토 상태"].tolist() == ["메리츠 금액 기준 확인 필요"]
    assert "PRIVATE" not in json.dumps(at.session_state["broker_history_reconciliation_cached"])

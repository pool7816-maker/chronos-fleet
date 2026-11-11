"""Synthetic-only coverage for the explicit broker sync review screen."""

import json

import pytest
from streamlit.testing.v1 import AppTest


STAMP = "2026-11-10T10:20:02+09:00"


def review_fixture():
    from broker_sync_review import AMOUNT_LABELS, REASON_LABELS

    item = {"kind": "TRADE", "provider": "meritz", "day": "2026-11-09", "ticker": "QQQ",
            "state": "POSSIBLE_MATCH", "quantity": "4.125", "amount": "12.345", "currency": "USD",
            "amount_basis": next(iter(AMOUNT_LABELS)), "reason_codes": [next(iter(REASON_LABELS))],
            "native_id": "PRIVATE_SOURCE"}
    return {"contract": "chronos.broker_ledger_sync_review.v1", "status": "READY_FOR_REVIEW",
            "through": "2026-11-09", "published_at": STAMP, "financial_import_allowed": False,
            "automatic_write_eligible_count": 0, "detail_truncated": True, "archive_order_count": 3,
            "groups": [{"kind": "TRADE", "provider": "meritz", "count": 1, "possible_matches": 1,
                        "confirmation_required": 0, "cancelled": 0}],
            "items": [item, {**item, "kind": "FX", "provider": "toss", "ticker": None, "quantity": None}]}


def snapshot_fixture():
    from broker_sync_snapshot import CONTRACT

    def resource(row):
        return {"status": "CURRENT", "observed_at": STAMP, "row_count": 1, "rows": [row]}

    position = {"symbol": "QQQ", "currency": "USD", "quantity": "5.456", "account": "PRIVATE_HOLDING"}
    return {"contract": CONTRACT, "status": "CURRENT", "checked_at": STAMP, "last_run_at": STAMP,
            "financial_import_allowed": False, "settled_cash_certified": False, "accounts": {
                "meritz": {"status": "CURRENT", "cohort_at": STAMP, "holdings": resource(position),
                           "cash": resource({"currency": "USD", "balance": "9.02", "estimated_balance": "2.01"})},
                "toss": {"status": "CURRENT", "cohort_at": STAMP, "holdings": resource(position),
                         "cash": resource({"currency": "USD", "buying_power": "11.255"})}}}


def app():
    import streamlit as st

    from tests.test_broker_sync_panel import review_fixture, snapshot_fixture
    from ui.broker_sync_panel import render_broker_sync_panel

    def read(key, fixture):
        st.session_state[key + "_calls"] = st.session_state.get(key + "_calls", 0) + 1
        if st.session_state.get(key + "_failure"):
            raise OSError("PRIVATE_FAILURE")
        return st.session_state.get(key + "_dto", fixture())

    render_broker_sync_panel(load_review=lambda: read("review", review_fixture),
                             load_accounts=lambda: read("snapshot", snapshot_fixture))


def test_explicit_button_and_filtered_details_never_reload_or_cache_native_ids():
    at = AppTest.from_function(app).run()
    at.run()
    assert len(at.button) == 1 and not at.dataframe and not at.exception
    assert "review_calls" not in at.session_state and "snapshot_calls" not in at.session_state

    at.button[0].click().run()
    assert not at.exception and not at.error
    summary, positions, cash, groups, items = [frame.value for frame in at.dataframe]
    assert len(summary) == 4 and len(groups) == 1
    assert positions["수량"].tolist() == ["5.46", "5.46"]
    assert cash["증권사"].tolist() == ["메리츠", "메리츠", "토스"]
    assert cash["금액 종류"].tolist() == ["외화 잔고", "예상 외화 잔고", "주문 가능 금액"]
    assert cash["금액"].tolist() == ["9.02", "2.01", "11.26"]
    assert items["금액"].tolist() == ["12.35", "12.35"]
    assert items["수량"].tolist() == ["4.13", "미확인"]
    assert any("이 관측 검토 목록의 자동 반영 0건" in entry.value for entry in at.caption)
    assert any("메리츠 결제 매매 연결" in entry.value for entry in at.caption)
    assert any("상세 표는 일부 행" in entry.value for entry in at.caption)

    at.selectbox[0].select("FX").run()
    assert at.dataframe[-1].value["자료"].tolist() == ["토스"]
    assert at.session_state["review_calls"] == at.session_state["snapshot_calls"] == 1
    assert "PRIVATE" not in json.dumps(at.session_state["broker_sync_cached"])


def test_stale_review_and_unavailable_account_remain_distinct():
    at = AppTest.from_function(app)
    at.session_state["review_dto"] = {**review_fixture(), "status": "SOURCE_STALE",
                                     "groups": [], "items": [], "detail_truncated": False}
    snapshot = snapshot_fixture()
    snapshot["status"] = "PARTIAL"
    snapshot["accounts"]["meritz"].update(status="UNAVAILABLE", cohort_at=None)
    snapshot["accounts"]["meritz"]["holdings"].update(status="UNPAIRED", rows=None)
    snapshot["accounts"]["meritz"]["cash"].update(status="STALE", rows=None)
    at.session_state["snapshot_dto"] = snapshot
    at.run().button[0].click().run()
    assert not at.exception and len(at.warning) == 2
    assert at.dataframe[1].value["증권사"].tolist() == ["토스"]
    assert at.dataframe[2].value["금액 종류"].tolist() == ["주문 가능 금액"]
    assert "최신 관측 대기" in at.dataframe[0].value["자료 상태"].tolist()
    assert len(at.dataframe) == 3 and not at.selectbox


@pytest.mark.parametrize("key", ["review", "snapshot"])
def test_failed_reload_erases_stale_display_and_suppresses_source_error(key):
    at = AppTest.from_function(app).run().button[0].click().run()
    assert at.dataframe
    at.session_state[key + "_failure"] = True
    at.button[0].click().run()
    assert not at.exception and not at.dataframe and at.error
    assert "PRIVATE" not in at.error[0].value
    assert "broker_sync_cached" not in at.session_state


def test_view_expires_at_next_collection_boundary_without_background_read(monkeypatch):
    import ui.broker_sync_panel as panel

    monkeypatch.setattr(panel, "_view_cycle", lambda: ("2026-11-10", False))
    at = AppTest.from_function(app).run().button[0].click().run()
    assert at.dataframe
    monkeypatch.setattr(panel, "_view_cycle", lambda: ("2026-11-10", True))
    at.run()
    assert not at.exception and not at.dataframe
    assert "broker_sync_cached" not in at.session_state
    assert at.session_state["review_calls"] == at.session_state["snapshot_calls"] == 1


@pytest.mark.parametrize("key,changes", [
    ("review", {"financial_import_allowed": True}),
    ("review", {"automatic_write_eligible_count": 1}),
    ("snapshot", {"settled_cash_certified": True}),
])
def test_rejects_dto_with_financial_write_or_settlement_claims(key, changes):
    at = AppTest.from_function(app)
    fixture = review_fixture if key == "review" else snapshot_fixture
    at.session_state[key + "_dto"] = {**fixture(), **changes}
    at.run().button[0].click().run()
    assert not at.exception and not at.dataframe and at.error

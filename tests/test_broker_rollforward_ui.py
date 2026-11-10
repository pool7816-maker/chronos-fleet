"""Streamlit checks for date provenance and freshness on both long review buttons."""
import json

from streamlit.testing.v1 import AppTest


def metadata(status, reason=None):
    return {"status": status, "baseline_through": "2026-11-07", "collection_at": "2026-11-08T20:35:12Z",
            "reason": reason, "sources": [
                {"resource": "meritz.overseas_orders", "date_basis": "ORDER_DATE",
                 "covered_through": "2026-11-07", "state": "FAILED", "gap_days": 1},
                {"resource": "toss.closed_orders", "date_basis": "KST_ORDERED_AT",
                 "covered_through": "2026-11-07", "state": "NOT_COLLECTED", "gap_days": None},
                {"resource": "toss.fx", "date_basis": "KST_SETTLEMENT_DATE",
                 "covered_through": "2026-11-08", "state": "COMPLETE", "gap_days": 0},
            ], "changes": [
                {"resource": "meritz.overseas_orders", "day": "2026-11-07", "previous_rows": 2,
                 "current_rows": 0, "cancellations": 0, "evidence_ref": "PRIVATE_CHANGE_REF"},
                {"resource": "toss.fx", "day": "2026-11-07", "previous_rows": 1,
                 "current_rows": 1, "cancellations": 1},
            ]}


def app():
    import streamlit as st

    from tests.test_broker_fx_review_ui import fx_review
    from tests.test_broker_history_reconciliation_ui import history_review
    from tests.test_broker_rollforward_ui import metadata
    from ui.broker_fx_review_panel import render_broker_fx_review_panel
    from ui.broker_history_reconciliation_panel import render_broker_history_reconciliation_panel

    def load_history():
        st.session_state["history_calls"] = st.session_state.get("history_calls", 0) + 1
        review = history_review()
        review["source_rows"][0].update(resource=st.session_state.get("source_override", "meritz.overseas_orders"),
                                        source_day="2026-11-03")
        return {**review, "rollforward": metadata("STALE", "PUBLICATION_STALE")}

    def load_fx():
        st.session_state["fx_calls"] = st.session_state.get("fx_calls", 0) + 1
        if st.session_state.get("baseline_only"):
            return fx_review()
        return {**fx_review(), "rollforward": {**metadata("CURRENT"), "changes_truncated": True}}

    render_broker_fx_review_panel(load_review=load_fx)
    render_broker_history_reconciliation_panel(load_review=load_history)


def test_history_retains_stale_verified_rows_with_separate_order_and_match_dates():
    at = AppTest.from_function(app).run()
    assert "history_calls" not in at.session_state and "fx_calls" not in at.session_state
    at.button(key="broker_history_reconciliation_load").click().run()
    assert not at.exception and not at.error
    assert at.session_state["history_calls"] == 1 and "fx_calls" not in at.session_state
    assert any("마지막으로 검증한 대조본" in item.value for item in at.warning)
    assert any("더 새로 보관된 수집 자료" in item.value for item in at.caption)
    sources, changes, _, rows = [table.value for table in at.dataframe]
    assert sources["자료"].tolist() == ["메리츠 해외 주문", "토스 종료 주문"]
    assert sources["최신 조회 상태"].tolist() == ["조회 실패", "정기 수집 범위 밖"]
    assert changes["이전 관측 행"].tolist() == [2] and changes["현재 관측 행"].tolist() == [0]
    assert rows["조회 날짜 기준"].iloc[0] == "주문일"
    assert rows["조회 기준일"].iloc[0] == "2026-11-03"
    assert rows["날짜 후보"].iloc[0] == "2026-11-03 · 2026-11-05"
    assert "PRIVATE" not in json.dumps(at.session_state["broker_history_reconciliation_cached"])
    at.selectbox(key="broker_history_reconciliation_state").select("CANCELLATION").run()
    assert at.session_state["history_calls"] == 1 and not at.error


def test_fx_shows_current_status_and_filters_metadata_to_fx():
    at = AppTest.from_function(app).run().button(key="broker_fx_review_load").click().run()
    assert not at.exception and not at.error
    assert any("정기 수집 반영본" in item.value and "2026-11-09 05:35 KST" in item.value
               for item in at.caption)
    assert any("변경 목록에 표시 한도" in item.value for item in at.caption)
    sources, changes, _, rows = [table.value for table in at.dataframe]
    assert sources["자료"].tolist() == ["토스 환전 통화별 관측"]
    assert changes["최신 보관본 취소 관측 행"].tolist() == [1]
    assert rows["통화"].tolist() == ["USD", "USD", "KRW"]


def test_unpublished_baseline_is_distinguished_from_latest_collection():
    at = AppTest.from_function(app)
    at.session_state["baseline_only"] = True
    at.run().button(key="broker_fx_review_load").click().run()
    assert not at.exception and not at.error
    assert any("5년 보관 기준본" in item.value for item in at.info)
    assert any("아직 없습니다" in item.value for item in at.caption)


def test_invalid_derived_provenance_clears_previous_history():
    at = AppTest.from_function(app).run().button(key="broker_history_reconciliation_load").click().run()
    assert not at.error and at.dataframe
    at.session_state["source_override"] = "toss.transactions"
    at.button(key="broker_history_reconciliation_load").click().run()
    assert not at.exception and at.error and not at.dataframe
    assert "broker_history_reconciliation_cached" not in at.session_state


def derived_app():
    from broker_collection_plan import HISTORY_DATE_BASIS
    from broker_rollforward_merge import merge_windows
    from broker_rollforward_views import load_fx_view, load_history_view
    from tests.test_broker_rollforward_merge import START, scope, trade, window
    from ui.broker_fx_review_panel import render_broker_fx_review_panel
    from ui.broker_history_reconciliation_panel import render_broker_history_reconciliation_panel

    order = {**trade(), "provider": "meritz", "kind": "ORDER", "currency": "USD", "action": "BUY",
             "day_candidates": [START, "2026-11-06"]}
    rows = {"meritz.overseas_orders": [order], "toss.transactions": [
        trade(ref="1", currency="USD", action="BUY"), trade(ref="2", currency="USD", action="BUY")],
        "toss.fx": [{"provider": "toss", "date_basis": "KST_SETTLEMENT_DATE", "day": START,
                     "direction": "EXCHANGE_IN", "currency": "USD", "amount_krw": None,
                     "amount_fx": "7.12", "applied_rate": "1400", "state": "UNPAIRED_CURRENCY_LEG"}]}
    windows = [window(resource, rows=rows.get(resource)) for resource in HISTORY_DATE_BASIS]
    windows.append(window("meritz.overseas_orders", time="01:10:00", ref="d", status="FAILED"))
    merged = merge_windows(windows, expected_scopes=[scope(resource) for resource in HISTORY_DATE_BASIS],
                           from_day=START, to_day=START)
    config = {"baseline_through": START}
    generation = {"merged": merged, "published_at": "2026-11-07T01:15:00+09:00", "toss_closed_orders": []}
    render_broker_fx_review_panel(load_review=lambda: load_fx_view(config, generation, False))
    render_broker_history_reconciliation_panel(load_review=lambda: load_history_view(
        config, generation, False, load_ledger=lambda first, last: ([], {}, [])))


def test_derived_views_feed_both_panels_without_collapsing_repeat_trades_or_losing_old_order():
    at = AppTest.from_function(derived_app).run().button(key="broker_history_reconciliation_load").click().run()
    assert not at.exception and not at.error
    history = at.dataframe[-1].value
    assert history["원천 구분"].tolist() == ["메리츠 해외 주문", "토스 정산 거래", "토스 정산 거래"]
    assert history["조회 날짜 기준"].tolist() == ["주문일", "결제일(KST)", "결제일(KST)"]
    assert history["조회 기준일"].tolist() == ["2026-11-03"] * 3
    assert at.dataframe[0].value["최신 조회 상태"].tolist()[1] == "조회 실패"

    at.button(key="broker_fx_review_load").click().run()
    assert not at.exception and not at.error
    fx = next(item.value for item in at.dataframe if "외화 금액" in item.value.columns)
    assert fx["외화 금액"].tolist() == ["7.12"]
    assert fx["날짜 기준"].tolist() == ["한국시간 결제일"]

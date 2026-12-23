"""Explicit-click view of recently committed broker collection evidence."""
from broker_collection_plan import HISTORY_DATE_BASIS, SNAPSHOT_RESOURCES
from broker_collection_review import DETAIL_LIMIT
from broker_history_reconciliation import KIND_LABELS
from broker_review import LABELS
from record_taxonomy import TRADE_ACTIONS
from ui.broker_review_panel import _display_number
from ui.broker_rollforward_panel import RESOURCE_LABELS


_RESOURCES = {code: label for code, label in RESOURCE_LABELS.items()
              if code in HISTORY_DATE_BASIS or code in SNAPSHOT_RESOURCES}
_FX_DIRECTIONS = {
    "FOREIGN_BUY": "외화 매수", "FOREIGN_SELL": "외화 매도",
    "EXCHANGE_IN": "환전 입금", "EXCHANGE_OUT": "환전 출금", "CANCELLATION": "취소",
}
_FX_STATES = {
    "BROKER_REPORTED_EXCHANGE": "증권사 보고",
    "PROCESSING_UNCONFIRMED": "처리 미확인",
    "CANCELLATION_REVIEW": "취소 검토",
    "UNPAIRED_CURRENCY_LEG": "통화별 관측",
}


def _stamp(value):
    return value[:19].replace("T", " ") if value else "—"


def _period(window):
    return f"{window['from_day']} ~ {window['to_day']}" if window and window["from_day"] else "—"


def _summary(resource, value):
    attempt, complete = value["attempt"], value["complete"]
    status = LABELS[attempt["status"]] if attempt else "조회 이력 미확인"
    return {
        "자료": _RESOURCES[resource],
        "일자 기준": LABELS.get(HISTORY_DATE_BASIS.get(resource), "시점 관측"),
        "마지막 조회 결과": status,
        "마지막 조회(KST)": _stamp(attempt["attempt_at"]) if attempt else "—",
        "최근 요청 구간": _period(attempt),
        "연속 조회 완료일": value["last_day"] or "—",
        "남은 일수": str(value["gap_days"]) if value["gap_days"] is not None else "—",
        "마지막 성공 자료 보관(KST)": _stamp(complete["stored_at"]) if complete else "—",
    }


def _detail_rows(resource, rows):
    if resource.endswith(".holdings"):
        return [{"종목": row["symbol"] or "미확인", "통화": row["currency"] or "미확인",
                 "수량": _display_number(row["quantity"])} for row in rows]
    if resource == "meritz.cash":
        return [{"통화": row["currency"] or "미확인", "외화 잔고": _display_number(row["balance"]),
                 "예상 외화 잔고": _display_number(row["estimated_balance"])} for row in rows]
    if resource == "toss.cash":
        return [{"통화": row["currency"] or "미확인",
                 "주문 가능 금액": _display_number(row["buying_power"])} for row in rows]
    if resource.endswith(".fx"):
        return [{"일자": row["day"], "구분": _FX_DIRECTIONS[row["direction"]], "통화": row["currency"],
                 "원화 금액": _display_number(row["amount_krw"]), "외화 금액": _display_number(row["amount_fx"]),
                 "적용환율": _display_number(row["applied_rate"]), "관측 상태": _FX_STATES[row["state"]]}
                for row in rows]
    return [{"일자": row["day"], "유형": KIND_LABELS[row["kind"]],
             "방향": TRADE_ACTIONS.get(row["action"], "—"), "종목": row["symbol"] or "미확인",
             "수량": _display_number(row["quantity"]), "통화": row["currency"] or "미확인",
             "원천 금액": _display_number(row["amount"]), "원화 금액": _display_number(row["amount_krw"]),
             "원천 정산액": _display_number(row["net_amount"]),
             "취소 관측": "있음" if row["cancellation"] else "—"} for row in rows]


def _render_monitor(st, load_monitor, key_prefix):
    key = key_prefix + "_monitor_cached"
    if st.button("증권사 운영 감시 확인", key=key_prefix + "_monitor_load"):
        try:
            st.session_state[key] = load_monitor()
        except (OSError, ValueError, TypeError, KeyError):
            st.session_state[key] = {"state": "INVALID", "issues": []}
    status = st.session_state.get(key)
    if status is None:
        return
    if status["state"] == "OBSERVED_OK":
        if status.get("pipeline_checking"):
            st.info("증권사 수집·원장 확인서 갱신을 확인 중입니다.")
        else:
            st.caption("증권사 수집·대조본 감시에서 확인할 문제가 없습니다.")
    elif status["state"] == "ATTENTION":
        for issue in status["issues"]:
            st.warning(issue["label"])
    else:
        st.info("현재 증권사 감시 기록을 확인할 수 없습니다.")
    if status.get("observed_at"):
        from datetime import datetime
        from broker_collection_plan import KST
        observed = datetime.fromisoformat(status["observed_at"]).astimezone(KST)
        st.caption(f"감시 확인 {observed:%Y-%m-%d %H:%M:%S} KST")


def render_broker_collection_panel(*, load_review, load_monitor=None, key_prefix="broker_collection"):
    import streamlit as st

    with st.expander("증권사 정기 수집 자료", expanded=False):
        st.caption("버튼을 누르면 로컬에 보관된 최근 수집 자료를 읽습니다. 5년 대조표와 금융 원장은 별도로 관리됩니다.")
        if load_monitor is not None:
            _render_monitor(st, load_monitor, key_prefix)
        key = key_prefix + "_cached"
        if st.button("최신 수집 자료 확인", key=key_prefix + "_load"):
            st.session_state.pop(key, None)
            try:
                st.session_state[key] = load_review()
            except Exception:
                st.error("검증된 정기 수집 자료를 읽지 못했습니다.")
                return
        review = st.session_state.get(key)
        if review is None:
            return
        if review["last_run_at"] is None:
            st.info("완료된 수집 회차가 아직 없습니다.")
        else:
            st.caption(f"마지막 보관 회차 {_stamp(review['last_run_at'])} KST · 자료 확인 {_stamp(review['checked_at'])} KST")
        resources = review["resources"]
        st.dataframe([_summary(resource, resources[resource]) for resource in _RESOURCES if resource in resources],
                     hide_index=True, width="stretch")
        st.caption("남은 일수는 각 자료의 날짜 기준으로 어제까지 계산합니다. 주문·정산·환전 행은 서로 합산하지 않습니다.")
        if review["chain_limited"]:
            st.warning("최근 확인 범위 안에서 마지막 성공 자료를 찾지 못한 항목이 있습니다.")
        if not resources:
            return

        resource = st.selectbox("수집 자료 상세", [key for key in _RESOURCES if key in resources],
                                format_func=_RESOURCES.__getitem__, key=key_prefix + "_resource")
        attempt, complete = (resources[resource][key] for key in ("attempt", "complete"))
        if complete is None:
            st.info("확인 가능한 성공 자료가 없습니다.")
            return
        if not attempt or attempt["status"] != "COMPLETE":
            st.warning("최신 회차에서 이 자료를 완료하지 못해 이전에 검증한 자료를 표시합니다.")
        if complete["from_day"]:
            st.caption(f"성공한 요청 구간 {_period(complete)}")
        rows = complete["rows"]
        st.caption(f"자료 보관 {_stamp(complete['stored_at'])} KST · 관측 {complete['row_count']:,}행")
        if rows:
            st.dataframe(_detail_rows(resource, rows), hide_index=True, width="stretch")
            if complete["row_count"] > len(rows):
                st.caption(f"이 화면에는 처음 {DETAIL_LIMIT}행을 표시합니다.")
        else:
            st.info("이 범위에서 반환된 관측 행이 없습니다.")
        if resource.endswith(".cash"):
            st.caption("외화 잔고와 주문 가능 금액은 증권사가 보고한 값입니다. 결제 현금은 별도 확인이 필요합니다.")

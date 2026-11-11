"""Explicit local review of broker observations and pending ledger inputs."""

from datetime import datetime
import re

from broker_collection_plan import KST
from broker_monitor import _DUE
from broker_review import LABELS
from broker_sync_review import AMOUNT_LABELS, CONTRACT, KIND_LABELS, REASON_LABELS, STATE_LABELS
from broker_sync_snapshot import CONTRACT as SNAPSHOT_CONTRACT
from ui.broker_review_panel import _display_number
from ui.broker_rollforward_panel import RESOURCE_LABELS, _count, iso_day


_PROVIDERS = {"meritz": LABELS["MERITZ"], "toss": LABELS["TOSS"],
              "ledger": "기존 장부", None: "증권사 미확인"}
_REVIEW_STATES = {
    "READY_FOR_REVIEW": "원장 반영 전 검토 자료",
    "SOURCE_STALE": "수집 또는 대조본 갱신 대기",
    "UNAVAILABLE": "원장 검토 자료 미확인",
}
_SNAPSHOT_STATES = {
    "CURRENT": "관측 확인", "PARTIAL": "일부 계좌 관측 미확인", "UNAVAILABLE": "관측 미확인",
    "MISSING": "관측 없음", "INCOMPLETE": "조회 미완료", "STALE": "최신 관측 대기",
    "TRUNCATED": "일부 행 미확인", "MALFORMED": "관측 형식 미확인",
    "INCONSISTENT": "조회 시각 또는 자료 불일치", "UNPAIRED": "보유·현금 관측 시점 불일치",
}
_KINDS = {"ALL": "전체 거래 유형", **KIND_LABELS}
_CASH_FIELDS = {
    "meritz": {"balance": "외화 잔고", "estimated_balance": "예상 외화 잔고"},
    "toss": {"buying_power": "주문 가능 금액"},
}
_UNKNOWN = "미확인"


def _view_cycle():
    now = datetime.now(KST)
    return now.date().isoformat(), now.time() >= _DUE


def _stamp(value):
    if value is None:
        return _UNKNOWN
    if not isinstance(value, str) or len(value) > 48:
        raise ValueError()
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() is None:
        raise ValueError()
    return stamp.astimezone(KST).strftime("%Y-%m-%d %H:%M KST")


def _symbol(value):
    return value if isinstance(value, str) and re.fullmatch(r"[A-Z0-9][A-Z0-9.^-]{0,22}", value) else _UNKNOWN


def _currency(value):
    return value if isinstance(value, str) and re.fullmatch(r"[A-Z]{3}", value) else _UNKNOWN


def _list(value):
    if not isinstance(value, list):
        raise ValueError()
    return value


def _review_row(item):
    return item["kind"], {
        "자료": _PROVIDERS[item["provider"]],
        "거래 유형": KIND_LABELS[item["kind"]],
        "원천 일자": iso_day(item["day"]) if item["day"] is not None else _UNKNOWN,
        "종목": _symbol(item["ticker"]),
        "수량": _display_number(item["quantity"]),
        "금액": _display_number(item["amount"]),
        "통화": _currency(item["currency"]),
        "금액 기준": AMOUNT_LABELS[item["amount_basis"]] if item["amount_basis"] is not None else _UNKNOWN,
        "대조 상태": STATE_LABELS[item["state"]],
        "검토 근거": " · ".join(REASON_LABELS[reason] for reason in _list(item["reason_codes"])) or "—",
    }


def _project_review(review):
    if (review["contract"] != CONTRACT or review["financial_import_allowed"] is not False
            or _count(review["automatic_write_eligible_count"]) != 0
            or type(review["detail_truncated"]) is not bool):
        raise ValueError()
    status = review["status"]
    groups, items = _list(review["groups"]), _list(review["items"])
    if status != "READY_FOR_REVIEW" and (groups or items):
        raise ValueError()
    return {
        "status": status,
        "status_label": _REVIEW_STATES[status],
        "through": iso_day(review["through"]) if review["through"] is not None else _UNKNOWN,
        "published": _stamp(review["published_at"]),
        "automatic": review["automatic_write_eligible_count"],
        "groups": [{"자료": _PROVIDERS[row["provider"]], "거래 유형": KIND_LABELS[row["kind"]],
                    "관측": _count(row["count"]), "가능 일치": _count(row["possible_matches"]),
                    "확인 필요": _count(row["confirmation_required"]), "취소 관측": _count(row["cancelled"])}
                   for row in groups],
        "items": [_review_row(item) for item in items],
        "truncated": review["detail_truncated"],
        "archive_orders": _count(review["archive_order_count"]),
    }


def _project_accounts(snapshot):
    if (snapshot["contract"] != SNAPSHOT_CONTRACT or snapshot["financial_import_allowed"] is not False
            or snapshot["settled_cash_certified"] is not False or set(snapshot["accounts"]) != set(_CASH_FIELDS)):
        raise ValueError()
    summary, holdings, cash = [], [], []
    for provider, money_fields in _CASH_FIELDS.items():
        account = snapshot["accounts"][provider]
        label = _PROVIDERS[provider]
        current = account["status"] == "CURRENT"
        cohort = _stamp(account["cohort_at"])
        for kind in ("holdings", "cash"):
            resource = account[kind]
            count, rows = resource["row_count"], resource["rows"]
            resource_status = resource["status"]
            summary.append({"증권사": label, "자료": RESOURCE_LABELS[f"{provider}.{kind}"],
                            "계좌 상태": _SNAPSHOT_STATES[account["status"]],
                            "자료 상태": _SNAPSHOT_STATES[resource_status],
                            "관측 시각": _stamp(resource["observed_at"]),
                            "관측 행": f"{_count(count):,}" if count is not None else _UNKNOWN})
            if not current:
                continue
            if resource_status != "CURRENT" or _count(count) != len(_list(rows)):
                raise ValueError()
            if kind == "holdings":
                holdings.extend({"증권사": label, "관측 기준": cohort, "종목": _symbol(row["symbol"]),
                                 "통화": _currency(row["currency"]), "수량": _display_number(row["quantity"])}
                                for row in rows)
            else:
                cash.extend({"증권사": label, "관측 기준": cohort, "통화": _currency(row["currency"]),
                             "금액 종류": field_label, "금액": _display_number(row[field])}
                            for row in rows for field, field_label in money_fields.items())
    return {"status": snapshot["status"], "status_label": _SNAPSHOT_STATES[snapshot["status"]],
            "last_run_at": _stamp(snapshot["last_run_at"]), "summary": summary, "holdings": holdings, "cash": cash}


def _render_accounts(st, accounts):
    st.markdown("**자동 수집된 계좌 보유·현금 관측**")
    st.caption(f"{accounts['status_label']} · 마지막 수집 {accounts['last_run_at']}")
    if accounts["status"] != "CURRENT":
        st.warning("일부 계좌의 최신 보유·현금 자료를 확인해야 합니다.")
    st.dataframe(accounts["summary"], hide_index=True, width="stretch")
    if accounts["holdings"]:
        st.dataframe(accounts["holdings"], hide_index=True, width="stretch")
    if accounts["cash"]:
        st.dataframe(accounts["cash"], hide_index=True, width="stretch")
    st.caption("잔고·예상 잔고·주문 가능 금액을 각각 표시합니다. 결제 현금은 별도 근거가 필요합니다.")


def _render_review(st, review):
    st.markdown("**원장 반영 전 검토**")
    st.caption(f"{review['status_label']} · 대조본 {review['through']}까지 · 갱신 {review['published']}")
    st.caption(f"이 관측 검토 목록의 자동 반영 {review['automatic']:,}건 · 토스 과거 종료 주문 별도 보관 {review['archive_orders']:,}행")
    st.caption("메리츠 결제 확인과 실제 원장 반영 상태는 거래 화면의 ‘메리츠 결제 매매 연결’에서 확인합니다.")
    if review["status"] != "READY_FOR_REVIEW":
        st.warning(review["status_label"])
    if review["groups"]:
        st.dataframe(review["groups"], hide_index=True, width="stretch")
    if review["items"]:
        kind = st.selectbox("거래 유형", tuple(_KINDS), format_func=_KINDS.__getitem__, key="broker_sync_kind")
        rows = [row for code, row in review["items"] if kind in ("ALL", code)]
        if rows:
            st.dataframe(rows, hide_index=True, width="stretch")
        else:
            st.info("이 유형의 상세 검토 행이 없습니다.")
    if review["truncated"]:
        st.caption("상세 표는 일부 행을 표시합니다. 집계는 확인한 자료 전체를 기준으로 합니다.")


def render_broker_sync_panel(*, load_review, load_accounts):
    import streamlit as st

    with st.expander("증권사 자동 수집과 원장 반영 검토", expanded=False):
        st.caption("보관된 메리츠·토스 관측과 원장 검토 상태를 함께 봅니다.")
        cache_key = "broker_sync_cached"
        cycle = _view_cycle()
        if st.button("저장한 증권사 동기화 자료 보기", key="broker_sync_load"):
            st.session_state.pop(cache_key, None)
            try:
                review, accounts = _project_review(load_review()), _project_accounts(load_accounts())
                st.session_state[cache_key] = (cycle, review, accounts)
            except Exception:
                st.error("저장한 동기화 자료를 확인하지 못해 이전 결과를 지웠습니다.")
                return
        cached = st.session_state.get(cache_key)
        if cached is None:
            st.info("버튼을 누르면 저장된 자료를 읽습니다.")
            return
        checked_cycle, review, accounts = cached
        if checked_cycle != cycle:
            st.session_state.pop(cache_key, None)
            st.info("수집 기준 시간이 지났습니다. 버튼을 눌러 저장된 최신 자료를 확인하세요.")
            return
        _render_accounts(st, accounts)
        _render_review(st, review)
        st.caption("금액과 수량은 화면에서 소수점 두 자리로 표시합니다.")

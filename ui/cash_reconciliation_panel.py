"""거래·입력 페이지가 공유하는 브로커 현금 대사 UI."""

from __future__ import annotations

from datetime import date, datetime

import streamlit as st

from analyzers.cash_reconciliation import evaluate_cash_reconciliation
from database import (
    load_authoritative_portfolio_snapshot,
    load_cash_ledger_evidence,
    load_latest_strategy_cash_reconciliation,
    save_strategy_cash_reconciliation,
)


def load_cash_reconciliation_view() -> dict:
    """현금 대사, 거래원장, 권위 포트폴리오를 같은 읽기 모델로 합친다."""
    reconciliation = load_latest_strategy_cash_reconciliation()
    evidence = load_cash_ledger_evidence()
    portfolio = load_authoritative_portfolio_snapshot()
    status = evaluate_cash_reconciliation(
        reconciliation,
        portfolio_date=portfolio.get("date"),
        ledger_cash_usd=evidence.get("ledger_cash_usd"),
        latest_cash_event=evidence.get("latest_cash_event"),
    )
    return {
        "reconciliation": reconciliation,
        "evidence": evidence,
        "portfolio": portfolio,
        "status": status,
    }


def _status_message(status: dict) -> None:
    message = f"{status.get('label', '현금 상태')} — {status.get('reason', '')}"
    code = status.get("status")
    if code == "EXACT":
        st.success(message)
    elif code == "CARRIED_FORWARD":
        st.info(message)
    elif code in {"MISSING", "STALE", "CASH_EVENT_AFTER_RECONCILIATION"}:
        st.warning(message)
    else:
        st.error(message)


def render_cash_balance_summary(view: dict | None = None) -> dict:
    """브로커 잔고와 거래원장 잔고를 한눈에 표시한다."""
    view = view or load_cash_reconciliation_view()
    recon = view["reconciliation"]
    evidence = view["evidence"]
    status = view["status"]
    cols = st.columns(4)
    cols[0].metric(
        "브로커 USD",
        f"${float(recon.get('cash_usd')):,.2f}" if recon.get("cash_usd") is not None else "—",
    )
    cols[1].metric(
        "브로커 KRW",
        f"₩{float(recon.get('cash_krw')):,.0f}" if recon.get("cash_krw") is not None else "—",
    )
    cols[2].metric(
        "결제 가능 USD",
        f"${float(recon.get('settled_cash_available_usd')):,.2f}"
        if recon.get("settled_cash_available_usd") is not None else "—",
    )
    ledger = evidence.get("ledger_cash_usd")
    cols[3].metric("거래원장 USD", f"${float(ledger):,.2f}" if ledger is not None else "—")
    _status_message(status)
    st.caption(
        f"브로커 확인 {recon.get('date') or '없음'} · "
        f"포트폴리오 {view['portfolio'].get('date') or '없음'} · "
        "현금 사건이 없으면 최대 5영업일까지 자동 이월하며, 거래·입출금·배당·환전 뒤에는 즉시 재확인합니다."
    )
    return view


def render_cash_reconciliation_panel(
    *,
    key_prefix: str,
    heading: bool = True,
    show_summary: bool = True,
    force_collapsed: bool = False,
) -> dict:
    """브로커 잔고 직접 확인 폼. 거래원장 CASH 행은 수정하지 않는다."""
    toast_key = f"_{key_prefix}_cash_reconciliation_toast"
    if toast_key in st.session_state:
        st.toast(st.session_state.pop(toast_key), icon="✅")
    if heading:
        st.subheader("💵 브로커 현금 대사")
        st.caption(
            "브로커의 USD·KRW·결제 가능액을 한 묶음으로 확인합니다. "
            "이 입력은 거래나 입출금을 만들지 않고 현재 잔고만 대사합니다."
        )
    view = load_cash_reconciliation_view()
    if show_summary:
        render_cash_balance_summary(view)

    recon = view["reconciliation"]
    portfolio_date = view["portfolio"].get("date")
    default_date = date.today()
    if portfolio_date:
        try:
            default_date = datetime.strptime(portfolio_date, "%Y-%m-%d").date()
        except ValueError:
            pass
    expanded = False if force_collapsed else not bool(view["status"].get("ready"))
    with st.expander("브로커 잔고 맞추기 · 거래원장 수정 아님", expanded=expanded):
        st.caption(
            "금액이 변하지 않았다면 이전 값 그대로 저장할 수 있습니다. "
            "가격 스냅샷 날짜만 바뀐 경우에는 자동 이월되므로 매일 저장할 필요가 없습니다."
        )
        with st.form(f"{key_prefix}_cash_reconciliation_form"):
            left, right = st.columns(2)
            with left:
                as_of = st.date_input(
                    "브로커 기준일", value=default_date,
                    key=f"{key_prefix}_cash_asof",
                )
                cash_usd = st.number_input(
                    "USD 현금", min_value=0.0,
                    value=float(recon.get("cash_usd") or 0.0),
                    step=1.0, format="%.2f", key=f"{key_prefix}_cash_usd",
                )
            with right:
                cash_krw = st.number_input(
                    "KRW 현금", min_value=0.0,
                    value=float(recon.get("cash_krw") or 0.0),
                    step=1000.0, format="%.0f", key=f"{key_prefix}_cash_krw",
                )
                settled = st.number_input(
                    "결제완료·주문가능 USD", min_value=0.0,
                    value=float(recon.get("settled_cash_available_usd") or 0.0),
                    step=1.0, format="%.2f", key=f"{key_prefix}_settled_usd",
                )
            memo = st.text_input(
                "대사 메모 (선택)", value=str(recon.get("memo") or ""),
                key=f"{key_prefix}_cash_memo", placeholder="예: 브로커 잔고 화면 확인",
            )
            submitted = st.form_submit_button("💾 브로커 잔고 확인 저장")
            if submitted:
                try:
                    save_strategy_cash_reconciliation(
                        as_of.isoformat(), cash_usd=cash_usd, cash_krw=cash_krw,
                        settled_cash_available_usd=settled, memo=memo,
                    )
                except Exception as exc:
                    st.error(f"현금 대사 저장 실패 — 기존 묶음은 보존됩니다: {exc}")
                else:
                    st.session_state[toast_key] = "브로커 현금 잔고를 한 묶음으로 저장했습니다."
                    st.rerun()
    return view

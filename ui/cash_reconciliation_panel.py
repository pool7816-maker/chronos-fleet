"""거래·입력 페이지가 공유하는 브로커 현금 대사 UI."""

from __future__ import annotations

from datetime import date, datetime

import streamlit as st

from analyzers.cash_accounting import build_live_cash_accounting_view
from analyzers.mutation_sync import synchronize_portfolio_dependents
from config import CASH_RECONCILIATION_POLICY
from database import save_strategy_cash_reconciliation


def load_cash_reconciliation_view() -> dict:
    """현금 대사, 거래원장, 권위 포트폴리오를 같은 읽기 모델로 합친다."""
    return build_live_cash_accounting_view()


def _status_message(status: dict) -> None:
    message = f"{status.get('label', '현금 상태')} — {status.get('reason', '')}"
    code = status.get("status")
    if code == "EXACT":
        st.success(message)
    elif code == "CARRIED_FORWARD":
        st.info(message)
    elif code in {
        "MISSING", "SETTLEMENT_CONFIRMATION_STALE", "MIGRATED_REFERENCE",
        "CASH_EVENT_AFTER_RECONCILIATION",
    }:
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
    adjustment = evidence.get("latest_reconciliation_adjustment") or {}
    if adjustment:
        signed = float(adjustment.get("quantity") or 0.0) * (
            1.0 if adjustment.get("action") == "BUY" else -1.0)
        text = (
            f"최근 자동 원장 조정 {adjustment.get('date') or '—'} · "
            f"{signed:+,.2f} USD · 거래 #{adjustment.get('id') or '—'}"
        )
        if abs(signed) >= float(CASH_RECONCILIATION_POLICY["material_adjustment_usd"]):
            st.warning(text + " — 차이가 커서 누락 매매·배당·수수료가 없는지 확인하세요.")
        else:
            st.caption(text)
    st.caption(
        f"브로커 확인 {recon.get('date') or '없음'} · "
        f"포트폴리오 {view['portfolio'].get('date') or '없음'} · "
        "거래원장은 계속 사용합니다. 브로커 확인은 잔고 불일치가 있거나 기존 현금을 실제 주문에 쓸 때만 갱신합니다."
    )
    return view


def render_cash_reconciliation_panel(
    *,
    key_prefix: str,
    heading: bool = True,
    show_summary: bool = True,
    force_collapsed: bool = False,
) -> dict:
    """브로커 권위 잔고 저장과 CASH 원장 조정을 한 번에 수행하는 폼."""
    toast_key = f"_{key_prefix}_cash_reconciliation_toast"
    warning_key = f"_{key_prefix}_cash_reconciliation_warning"
    if toast_key in st.session_state:
        st.toast(st.session_state.pop(toast_key), icon="✅")
    if warning_key in st.session_state:
        st.warning(st.session_state.pop(warning_key))
    if heading:
        st.subheader("💵 브로커 잔고 확인 (필요할 때만)")
        st.caption(
            "매일·매주 입력하는 절차가 아닙니다. 브로커의 USD·KRW·결제 가능액을 필요할 때 한 묶음으로 확인합니다. "
            "USD 차이는 거래원장에 잔고대사 조정으로 자동 기록되며 선택한 분류에 "
            "따라 성과형 조정 또는 외부 입출금으로 처리됩니다. 같은 차이를 현금 입출금에 다시 기록하지 마세요."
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
    blocking_statuses = {
        "MISSING", "INVALID", "BAD_DATE", "FUTURE_DATE",
        "CASH_EVENT_AFTER_RECONCILIATION", "LEDGER_MISMATCH",
    }
    expanded = False if force_collapsed else view["status"].get("status") in blocking_statuses
    with st.expander("브로커 잔고 맞추기 · 원장 자동 조정", expanded=expanded):
        st.caption(
            "평소에는 접어 두세요. 금액이 변하지 않았다면 다시 저장할 필요가 없습니다. "
            "USD 차이는 한 번에 원장에 반영되고 포트폴리오 비중도 즉시 다시 계산됩니다. "
            "입출금 사건은 거래·현금 기록에 한 번만 입력하고, 미기록 차이 발견 또는 실제 주문 전 결제가능액 확인 때만 사용합니다."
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
            adjustment_label = st.selectbox(
                "원장 차이 분류",
                [
                    "이자·수수료·소액 오차 (성과 반영)",
                    "외부 입출금·신규 자금 (성과 제외)",
                ],
                key=f"{key_prefix}_cash_adjustment_type",
                help=(
                    "브로커 잔고와 원장에 차이가 있을 때만 사용됩니다. "
                    "새 투자금이나 인출이면 외부 입출금을 선택하세요."
                ),
            )
            submitted = st.form_submit_button("💾 브로커 잔고 확인 저장")
            if submitted:
                try:
                    adjustment_type = (
                        "RECONCILIATION_EXTERNAL"
                        if adjustment_label.startswith("외부") else "RECONCILIATION"
                    )
                    save_result = save_strategy_cash_reconciliation(
                        as_of.isoformat(), cash_usd=cash_usd, cash_krw=cash_krw,
                        settled_cash_available_usd=settled, memo=memo,
                        adjustment_type=adjustment_type,
                        confirmation_source="USER_CONFIRMED",
                    )
                except Exception as exc:
                    st.error(f"현금 대사 저장 실패 — 기존 묶음은 보존됩니다: {exc}")
                else:
                    sync = synchronize_portfolio_dependents(
                        as_of.isoformat(),
                        portfolio_already_current=bool(
                            save_result.get("portfolio_reweighted")),
                        portfolio_source=str(
                            save_result.get("portfolio_refresh_reason")
                            or "cash_reconciliation"),
                    )
                    st.cache_data.clear()
                    delta = float(save_result.get("ledger_adjustment_usd") or 0.0)
                    if abs(delta) >= float(CASH_RECONCILIATION_POLICY["ledger_adjustment_epsilon_usd"]):
                        message = f"브로커 잔고 저장 및 CASH 원장 {delta:+,.2f} USD 자동 조정 완료"
                    else:
                        message = "브로커 잔고 저장 완료 · CASH 원장은 이미 일치합니다."
                    if sync.get("status") != "complete":
                        message += " · 파생 화면 반영 대기"
                        st.session_state[warning_key] = (
                            "브로커 잔고와 CASH 원장은 저장됐지만 포트폴리오·"
                            "전환안 즉시 반영은 완료되지 않았습니다. "
                            f"사유: {sync.get('reason') or 'UNKNOWN'} · "
                            "시스템 상태·복구에서 확인하거나 다음 정기 수집으로 복구하세요."
                        )
                    else:
                        message += " · 포트폴리오·전환안 즉시 반영"
                    st.session_state[toast_key] = message
                    st.rerun()
    return view

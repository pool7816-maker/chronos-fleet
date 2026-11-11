"""거래·입력 페이지가 공유하는 CASH 원장 단일 권위 UI."""

from __future__ import annotations

import streamlit as st

from analyzers.cash_accounting import build_live_cash_accounting_view
from analyzers.mutation_sync import save_available_cash_balance_and_sync
from config import CASH_RECONCILIATION_POLICY
from database import kst_today


def load_cash_reconciliation_view() -> dict:
    """CASH 원장, 과거 참조, 권위 포트폴리오를 같은 읽기 모델로 합친다."""
    return build_live_cash_accounting_view()


def render_cash_balance_summary(view: dict | None = None) -> dict:
    from ui.broker_current_portfolio_panel import load_current_view, render_current_cash

    render_current_cash(st, load_current_view())
    return view if view is not None else load_cash_reconciliation_view()


def render_cash_reconciliation_panel(
    *,
    key_prefix: str,
    heading: bool = True,
    show_summary: bool = True,
    force_collapsed: bool = False,
) -> dict:
    """실제 사용 가능 USD 한 값을 CASH 원장과 포트폴리오에 함께 저장한다."""
    toast_key = f"_{key_prefix}_cash_reconciliation_toast"
    warning_key = f"_{key_prefix}_cash_reconciliation_warning"
    if toast_key in st.session_state:
        st.toast(st.session_state.pop(toast_key), icon="✅")
    if warning_key in st.session_state:
        st.warning(st.session_state.pop(warning_key))
    if heading:
        st.subheader("💵 계좌 현금과 원장")
        st.caption(
            "최신 계좌 자료는 증권사별로 확인합니다. 아래 확정·수정은 CASH 원장에 기록할 금액에 적용됩니다."
        )
    view = load_cash_reconciliation_view()
    if show_summary:
        render_cash_balance_summary(view)

    from ui.recording_routes import legacy_writes_allowed
    if not legacy_writes_allowed():
        from ui.streamlit_recording_panel import render_api_available_cash_panel
        with st.expander("CASH 원장 확인·수정", expanded=False):
            render_api_available_cash_panel(st, key_prefix)
        return view

    evidence = view["evidence"]
    ledger = float(evidence.get("ledger_cash_usd") or 0.0)
    expanded = not force_collapsed
    with st.expander("현재 사용 가능 USD 확인·수정", expanded=expanded):
        st.caption(
            "입력한 USD가 곧 사용 가능 현금이며 포트폴리오 현금입니다. 원장과 다르면 "
            "차이만 감사 행으로 남기고 모든 하류 화면을 같은 값으로 맞춥니다."
        )
        st.caption(f"확인일 {kst_today().isoformat()} (한국시간 오늘로 자동 기록)")
        available_cash = st.number_input(
            "실제 사용 가능 USD", min_value=0.0,
            value=round(ledger, 2), step=1.0, format="%.2f",
            key=f"{key_prefix}_available_cash_usd",
        )
        delta = round(float(available_cash) - ledger, 8)
        adjustment_type = "RECONCILIATION"
        if abs(delta) >= float(CASH_RECONCILIATION_POLICY["ledger_adjustment_epsilon_usd"]):
            adjustment_label = st.selectbox(
                "차이가 생긴 이유",
                [
                    "계좌 안 변동·수수료·소액 오차",
                    "새 입금·계좌 밖 출금",
                ],
                key=f"{key_prefix}_cash_adjustment_type",
                help=(
                    "새 투자금이나 계좌 밖 인출이면 두 번째 항목을 선택합니다."
                ),
            )
            adjustment_type = (
                "RECONCILIATION_EXTERNAL"
                if adjustment_label.startswith("새 입금") else "RECONCILIATION"
            )
        if abs(delta) >= float(CASH_RECONCILIATION_POLICY["material_adjustment_usd"]):
            st.warning(f"현재 원장과 {delta:+,.2f} USD 차이입니다. 누락 사건이 없는지 확인하세요.")
        submitted = st.button(
            "💾 사용 가능 현금 확정", key=f"{key_prefix}_save_available_cash")
        if submitted:
            try:
                mutation = save_available_cash_balance_and_sync(
                    available_cash_usd=available_cash,
                    adjustment_type=adjustment_type,
                )
            except Exception as exc:
                st.error(f"사용 가능 현금 저장 실패 — 기존 원장은 보존됩니다: {exc}")
            else:
                save_result = mutation["save_result"]
                sync = mutation["sync_result"]
                st.cache_data.clear()
                saved_delta = float(save_result.get("ledger_adjustment_usd") or 0.0)
                if abs(saved_delta) >= float(
                    CASH_RECONCILIATION_POLICY["ledger_adjustment_epsilon_usd"]
                ):
                    message = (
                        f"사용 가능 현금 확정 · CASH 원장 {saved_delta:+,.2f} USD 조정 완료"
                    )
                else:
                    message = "사용 가능 현금 확정 · 포트폴리오 현금과 이미 일치합니다."
                if sync.get("status") != "complete":
                    message += " · 파생 화면 반영 대기"
                    st.session_state[warning_key] = (
                        "사용 가능 현금과 CASH 원장은 저장됐지만 포트폴리오·"
                        "전환안 즉시 반영은 완료되지 않았습니다. "
                        f"사유: {sync.get('reason') or 'UNKNOWN'} · "
                        "시스템 상태·복구에서 확인하거나 다음 정기 수집으로 복구하세요."
                    )
                else:
                    message += " · 포트폴리오·전환안 즉시 반영"
                st.session_state[toast_key] = message
                st.rerun()
    return view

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


def _status_message(status: dict) -> None:
    message = f"{status.get('label', '현금 상태')} — {status.get('reason', '')}"
    code = status.get("status")
    if code == "LEDGER_AUTHORITY":
        st.success(message)
    else:
        st.error(message)


def render_cash_balance_summary(view: dict | None = None) -> dict:
    """단일 CASH 원장 권위와 CASH_EQUIV를 한눈에 표시한다."""
    view = view or load_cash_reconciliation_view()
    recon = view["reconciliation"]
    evidence = view["evidence"]
    status = view["status"]
    cash_equiv = view.get("cash_equiv") or {}
    cols = st.columns(3)
    ledger = evidence.get("ledger_cash_usd")
    cols[0].metric(
        "사용 가능·포트폴리오 USD",
        f"${float(ledger):,.2f}" if ledger is not None else "—",
    )
    cols[1].metric(
        "CASH_EQUIV 총액",
        f"${float(cash_equiv.get('cash_equiv_value_usd')):,.2f}"
        if cash_equiv.get("cash_equiv_value_usd") is not None else "—",
    )
    cols[2].metric(
        "SGOV",
        f"${float(cash_equiv.get('sgov_value_usd') or 0):,.2f}",
    )
    _status_message(status)
    reference_status = str(status.get("reference_status") or "")
    if reference_status and reference_status != "REFERENCE_MATCHED":
        reference_value = recon.get("cash_usd")
        reference_text = (
            f"과거 현금 참조 {recon.get('date') or '—'}"
            + (
                f" · ${float(reference_value):,.2f}"
                if reference_value is not None else ""
            )
        )
        st.caption(
            reference_text
            + "은 현재 현금 권위에 사용하지 않습니다. "
            + str(status.get("reference_reason") or "")
        )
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
        f"포트폴리오 {view['portfolio'].get('date') or '없음'} · "
        f"최근 CASH 사건 {(evidence.get('latest_cash_event') or {}).get('date') or '없음'} · "
        "거래·배당·입출금이 CASH 원장을 바꾸면 사용 가능 현금과 포트폴리오 현금이 함께 바뀝니다."
    )
    return view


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
        st.subheader("💵 현재 사용 가능 현금")
        st.caption(
            "실제 사용할 수 있는 USD 한 값이 CASH 거래원장과 포트폴리오 현금의 공통 권위입니다. "
            "잔액이 맞으면 다시 입력할 필요가 없습니다."
        )
    view = load_cash_reconciliation_view()
    if show_summary:
        render_cash_balance_summary(view)

    from ui.recording_routes import legacy_writes_allowed
    if not legacy_writes_allowed():
        from ui.streamlit_recording_panel import render_api_available_cash_panel
        with st.expander("현재 사용 가능 USD 확인·수정", expanded=not force_collapsed):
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

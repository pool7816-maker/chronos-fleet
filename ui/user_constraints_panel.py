"""사용자 주문 비용·위험헌법의 명시적 저장 UI."""

from __future__ import annotations

from datetime import date

import streamlit as st

from analyzers.user_constraints import (
    RISK_FIELDS,
    RISK_MODE_OPTIONS,
    constraint_readiness,
    load_effective_user_constraints,
)
from analyzers.mutation_sync import synchronize_policy_dependents
from database import save_user_investment_constraints


_RISK_LABELS = {
    "max_equity_beta": "최대 주식 베타",
    "max_gross_exposure": "최대 총노출 (배)",
    "max_portfolio_mdd_pct": "허용 최대 낙폭 (%)",
    "max_nasdaq_equivalent_pct": "최대 나스닥 환산노출 (%)",
    "min_krw_emergency_months": "원화 비상자금 최소 개월",
    "annual_net_contribution_krw": "연간 신규 적립 예정액 (원)",
    "annual_withdrawal_krw": "연간 인출 예정액 (원)",
}

_MODE_LABELS = {
    "UNSET": "미정",
    "FIXED_LIMIT": "고정 한도",
    "OBSERVATION_ONLY": "관찰 전용",
    "TACTICAL_LADDER": "MDD 전술 사다리 우선",
    "INTERNAL_ACCOUNT": "계좌 안에 확보",
    "EXTERNAL_RESERVE": "계좌 밖에 별도 확보",
    "FIXED_PLAN": "고정 계획",
    "FLEXIBLE": "유동적",
    "NONE_PLANNED": "없음",
}

_MODE_ORDER = (
    "UNSET", "FIXED_LIMIT", "OBSERVATION_ONLY", "TACTICAL_LADDER",
    "INTERNAL_ACCOUNT", "EXTERNAL_RESERVE", "FIXED_PLAN", "FLEXIBLE", "NONE_PLANNED",
)

_NUMERIC_MODES = {"FIXED_LIMIT", "INTERNAL_ACCOUNT", "FIXED_PLAN"}


def _display(value: object, *, mdd: bool = False) -> str:
    if value is None:
        return ""
    number = float(value)
    if mdd:
        number = abs(number)
    return f"{number:g}"


def _optional_number(raw: str, label: str, *, mdd: bool = False) -> float | None:
    text = str(raw or "").strip().replace(",", "")
    if not text:
        return None
    try:
        value = float(text)
    except ValueError as exc:
        raise ValueError(f"{label}: 숫자만 입력하세요") from exc
    return -abs(value) if mdd else value


def render_user_constraints_panel(*, key_prefix: str = "constraints") -> None:
    """저장은 버튼을 눌렀을 때만 발생하며 주문·단계 승격은 절대 수행하지 않는다."""
    bundle = load_effective_user_constraints()
    costs = bundle["execution_costs"]
    risk = bundle["risk_policy"]
    risk_modes = bundle["risk_modes"]
    readiness = constraint_readiness(bundle)

    with st.expander("🧭 주문 비용·위험헌법 (M1 검토 입력)", expanded=False):
        if bundle.get("found"):
            st.caption(
                f"최근 저장 {bundle.get('as_of_date')} · "
                f"비용 {'확정' if readiness['costs_configured'] else '미확정'} · "
                f"위험헌법 {'완료' if readiness['risk_policy_defined'] else '미완료'}"
            )
        else:
            st.info("저장된 사용자 입력이 없습니다. 실제 증권사 조건과 본인 한도만 입력하세요.")
        st.caption(
            "이 값은 ASK 주문 계산·위험예산·M1 전환 검토에 공통 적용됩니다. "
            "저장해도 주문이나 전략 단계가 자동 승인되지 않습니다."
        )

        with st.form(f"{key_prefix}_user_constraints_form"):
            as_of = st.date_input(
                "기준일", value=date.fromisoformat(bundle["as_of_date"])
                if bundle.get("as_of_date") else date.today(),
                max_value=date.today(), key=f"{key_prefix}_constraints_asof",
            )
            configured = st.checkbox(
                "증권사 비용 조건을 확인했습니다",
                value=bool(costs.get("costs_configured")),
                key=f"{key_prefix}_costs_configured",
            )
            c1, c2, c3 = st.columns(3)
            commission = c1.number_input(
                "매매 수수료 (bp)", 0.0, 500.0,
                value=float(costs.get("commission_bps") or 0.0), step=0.1,
                key=f"{key_prefix}_commission_bps",
            )
            minimum = c2.number_input(
                "최소 수수료 (USD)", 0.0, 100.0,
                value=float(costs.get("minimum_commission_usd") or 0.0), step=0.01,
                key=f"{key_prefix}_minimum_commission_usd",
            )
            fx_spread = c3.number_input(
                "환전 스프레드 (bp)", 0.0, 1000.0,
                value=float(costs.get("fx_spread_bps") or 0.0), step=0.1,
                key=f"{key_prefix}_fx_spread_bps",
            )

            st.markdown("**개인 위험·자금 한도**")
            st.caption(
                "숫자 한도뿐 아니라 관찰 전용·유동적·해당 없음·MDD 전술 우선을 "
                "명시할 수 있습니다. 미정만 검토 입력 누락으로 남습니다.")
            r1, r2 = st.columns(2)
            raw = {}
            raw_modes = {}
            fields = list(RISK_FIELDS)
            for index, field in enumerate(fields):
                column = r1 if index % 2 == 0 else r2
                options = [mode for mode in _MODE_ORDER if mode in RISK_MODE_OPTIONS[field]]
                current_mode = risk_modes.get(field, "UNSET")
                raw_modes[field] = column.selectbox(
                    f"{_RISK_LABELS[field]} · 방식",
                    options=options,
                    index=options.index(current_mode) if current_mode in options else 0,
                    format_func=lambda value: _MODE_LABELS[value],
                    key=f"{key_prefix}_{field}_mode",
                )
                # input-governance: allow-free-text — 숫자 한도와 사용자 정성 원칙을 함께 보존한다.
                raw[field] = column.text_input(
                    f"{_RISK_LABELS[field]} · 값",
                    value=_display(risk.get(field), mdd=field == "max_portfolio_mdd_pct"),
                    key=f"{key_prefix}_{field}",
                    disabled=raw_modes[field] not in _NUMERIC_MODES,
                    help=("예: 30 입력 시 내부에는 -30% 한도로 저장"
                          if field == "max_portfolio_mdd_pct" else None),
                )
            memo = st.text_input(
                "근거·메모 (선택)", value=str(bundle.get("memo") or ""),
                key=f"{key_prefix}_constraints_memo",
            )
            submitted = st.form_submit_button("비용·위험헌법 저장", type="primary")

        if submitted:
            try:
                risk_policy = {}
                for field in RISK_FIELDS:
                    mode = raw_modes[field]
                    if mode in _NUMERIC_MODES:
                        risk_policy[field] = _optional_number(
                            raw[field], _RISK_LABELS[field],
                            mdd=field == "max_portfolio_mdd_pct",
                        )
                    elif mode in {"EXTERNAL_RESERVE", "NONE_PLANNED"}:
                        risk_policy[field] = 0.0
                    else:
                        risk_policy[field] = None
                save_user_investment_constraints(
                    as_of.isoformat(),
                    execution_costs={
                        "costs_configured": configured,
                        "commission_bps": commission,
                        "minimum_commission_usd": minimum,
                        "fx_spread_bps": fx_spread,
                    },
                    risk_policy=risk_policy,
                    risk_modes=raw_modes,
                    memo=memo,
                )
            except Exception as exc:
                st.error(f"저장 실패 — 기존 입력은 보존됩니다: {exc}")
            else:
                st.cache_data.clear()
                sync = synchronize_policy_dependents()
                if sync["status"] == "complete":
                    st.success(
                        "비용·위험헌법과 M1 검토안을 함께 갱신했습니다.")
                else:
                    st.warning(
                        "비용·위험헌법은 저장됐지만 M1 검토안 즉시 갱신은 "
                        f"완료되지 않았습니다: {sync['reason']}"
                    )
                st.rerun()

        missing = [_RISK_LABELS[key] for key in readiness["missing_risk_fields"]]
        if missing:
            st.warning("아직 정하지 않은 위험헌법: " + ", ".join(missing))
        elif readiness["costs_configured"]:
            st.success("M1 사령관 검토용 사용자 입력이 모두 갖춰졌습니다.")

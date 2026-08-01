"""Phase 41 상태별 전략·중첩 전술 화면."""

from __future__ import annotations

import streamlit as st

from analyzers.operations_console import build_operations_snapshot
from config import ADAPTIVE_GROWTH_POLICY
from ui.console_components import (
    STATE_COLORS,
    inject_console_css,
    render_asof,
    render_authority_strip,
    render_band_rail,
    render_health_banner,
)


@st.cache_data(ttl=60, show_spinner=False)
def _load_console() -> dict:
    return build_operations_snapshot()


def _scenario_rows(state: str, console: dict) -> list[dict]:
    policy = ADAPTIVE_GROWTH_POLICY["growth_by_state"][state]
    weights = (console["portfolio"]["accounting"] or {}).get("weights_pct") or {}
    cash_current = (
        (console["policy_snapshot"].get("structure_readiness") or {})
        .get("cash_equiv_weight_pct")
    )
    rows = []
    for ticker in ("QLD", "QQQM", "CASH_EQUIV"):
        band = policy[ticker]
        rows.append({
            "자산": ticker,
            "현재": cash_current if ticker == "CASH_EQUIV" else weights.get(ticker),
            "목표": band.get("target", 0) * 100,
            "Soft Min": band.get("soft_min", 0) * 100 if "soft_min" in band else None,
            "Soft Max": band.get("soft_max", 0) * 100 if "soft_max" in band else None,
            "Hard Floor": band.get("hard_floor", 0) * 100 if "hard_floor" in band else None,
            "Hard Cap": band.get("hard_cap", 0) * 100 if "hard_cap" in band else None,
        })
    return rows


OVERLAY_LABELS = {
    "deep_buy": "🎯 딥바이",
    "counterattack": "🔵 반격",
    "cutloss": "✂️ 컷로스",
    "bubble": "🫧 거품 제한",
    "hourglass": "⏳ 모래시계",
    "vix_move": "🌪️ VIX+MOVE 복합",
    "inflation": "🔥 인플레이션 특수",
    "crisis_alpha": "🛡️ 위기 알파",
    "tax": "💰 세금 전술",
}


inject_console_css()
st.title("🧭 전략·전술")
st.caption("현재 상태에 적용되는 대전략·자산 밴드·중첩 전술을 분리해 보여줍니다.")

try:
    console = _load_console()
except Exception as exc:
    st.error(f"전략·전술 스냅샷을 만들 수 없습니다: {exc}")
    st.stop()

render_authority_strip(console)
render_asof(console)
render_health_banner(console["health"], compact=True)

ctx = console["market_context"]
current_state = ctx["market_state"]
execution = console["execution"]
if execution["state"] != "READY":
    st.warning(
        f"현재 실행 상태: {execution['state']} — "
        + " / ".join(execution.get("reasons") or ["상세 이유 없음"])
    )

st.subheader("대전략")
core, variable, satellite = st.columns(3)
core.metric("영구 코어", "60%", "상태와 무관")
variable.metric("상태 가변부", "35%", current_state)
satellite.metric("위성", "0~5%", "종목당 기본 상한 2%")

st.subheader("현재 적용 밴드")
for row in console["portfolio"]["asset_bands"]:
    render_band_rail(row)

st.divider()
st.subheader("시장 상태별 운용도")
st.caption("현재 상태는 자동으로 열립니다. 다른 상태는 가상 미리보기이며 실제 지시가 아닙니다.")
for state in ("Green", "Amber", "Orange", "Red"):
    active = state == current_state
    icon = "●" if active else "○"
    label = f"{icon} {state} — {'현재 적용' if active else '가상 미리보기'}"
    with st.expander(label, expanded=active):
        if not active:
            st.info("가상 상황 · 실제 지시 아님")
        st.dataframe(_scenario_rows(state, console), width="stretch", hide_index=True)
        accumulation = ADAPTIVE_GROWTH_POLICY["accumulation"][state]
        if state in {"Green", "Amber"}:
            st.markdown(
                f"신규 적립: 복원 {accumulation['restore']*100:.0f}% · "
                f"모멘텀 {accumulation['momentum']*100:.0f}% · "
                f"현금성 {accumulation['cash_equiv']*100:.0f}%"
            )
        elif state == "Orange":
            st.markdown(
                f"신규 적립: Hard Floor 복원 최대 {accumulation['hard_floor_restore_max']*100:.0f}% · "
                f"모멘텀 0% · 현금성 최소 {accumulation['cash_equiv_min']*100:.0f}%"
            )
        else:
            st.markdown("신규 적립: 현금성 100% · 위험자산 신규 적립 0%")

active_overlays = ctx.get("active_overlays") or []
st.subheader("겹쳐 있는 전술")
if not active_overlays:
    st.success("현재 추가로 발동한 중첩 전술이 없습니다.")
else:
    regime = console["regime"]
    for overlay in active_overlays:
        with st.expander(OVERLAY_LABELS.get(overlay, overlay), expanded=True):
            source_map = {
                "deep_buy": {"gear_state": regime.get("gear_state"), "qqq_mdd": regime.get("qqq_mdd")},
                "counterattack": {"vix_weather": regime.get("vix_weather")},
                "cutloss": regime.get("cutloss") or {},
                "bubble": regime.get("bubble_layer1") or {},
                "hourglass": regime.get("hourglass") or {},
                "vix_move": regime.get("vix_move_joint") or {},
                "inflation": regime.get("inflation_special") or {},
                "crisis_alpha": regime.get("crisis_alpha") or {},
                "tax": {"tlh": regime.get("tlh"), "year_end": regime.get("year_end_tlh")},
            }
            st.json(source_map.get(overlay, {}), expanded=False)
            st.caption("이 전술의 제한은 기본 상태 밴드 위에 겹쳐 적용되며 더 보수적인 제한이 우선합니다.")

transition = console["portfolio"]["transition"] or {}
if transition:
    funding = transition.get("funding") or {}
    with st.expander(
        f"🚧 새 시스템 전환 · {transition.get('state', '—')} · {funding.get('state', '—')}",
        expanded="transition:adaptive" in console["ui"]["default_open_panels"],
    ):
        st.warning("검토용 전환안이며 주문이 아닙니다.")
        tc = st.columns(4)
        tc[0].metric("검토 매수", f"${float(funding.get('gross_buy_required_usd') or 0):,.2f}")
        tc[1].metric("검토 매도대금", f"${float(funding.get('review_sell_proceeds_usd') or 0):,.2f}")
        tc[2].metric("결제 가능 현금", f"${float(funding.get('settled_cash_available_usd') or 0):,.2f}")
        tc[3].metric("부족액", f"${float(funding.get('cash_shortfall_pre_cost_usd') or 0):,.2f}")
        actions = transition.get("actions") or []
        if actions:
            st.dataframe(actions, width="stretch", hide_index=True)
        st.caption(transition.get("next_step") or "사령관 승인 전 실행하지 않습니다.")

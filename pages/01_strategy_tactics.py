"""실제 운용과 새 전략 목적지를 분리한 전략·전술 화면."""

from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from analyzers.operations_console import build_operations_snapshot
from config import ADAPTIVE_GROWTH_POLICY
from ui.console_components import (
    STATE_COLORS,
    format_percent_label,
    inject_console_css,
    render_asof,
    render_authority_strip,
    render_band_rail,
    render_health_banner,
    render_structure_bar,
)


@st.cache_data(ttl=60, show_spinner=False)
def _load_console() -> dict:
    return build_operations_snapshot()


def _variable_figure(console: dict) -> go.Figure:
    weights = (console["portfolio"]["accounting"] or {}).get("weights_pct") or {}
    readiness = console["policy_snapshot"].get("structure_readiness") or {}
    cash = readiness.get("cash_equiv_weight_pct") or 0
    growth_bucket = readiness.get("growth_bucket_weight_pct")
    if growth_bucket is None:
        growth_bucket = float(weights.get("QQQM") or 0)
    states = ["현재 실제", "Green", "Amber", "Orange", "Red"]
    values = {
        "QLD": [float(weights.get("QLD") or 0)],
        "QQQM+위성": [float(growth_bucket)],
        "CASH_EQUIV": [float(cash)],
    }
    for state in states[1:]:
        policy = ADAPTIVE_GROWTH_POLICY["growth_by_state"][state]
        values["QLD"].append(float(policy["QLD"].get("target") or 0) * 100)
        values["QQQM+위성"].append(float(policy["QQQM"].get("target") or 0) * 100)
        values["CASH_EQUIV"].append(float(policy["CASH_EQUIV"].get("target") or 0) * 100)
    fig = go.Figure()
    colors = {"QLD": "#315b8a", "QQQM+위성": "#8a61a8", "CASH_EQUIV": "#9ca8b8"}
    for ticker, vals in values.items():
        fig.add_bar(
            y=states, x=vals, name=ticker, orientation="h", marker_color=colors[ticker],
            text=[f"{ticker} {value:g}%" if value >= 3 else "" for value in vals],
            textposition="inside", hovertemplate=f"{ticker} %{{x:.2f}}%<extra></extra>",
        )
    fig.update_layout(
        barmode="stack", height=320, margin={"l": 15, "r": 15, "t": 20, "b": 20},
        xaxis={"title": "가변 성장+현금 비중(%)", "range": [0, 55]},
        yaxis={"autorange": "reversed"}, legend={"orientation": "h", "y": 1.12},
        hovermode="y unified",
    )
    return fig


def _permanent_figure(rows: list[dict]) -> go.Figure:
    tickers = [row["ticker"] for row in rows]
    current = [row.get("current_pct") for row in rows]
    target = [row.get("target_pct") for row in rows]
    fig = go.Figure()
    fig.add_bar(
        y=tickers, x=current, name="현재", orientation="h", marker_color="#315b8a",
        text=[format_percent_label(value) for value in current], textposition="outside",
    )
    fig.add_scatter(
        y=tickers, x=target, name="새 전략 목표", mode="markers",
        marker={"symbol": "diamond", "size": 12, "color": "#e46f2e"},
        hovertemplate="목표 %{x:.2f}%<extra></extra>",
    )
    finite_current = [float(value) for value in current if value is not None]
    fig.update_layout(
        height=330, margin={"l": 15, "r": 45, "t": 20, "b": 20},
        xaxis={"title": "포트폴리오 비중(%)", "range": [0, max(22, max(finite_current or [0]) + 3)]},
        yaxis={"autorange": "reversed"}, legend={"orientation": "h", "y": 1.12},
    )
    return fig


def _evidence_text(evidence: dict) -> str:
    for key in ("label", "reason", "status", "stage", "tier"):
        value = evidence.get(key)
        if value not in (None, "", {}, []):
            return str(value)
    meaningful = [(key, value) for key, value in evidence.items() if value not in (None, "", {}, [], False)]
    return " · ".join(f"{key}={value}" for key, value in meaningful[:4]) or "현재 격발 근거 없음"


inject_console_css()
st.title("🧭 전략·전술")
st.caption("오늘 실제로 따르는 판단과 장기적으로 전환할 새 전략을 한 화면에서 구분합니다.")

try:
    console = _load_console()
except Exception as exc:
    st.error(f"전략·전술 스냅샷을 만들 수 없습니다: {exc}")
    st.stop()

render_authority_strip(console)
render_asof(console)
render_health_banner(console["health"], compact=True)

horizons = console["strategy_horizons"]
actual = horizons["actual"]
destination = horizons["destination"]
execution = console["execution"]

st.subheader(f"오늘의 실제 운용 — {actual['policy_version']}")
if execution["state"] == "READY":
    st.success("데이터·보유 게이트 통과. 아래 지시는 현행 생산 정책의 판단입니다.")
else:
    st.warning(f"실행 상태 {execution['state']} — " + " / ".join(execution.get("reasons") or []))

actions = actual.get("actions") or []
if not actions:
    st.info("현재 현행 정책의 매수·매도 지시가 없습니다.")
else:
    for item in actions:
        alignment = item["transition_alignment"]
        icon = {"ALIGNED": "🟢", "NEUTRAL": "⚪", "DIVERGENT": "🟠"}[alignment["code"]]
        with st.container(border=True):
            top = st.columns([1, 1, 1, 2])
            top[0].metric("행동", f"{item['action']} {item['ticker']}")
            top[1].metric("현행 목표", format_percent_label(item.get("target_pct")))
            top[2].metric("집행 게이트", item["execution_state"])
            top[3].metric("새 전략 정렬", f"{icon} {alignment['label']}")
            st.write(item["reason"])
            if item.get("required_usd") is not None:
                st.caption(
                    f"필요 ${item['required_usd']:,.2f} · 현금 ${float(item.get('cash_available_usd') or 0):,.2f} · "
                    f"부족 ${float(item.get('cash_shortfall_usd') or 0):,.2f} · "
                    f"선택지 {', '.join(item.get('funding_options') or ['없음'])}"
                )
            if alignment["code"] == "DIVERGENT":
                st.warning(alignment["reason"] + " 후보 정책을 현행 지시로 바꾸지는 않습니다.")

st.divider()
st.subheader(f"새 전략 전환 나침반 — {destination['policy_version']}")
if destination["authority"] == "PRODUCTION":
    st.success("새 전략이 생산 권위로 승격되어 이 밴드가 실제 운용 기준입니다.")
else:
    st.info(
        "장기 목적지는 영구 코어 50% + 가변 성장·현금 50%입니다. "
        "Green은 QLD 29% + QQQM·위성 통합 11% + 현금 10%이며, 위성은 별도 덧셈이 아닙니다. "
        "현재는 검토 전용이며 승인 관문을 모두 통과하면 자동으로 실제 기준 표시가 전환됩니다."
    )
blocks = console["portfolio"]["structure_blocks"]
render_structure_bar(blocks)

core_rows = [row for row in destination["bands"] if row["block"] == "영구 코어"]
variable_rows = [row for row in destination["bands"] if row["block"] in {"가변 성장", "현금·탄약"}]
left, right = st.columns(2)
with left:
    st.markdown("#### 영구 코어 50%")
    st.caption("시장 상태와 무관한 장기 뼈대 · 막대는 현재, ◆는 새 전략 목표")
    st.plotly_chart(_permanent_figure(core_rows), width="stretch")
with right:
    st.markdown("#### 가변 성장·현금 50%")
    st.caption(f"현재 판정 {console['market_context']['market_state']} · QQQM과 위성은 하나의 성장 버킷")
    st.plotly_chart(_variable_figure(console), width="stretch")

departures = [row for row in destination["bands"] if (row.get("status") or {}).get("code") not in {"IN_BAND", "TARGET_ONLY"}]
with st.expander(f"자산별 후보 밴드 상세 · 이탈 {len(departures)}개", expanded=bool(departures)):
    st.caption("아래는 새 전략 전환 기준이며, 승격 전에는 현재 주문 지시가 아닙니다.")
    for row in destination["bands"]:
        render_band_rail(row)

st.divider()
st.subheader("시장 상태 판정과 상태별 운용")
st.caption("Layer 0 조기경보 → Layer 1 확정 신호 → Layer 2 가격 훼손 순으로 보수성이 높아집니다.")
current_state = console["market_context"]["market_state"]
regime = console["regime"]
criteria = {
    "Green": "Layer 1 점수 0이며 Layer 0 비활성 — 평시",
    "Amber": "Layer 0 활성 + Layer 1 점수 0 — 조기경보",
    "Orange": "Layer 0 활성 + Layer 1 점수 1 — 경계",
    "Red": "Layer 1 점수 2 이상 또는 Layer 2 가격 훼손 — 전시",
}
for state in ("Green", "Amber", "Orange", "Red"):
    active = state == current_state
    with st.expander(f"{'●' if active else '○'} {state} · {criteria[state]}", expanded=active):
        if active:
            l0, l1 = regime.get("layer0") or {}, regime.get("layer1") or {}
            st.markdown(
                f"**현재 근거:** Layer 0 {l0.get('score', 0)}/4 · "
                f"Layer 1 {l1.get('score', 0)}/4 · 상태 {current_state}"
            )
        policy = ADAPTIVE_GROWTH_POLICY["growth_by_state"][state]
        st.dataframe([
            {"자산": ticker, "목표": format_percent_label(float(band.get("target") or 0) * 100),
             "Soft": (f"{format_percent_label(float(band['soft_min'])*100)}~{format_percent_label(float(band['soft_max'])*100)}"
                      if "soft_min" in band else "상태 목표"),
             "Hard": (f"{format_percent_label(float(band['hard_floor'])*100)}~{format_percent_label(float(band['hard_cap'])*100)}"
                      if "hard_floor" in band else "—")}
            for ticker, band in policy.items()
        ], width="stretch", hide_index=True)
        if not active:
            st.caption("가상 미리보기 · 현재 지시 아님")

st.divider()
active_tactics = [item for item in console["tactics"] if item["active"]]
inactive_tactics = [item for item in console["tactics"] if not item["active"]]
st.subheader(f"겹쳐 있는 전술 · 활성 {len(active_tactics)}개")
if not active_tactics:
    st.success("현재 기본 상태 밴드 위에 추가로 겹친 전술이 없습니다.")
for item in active_tactics:
    with st.expander(f"● {item['label']} · {item['category']}", expanded=True):
        st.write(item["impact"])
        st.caption(f"현재 근거: {_evidence_text(item['evidence'])}")
        st.caption(f"발동: {item['trigger']} · 해제: {item['release']}")

with st.expander(f"사용 가능한 전술 도감 · 비활성 {len(inactive_tactics)}개", expanded=False):
    st.dataframe([
        {"전술": item["label"], "분류": item["category"], "발동": item["trigger"],
         "해제": item["release"], "영향": item["impact"]}
        for item in inactive_tactics
    ], width="stretch", hide_index=True)
st.caption("적용 순서: 기본 상태 밴드 → 활성 전술 제한 → 더 보수적인 실효 한도. 합산 가능한 효과가 아니므로 별도 누적 수익처럼 더하지 않습니다.")

transition = console["portfolio"]["transition"] or {}
funding = transition.get("funding") or {}
with st.expander(
    f"전환 관문 · {transition.get('state', 'REVIEW_ONLY')} · {funding.get('state', '—')}",
    expanded="transition:adaptive" in console["ui"]["default_open_panels"],
):
    st.warning("전환안은 검토용입니다. 승격·주문은 별도 승인 전 실행하지 않습니다.")
    checks = (console["policy_snapshot"].get("structure_readiness") or {}).get("failed_checks") or []
    if checks:
        st.write("남은 구조 확인: " + " · ".join(map(str, checks)))
    user_inputs = transition.get("user_inputs") or {}
    st.write(
        f"사용자 입력: {user_inputs.get('review_state') or '미확인'} · "
        f"비용 {'반영' if funding.get('costs_included') else '미입력'}"
    )
    if user_inputs.get("missing_risk_fields"):
        st.info("남은 위험헌법: " + " · ".join(user_inputs["missing_risk_fields"]))
    if transition.get("actions"):
        st.dataframe(transition["actions"], hide_index=True, width="stretch")
    if funding.get("costs_included"):
        st.write(
            f"비용 후 필요액 ${float(funding.get('buy_required_after_cost_usd') or 0):,.2f} · "
            f"비용 후 가용액 ${float(funding.get('available_after_sell_cost_usd') or 0):,.2f} · "
            f"부족액 ${float(funding.get('cash_shortfall_after_cost_usd') or 0):,.2f}"
        )
    else:
        st.write(
            f"비용 전 매수 필요액 ${float(funding.get('gross_buy_required_usd') or 0):,.2f} · "
            f"비용 입력 후 확정 검토"
        )
    st.caption(transition.get("next_step") or "관찰·구조 준비·승격 계약을 순서대로 완료합니다.")

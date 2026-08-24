"""실제 운용과 새 전략 목적지를 분리한 전략·전술 화면."""

from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from analyzers.operations_console import build_operations_snapshot
from config import ADAPTIVE_GROWTH_POLICY
from ui.console_components import (
    action_label,
    execution_label,
    format_percent_label,
    funding_option_label,
    inject_console_css,
    policy_label,
    render_asof,
    render_authority_strip,
    render_band_card,
    render_health_banner,
    render_structure_bar,
    structure_check_label,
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
    states = ["현재 실제", *ADAPTIVE_GROWTH_POLICY["growth_by_state"]]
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


def _render_transition_review(console: dict) -> None:
    """목적지 전략으로 가기 위한 현재 검토안과 사용자 결정을 먼저 보여준다."""
    transition = console["portfolio"].get("transition") or {}
    funding = transition.get("funding") or {}
    readiness = console["policy_snapshot"].get("structure_readiness") or {}
    authority = console.get("authority") or {}
    execution = console.get("execution") or {}

    st.subheader("새 전략 전환 구조 초안 · 검토 전용")
    if authority.get("adaptive_live") and authority.get("orders_enabled"):
        st.success("새 전략이 실제 운용 권위로 승격되었습니다. 아래 전환 상태가 현재 실행 기준입니다.")
    else:
        st.warning(
            "현재는 M0 그림자 검토 단계이며 후보 주문은 꺼져 있습니다. "
            "아래는 목표 비중 차이를 금액으로 바꾼 구조 갭 초안입니다. "
            "정수 수량·결제현금 사용 여부가 확정된 M1 주문 계산이나 주문 승인이 아닙니다."
        )
    if execution.get("state") != "READY":
        st.error(
            f"판단 데이터 상태가 {execution_label(execution.get('state'))}입니다. "
            "차단이 풀리기 전에는 수량·금액을 실행값으로 사용하지 않습니다."
        )

    actions = transition.get("actions") or []
    amount_key = (
        "buy_required_after_cost_usd"
        if funding.get("costs_included") else "gross_buy_required_usd"
    )
    shortfall_key = (
        "cash_shortfall_after_cost_usd"
        if funding.get("costs_included") else "cash_shortfall_pre_cost_usd"
    )
    available_key = (
        "available_after_sell_cost_usd"
        if funding.get("costs_included") else "available_pre_cost_usd"
    )
    summary = st.columns(5)
    summary[0].metric("전환 상태", execution_label(transition.get("state") or "REVIEW_ONLY"))
    summary[1].metric("검토 행동", f"{len(actions)}건")
    summary[2].metric(
        "구조 확보 필요액(비용 후)" if funding.get("costs_included") else "구조 확보 필요액",
        f"${float(funding.get(amount_key) or 0):,.2f}",
    )
    summary[3].metric(
        "초안 반영 매도재원",
        f"${float(funding.get(available_key) or 0):,.2f}",
    )
    summary[4].metric(
        "미충족 구조 갭",
        f"${float(funding.get(shortfall_key) or 0):,.2f}",
    )
    settled_reference = float(funding.get("settled_cash_reference_usd") or 0)
    if settled_reference > 0:
        st.caption(
            f"확인된 결제가능 현금 ${settled_reference:,.2f}은 아직 초안 재원에 넣지 않았습니다. "
            "M1 계산기에서 ‘기존 결제현금 사용’을 선택한 경우에만 반영됩니다."
        )

    checks = readiness.get("failed_checks") or []
    if checks:
        st.info("현재 구조 과제: " + " · ".join(structure_check_label(value) for value in checks))
    else:
        st.success("새 전략의 구조 관문이 충족되어 승격 심사를 진행할 수 있습니다.")

    if actions:
        action_labels = {
            "REVIEW_TRIM": "축소 검토",
            "REVIEW_RAISE": "확보 검토",
            "REVIEW_BUILD_CASH": "현금 확보",
            "REVIEW_RESTORE_FLOOR": "하한 복원 검토",
            "REVIEW_EXIT": "정리 검토",
            "REVIEW_TRIM_CAP": "상한 축소 검토",
        }
        st.dataframe([{
            "자산": row.get("ticker"),
            "검토 행동": action_labels.get(row.get("action"), row.get("action")),
            "현재 비중": format_percent_label(row.get("current_weight_pct")),
            "검토 후 비중": format_percent_label(row.get("review_target_weight_pct")),
            "변화": (
                f"{float(row.get('delta_weight_pct')):+.2f}%p"
                if row.get("delta_weight_pct") is not None else "—"
            ),
            "예상 금액": (
                f"${float(row.get('indicative_value_usd')):,.2f}"
                if row.get("indicative_value_usd") is not None else "—"
            ),
            "예상 수수료": (
                f"${float(row.get('estimated_commission_usd')):,.2f}"
                if row.get("estimated_commission_usd") is not None else "—"
            ),
            "이유": row.get("reason"),
        } for row in actions], hide_index=True, width="stretch")
    else:
        st.info("현재 계산된 전환 검토 행동이 없습니다.")

    qqqm_action = next((row for row in actions if row.get("ticker") == "QQQM"), None)
    if qqqm_action:
        satellite = float(readiness.get("satellite_weight_pct") or 0)
        qqqm_after = float(qqqm_action.get("review_target_weight_pct") or 0)
        st.caption(
            f"QQQM은 위성과 한 성장 버킷으로 판정합니다: 검토 후 QQQM {qqqm_after:.2f}% + "
            f"위성 {satellite:.2f}% = 통합 {qqqm_after + satellite:.2f}%."
        )

    options = [funding_option_label(value) for value in funding.get("options") or []]
    if options:
        st.markdown("**지금 사용자가 고를 수 있는 자금 경로:** " + " · ".join(options))
    st.caption(transition.get("next_step") or "승인 전에는 어떤 주문도 실행하지 않습니다.")


def _render_legacy_reference(actual: dict, execution: dict, conflict_count: int) -> None:
    """생산 권위의 추적 가능성은 보존하되 전환 화면의 기본 흐름에서는 접어 둔다."""
    actions = actual.get("actions") or []
    title = (
        f"기존 전략 v5 참고 지시 · {len(actions)}건"
        f" · 새 전략과 반대 방향 {conflict_count}건"
    )
    with st.expander(title, expanded=False):
        st.caption(
            "시스템의 실제 집행 권위는 아직 기존 전략 v5에 있지만, 전환 중 혼선을 막기 위해 상세 지시는 접어 둡니다. "
            "새 전략 승격 전까지의 감사·비교용 정보입니다."
        )
        if execution["state"] == "READY":
            st.success("데이터·보유 판단 가능 · 주문 승인과는 별개")
        else:
            st.warning(
                f"판단 상태: {execution_label(execution['state'])} — "
                + " / ".join(execution.get("reasons") or [])
            )
        if not actions:
            st.info("현재 기존 정책의 매수·매도 지시가 없습니다.")
            return
        for item in actions:
            alignment = item["transition_alignment"]
            icon = {"ALIGNED": "🟢", "NEUTRAL": "⚪", "DIVERGENT": "🟠"}[alignment["code"]]
            with st.container(border=True):
                st.markdown(f"#### {action_label(item['action'])} · {item['ticker']}")
                top = st.columns([1, 1.25, 1.35])
                top[0].markdown("**기존 전략 목표**  \n" + format_percent_label(item.get("target_pct")))
                top[1].markdown("**자금·집행 상태**  \n" + execution_label(item["execution_state"]))
                top[2].markdown(f"**새 전략과의 관계**  \n{icon} {alignment['label']}")
                st.caption("판단 근거")
                st.write(item["reason"])
                if item.get("required_usd") is not None:
                    money = st.columns(3)
                    money[0].metric("필요액", f"${item['required_usd']:,.2f}")
                    money[1].metric("결제 가능 현금", f"${float(item.get('cash_available_usd') or 0):,.2f}")
                    money[2].metric("부족액", f"${float(item.get('cash_shortfall_usd') or 0):,.2f}")
                    options = [funding_option_label(value) for value in item.get("funding_options") or []]
                    st.caption("자금 선택지: " + " · ".join(options or ["없음"]))
                if alignment["code"] == "DIVERGENT":
                    st.warning(alignment["reason"] + " 후보 정책을 현행 지시로 바꾸지는 않습니다.")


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

_render_transition_review(console)
_render_legacy_reference(actual, execution, int(horizons.get("conflict_count") or 0))

st.divider()
st.subheader(f"새 전략 전환 나침반 — {policy_label(destination['policy_version'])}")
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

bond_overlay = console["market_context"].get("bond_defense_regime") or {}
bond_state = str(bond_overlay.get("state") or "BLOCKED_DATA")
with st.expander(
    f"🛡️ 채권 방어 레짐 · {bond_overlay.get('label') or '판정 보류'} · 연구 그림자",
    expanded=bond_state not in {"BASE_MIXED", "BLOCKED_DATA"},
):
    st.caption(
        "주식과 함께 움직이는지(동행성)와 금리 상승으로 채권 자체가 손실을 보는지"
        "(듀레이션 스트레스)를 분리합니다. 실제 v2 밴드나 주문은 아직 바꾸지 않습니다."
    )
    if bond_state == "BLOCKED_DATA":
        st.warning(bond_overlay.get("reason") or "전체 수집 뒤 판정할 수 있습니다.")
    else:
        metrics = bond_overlay.get("metrics") or {}
        cards = st.columns(5)
        cards[0].metric("구조 명목 β", f"{float(metrics.get('nominal_structural')):+.2f}")
        cards[1].metric("구조 실질 β", f"{float(metrics.get('real_structural')):+.2f}")
        cards[2].metric("구조 인플레 β", f"{float(metrics.get('inflation_structural')):+.2f}")
        cards[3].metric("90일 명목 β", f"{float(metrics.get('nominal_now')):+.2f}")
        cards[4].metric("듀레이션 압박", str(bond_overlay.get("duration_stress") or "—"))
        if bond_overlay.get("structural_nowcast_conflict"):
            st.warning("3년 구조 판정과 90일 nowcast가 충돌해 방어 비중 확대를 보류합니다.")
        st.markdown(
            f"**동행성 유형:** `{bond_overlay.get('comovement_state')}` · "
            f"**관측 기준:** {bond_overlay.get('as_of_date') or metrics.get('as_of') or '—'}"
        )
        base = ADAPTIVE_GROWTH_POLICY["permanent_core"]
        targets = bond_overlay.get("research_targets") or {}
        st.dataframe([
            {
                "자산": ticker,
                "v2 기본": format_percent_label(float(base[ticker]["target"]) * 100),
                "상태별 연구 목표": format_percent_label(float(target) * 100),
                "변화": f"{(float(target) - float(base[ticker]['target'])) * 100:+.1f}%p",
            }
            for ticker, target in targets.items()
        ], width="stretch", hide_index=True)
        st.info(
            "RSSB·EDV·GDE·KMLM 합계 31%와 영구 코어 총 50%는 유지합니다. "
            "252거래일 그림자 검증·기존 규칙 대비 OOS 개선·사용자 승인을 모두 "
            "통과하기 전에는 이 표로 매매 수량을 만들지 않습니다."
        )

departures = [row for row in destination["bands"] if (row.get("status") or {}).get("code") not in {"IN_BAND", "TARGET_ONLY"}]
normal_bands = [row for row in destination["bands"] if row not in departures]
with st.expander(f"조치 확인이 필요한 후보 밴드 · {len(departures)}개", expanded=bool(departures)):
    st.caption("새 전략 전환 기준입니다. Hard 이탈과 Soft 이탈을 구분하며 현재 주문 지시는 아닙니다.")
    for row in departures:
        render_band_card(row)
with st.expander(f"정상 범위 후보 밴드 · {len(normal_bands)}개", expanded=False):
    for row in normal_bands:
        render_band_card(row)

st.divider()
st.subheader("시장 상태 판정과 상태별 운용")
st.caption("Layer 0 조기경보 → Layer 1 확정 신호 → Layer 2 가격 훼손 순으로 보수성이 높아집니다.")
current_state = console["market_context"]["market_state"]
regime = console["regime"]
state_policies = ADAPTIVE_GROWTH_POLICY["growth_by_state"]
accumulation = ADAPTIVE_GROWTH_POLICY["accumulation"]
for state in state_policies:
    active = state == current_state
    criteria = str((accumulation.get(state) or {}).get("criteria_kr") or "정책 정의 상태")
    with st.expander(f"{'●' if active else '○'} {state} · {criteria}", expanded=active):
        if active:
            l0, l1 = regime.get("layer0") or {}, regime.get("layer1") or {}
            st.markdown(
                f"**현재 근거:** Layer 0 {l0.get('score', 0)}/4 · "
                f"Layer 1 {l1.get('score', 0)}/4 · 상태 {current_state}"
            )
        policy = state_policies[state]
        st.dataframe([
            {"자산": "QQQM+위성" if ticker == "QQQM" else ticker,
             "목표": format_percent_label(float(band.get("target") or 0) * 100),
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
st.subheader(f"현재 생산 전술 · 활성 {len(active_tactics)}개")
legacy_only_active = [item for item in active_tactics if not item.get("destination_enabled", True)]
if legacy_only_active:
    st.info(
        " · ".join(item["label"] for item in legacy_only_active)
        + "은 기존 전략에서만 활성입니다. 새 전략 v2에서는 폐기되어 승격 후 적용되지 않습니다."
    )
if not active_tactics:
    st.success("현재 기본 상태 밴드 위에 추가로 겹친 전술이 없습니다.")
for item in active_tactics:
    with st.expander(f"● {item['label']} · {item['category']}", expanded=True):
        st.caption(
            "적용 범위: "
            + ("기존 전략만 · 새 전략에서는 폐기" if not item.get("destination_enabled", True)
               else "기존 전략 · 새 전략 v2")
        )
        st.write(item["impact"])
        st.caption(f"현재 근거: {_evidence_text(item['evidence'])}")
        st.caption(f"발동: {item['trigger']} · 해제: {item['release']}")

with st.expander(f"사용 가능한 전술 도감 · 비활성 {len(inactive_tactics)}개", expanded=False):
    st.dataframe([
        {"전술": item["label"], "분류": item["category"],
         "새 전략": "사용" if item.get("destination_enabled", True) else "폐기",
         "발동": item["trigger"], "해제": item["release"], "영향": item["impact"]}
        for item in inactive_tactics
    ], width="stretch", hide_index=True)
st.caption("적용 순서: 기본 상태 밴드 → 활성 전술 제한 → 더 보수적인 실효 한도. 합산 가능한 효과가 아니므로 별도 누적 수익처럼 더하지 않습니다.")

"""adaptive_growth_v2 생산 운용과 구조 전환을 보여주는 전략·전술 화면."""

from __future__ import annotations

from strategy_registry import production_policy_display_name

import plotly.graph_objects as go
import streamlit as st

from analyzers.operations_console import _structure_blocks, asset_band_rows, band_position, build_operations_snapshot
from analyzers.deep_buy_ammo import verify_ammo_snapshot
from broker_current_portfolio import observed_usd_allocation
from config import ADAPTIVE_GROWTH_POLICY
from database import load_active_deep_buy_ammo_cycle
from ui.broker_current_portfolio_panel import display_policy_snapshot, load_current_view
from ui.core_transition_panel import render_core_transition_panel
from ui.strategy_calculator_panel import render_strategy_calculator_panel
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


def _variable_figure(rows: list[dict], *, observed: bool) -> go.Figure:
    targets = ADAPTIVE_GROWTH_POLICY["growth_by_state"]
    states = list(targets)
    current = {row["ticker"]: row["current_pct"] for row in rows}
    values = {
        label: [current.get(ticker)] if observed else []
        for ticker, label in (("QLD", "QLD"), ("QQQM", "QQQM+위성"), ("CASH_EQUIV", "CASH_EQUIV"))
    }
    for policy in targets.values():
        values["QLD"].append(float(policy["QLD"].get("target") or 0) * 100)
        values["QQQM+위성"].append(float(policy["QQQM"].get("target") or 0) * 100)
        values["CASH_EQUIV"].append(float(policy["CASH_EQUIV"].get("target") or 0) * 100)
    if observed:
        states.insert(0, "증권사 조회 비중")
    fig = go.Figure()
    colors = {"QLD": "#315b8a", "QQQM+위성": "#8a61a8", "CASH_EQUIV": "#9ca8b8"}
    for ticker, vals in values.items():
        fig.add_bar(
            y=states, x=vals, name=ticker, orientation="h", marker_color=colors[ticker],
            text=[f"{ticker} {value:g}%" if value is not None and value >= 3 else "" for value in vals],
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
        y=tickers, x=current, name="증권사 조회 비중", orientation="h", marker_color="#315b8a",
        text=[format_percent_label(value) for value in current], textposition="outside",
    )
    fig.add_scatter(
        y=tickers, x=target, name=f"{production_policy_display_name()} 목표", mode="markers",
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
    """adaptive 생산 정책으로 구조를 옮기는 현재 운용 방향을 보여준다."""
    transition = console["portfolio"].get("transition") or {}
    funding = transition.get("funding") or {}
    readiness = console["policy_snapshot"].get("structure_readiness") or {}
    authority = console.get("authority") or {}
    execution = console.get("execution") or {}

    st.subheader(f"{production_policy_display_name()} 전환 운용")
    if authority.get("adaptive_production"):
        st.success(
            f"{production_policy_display_name()}가 현재 유일한 생산 판단 기준입니다. 아래는 구조를 v2로 "
            "옮기는 운용 방향이며, 정수 주문은 canonical 계산기와 사용자 승인이 필요합니다."
        )
    else:
        st.error(
            f"{production_policy_display_name()} 생산 권한 계약을 확인하지 못했습니다. 구전략으로 되돌아가지 않으며 "
            "시스템 상태·복구에서 전환 상태를 복구하기 전 매매 판단을 보류합니다."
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
    summary[1].metric("전환 운용 방향", f"{len(actions)}건")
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
            f"사용 가능 원장 현금 ${settled_reference:,.2f}은 아직 초안 재원에 넣지 않았습니다. "
            "M1 계산기에서 ‘기존 원장 현금 사용’을 선택한 경우에만 반영됩니다."
        )

    checks = readiness.get("failed_checks") or []
    if checks:
        st.info("현재 구조 과제: " + " · ".join(structure_check_label(value) for value in checks))
    else:
        st.success(f"{production_policy_display_name()}의 목표 구조가 충족되었습니다. 다음 증거 관문을 계속 점검합니다.")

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
        st.info("현재 계산된 구조 전환 행동이 없습니다.")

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
    """구전략을 주문 권위 없이 감사·회귀 비교용으로만 보존한다."""
    actions = actual.get("actions") or []
    title = (
        f"보관된 기존 전략 v5 비교 결과 · {len(actions)}건"
        f" · {production_policy_display_name()}과 반대 방향 {conflict_count}건"
    )
    with st.expander(title, expanded=False):
        st.caption(
            "기존 전략 v5는 생산·주문 권한이 없습니다. 과거 동작 회귀와 전환 효과를 "
            "감사하기 위한 참고 결과이며 현재 매매 근거로 사용하지 않습니다."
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
                top[2].markdown(f"**{production_policy_display_name()}과의 관계**  \n{icon} {alignment['label']}")
                st.caption("판단 근거")
                st.write(item["reason"])
                if item.get("required_usd") is not None:
                    money = st.columns(3)
                    money[0].metric("필요액", f"${item['required_usd']:,.2f}")
                    money[1].metric("사용 가능 원장 현금", f"${float(item.get('cash_available_usd') or 0):,.2f}")
                    money[2].metric("부족액", f"${float(item.get('cash_shortfall_usd') or 0):,.2f}")
                    options = [funding_option_label(value) for value in item.get("funding_options") or []]
                    st.caption("자금 선택지: " + " · ".join(options or ["없음"]))
                if alignment["code"] == "DIVERGENT":
                    st.warning(alignment["reason"] + " 보관 결과를 현재 지시로 승격하지 않습니다.")


inject_console_css()
st.title("🧭 전략·전술")
from ui.broker_refresh_panel import watch_broker_publication
watch_broker_publication(st, key="strategy_broker_publication")
st.caption(f"{production_policy_display_name()}의 현재 생산 판단, 구조 전환 방향, 활성 전술을 한 화면에서 확인합니다.")

broker_view = load_current_view()
allocation = observed_usd_allocation(broker_view)
settled_cash_ready = broker_view.get("settled_cash_certified") is True
if settled_cash_ready:
    render_strategy_calculator_panel()

try:
    console = _load_console()
except Exception as exc:
    st.error(f"전략·전술 스냅샷을 만들 수 없습니다: {exc}")
    render_core_transition_panel(st, allocation=allocation, observed_at=broker_view.get("cohort_at"))
    st.stop()

render_authority_strip(console)
render_asof(console)
render_health_banner(console["health"], compact=True)

horizons = console["strategy_horizons"]
destination = horizons["destination"]
execution = console["execution"]

if settled_cash_ready:
    _render_transition_review(console)
else:
    st.subheader(f"{production_policy_display_name()} 전환 운용")
    st.info("증권사 결제 현금 확인을 기다리고 있습니다. 전환 금액·주문 수량 계산은 보류 상태입니다.")
_render_legacy_reference(
    horizons.get("legacy_reference") or {},
    execution,
    int(horizons.get("legacy_conflict_count") or 0),
)

_ammo_cycle = load_active_deep_buy_ammo_cycle()
_gear_active = str((console.get("regime") or {}).get("gear_state") or "standby") != "standby"
if _gear_active and not _ammo_cycle:
    st.error(
        "딥바이 기어는 활성인데 승인된 v2 고정 탄약 스냅샷이 없습니다. "
        "거래·현금 기록에서 사이클을 승인하기 전 수량은 NEEDS_AMMO_SNAPSHOT입니다."
    )
elif _ammo_cycle:
    _ammo_check = verify_ammo_snapshot(_ammo_cycle)
    with st.expander(
        f"🎯 딥바이 고정 탄약 승인 기록 · {_ammo_check['status']}",
        expanded=False,
    ):
        st.metric("승인 시 고정 탄약", f"${float(_ammo_cycle['initial_ammo_usd']):,.2f}")
        st.write(
            f"cycle `{_ammo_cycle['cycle_id']}` · 기준 {_ammo_cycle['as_of_date']} · "
            f"snapshot `{_ammo_cycle['snapshot_hash'][:16]}…`"
        )
        st.caption(
            "SCOUT 40% → MAIN1 30% → MAIN2 30%가 같은 분모를 사용합니다. "
            f"별도 승인 보충 탄약 ${float(_ammo_cycle.get('supplemental_ammo_usd') or 0):,.2f}은 "
            "초기 분모에 합치지 않습니다. 생성·종료는 거래·현금 기록에서 합니다."
        )

st.divider()
st.subheader(f"현재 적용 밴드 — {policy_label(destination['policy_version'])}")
if destination["authority"] == "PRODUCTION":
    st.success("이 밴드가 현재 생산 운용 기준입니다. 밴드 이탈은 방향 신호이며 주문 승인은 별도입니다.")
else:
    st.error(
        "adaptive 생산 권한을 확인하지 못해 밴드를 실행 판단에 사용할 수 없습니다. "
        "구전략으로 자동 복귀하지 않습니다."
    )
policy_display = display_policy_snapshot(console["policy_snapshot"], allocation)
bands = asset_band_rows(policy_display)
if allocation is None:
    st.info("두 증권사의 USD 자산·현금 조회가 확인되면 현재 비중을 표시합니다.")
    bands = [{**row, "current_pct": None, "status": band_position(None, None)} for row in bands]
else:
    st.caption("현재 비중은 메리츠·토스 USD 자산·현금 조회 합계를 기준으로 계산합니다.")
    render_structure_bar(_structure_blocks(policy_display))

core_rows = [row for row in bands if row["block"] == "영구 코어"]
variable_rows = [row for row in bands if row["block"] in {"가변 성장", "현금·탄약"}]
left, right = st.columns(2)
with left:
    st.markdown("#### 영구 코어 50%")
    st.caption(f"막대는 증권사 조회 비중, ◆는 {production_policy_display_name()} 목표")
    st.plotly_chart(_permanent_figure(core_rows), width="stretch")
with right:
    st.markdown("#### 가변 성장·현금 50%")
    st.caption(f"현재 판정 {console['market_context']['market_state']} · QQQM과 위성은 하나의 성장 버킷")
    st.plotly_chart(_variable_figure(variable_rows, observed=allocation is not None), width="stretch")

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

departures = [row for row in bands if row["status"]["code"] in {"BELOW_HARD", "ABOVE_HARD", "BELOW_SOFT", "ABOVE_SOFT"}]
normal_bands = [row for row in bands if row not in departures]
if departures:
    with st.expander(f"증권사 조회 비중의 밴드 이탈 · {len(departures)}개", expanded=True):
        st.caption("조회 비중을 정책 범위와 비교한 결과입니다. 주문 수량에는 검증된 결제 현금이 필요합니다.")
        for row in departures:
            render_band_card(row)
normal_title = "정상 범위·목표 밴드" if allocation is not None else "정책 목표 밴드"
with st.expander(f"{normal_title} · {len(normal_bands)}개", expanded=False):
    for row in normal_bands:
        render_band_card(row)

render_core_transition_panel(
    st,
    allocation=allocation,
    observed_at=broker_view.get("cohort_at"),
    policy_snapshot=console["policy_snapshot"] if console["authority"].get("adaptive_production") else None,
)

st.divider()
st.subheader("시장 상태 판정과 상태별 운용")
st.caption("Layer 0 조기경보 → Layer 1 확정 신호 → Layer 2 가격 훼손 순으로 보수성이 높아집니다.")
current_state = console["market_context"]["market_state"]
regime = console["regime"]
single_watch = console["market_context"].get("single_confirmation_watch") or {}
if single_watch.get("active"):
    st.warning(
        f"{single_watch.get('label')}\n\n{single_watch.get('reason')}"
    )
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
active_tactics = [
    item for item in console["tactics"]
    if item["active"] and item.get("destination_enabled", True)
]
inactive_tactics = [
    item for item in console["tactics"]
    if not item["active"] and item.get("destination_enabled", True)
]
st.subheader(f"현재 생산 전술 · 활성 {len(active_tactics)}개")
legacy_only_active = [
    item for item in console["tactics"]
    if item["active"] and not item.get("destination_enabled", True)
]
if legacy_only_active:
    st.info(
        " · ".join(item["label"] for item in legacy_only_active)
        + "은 보관된 구전략 전용이라 현재 생산 판단에는 적용되지 않습니다."
    )
if not active_tactics:
    st.success("현재 기본 상태 밴드 위에 추가로 겹친 전술이 없습니다.")
for item in active_tactics:
    with st.expander(f"● {item['label']} · {item['category']}", expanded=True):
        st.caption(
            "적용 범위: "
            + ("구전략 전용 · 현재 비활성" if not item.get("destination_enabled", True)
               else production_policy_display_name())
        )
        st.write(item["impact"])
        st.caption(f"현재 근거: {_evidence_text(item['evidence'])}")
        st.caption(f"발동: {item['trigger']} · 해제: {item['release']}")

with st.expander(f"사용 가능한 전술 도감 · 비활성 {len(inactive_tactics)}개", expanded=False):
    st.dataframe([
        {"전술": item["label"], "분류": item["category"],
         production_policy_display_name(): "사용",
         "발동": item["trigger"], "해제": item["release"], "영향": item["impact"]}
        for item in inactive_tactics
    ], width="stretch", hide_index=True)
st.caption("적용 순서: 기본 상태 밴드 → 활성 전술 제한 → 더 보수적인 실효 한도. 합산 가능한 효과가 아니므로 별도 누적 수익처럼 더하지 않습니다.")

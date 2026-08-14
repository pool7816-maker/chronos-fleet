"""Phase 41 새 포트폴리오 구조·밴드 화면."""

from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from analyzers.operations_console import build_operations_snapshot
from ui.console_components import (
    inject_console_css,
    render_asof,
    render_authority_strip,
    render_band_rail,
    render_health_banner,
    render_page_link,
    render_structure_bar,
    format_percent_label,
)


@st.cache_data(ttl=60, show_spinner=False)
def _load_console() -> dict:
    return build_operations_snapshot()


inject_console_css()
st.title("💼 포트폴리오")
st.caption("실제 보유를 영구 코어·가변 성장·현금 탄약으로 보고, 위성은 QQQM 성장 버킷 안에서 차감합니다.")

try:
    console = _load_console()
except Exception as exc:
    st.error(f"포트폴리오 화면을 만들 수 없습니다: {exc}")
    st.stop()

render_authority_strip(console)
render_asof(console)
render_health_banner(console["health"], compact=True)

portfolio = console["portfolio"]
accounting = portfolio["accounting"] or {}
blocks = portfolio["structure_blocks"]
total = accounting.get("total_value_usd")
band_rows = portfolio["asset_bands"]
hard = [r for r in band_rows if (r.get("status") or {}).get("code") in {"BELOW_HARD", "ABOVE_HARD"}]
soft = [r for r in band_rows if (r.get("status") or {}).get("code") in {"BELOW_SOFT", "ABOVE_SOFT"}]

metrics = st.columns(6)
metrics[0].metric("총자산", f"${float(total):,.2f}" if total is not None else "—")
for col, block in zip(metrics[1:5], blocks):
    col.metric(block["label"], f"{block['current_pct']:.2f}%", block["target"])
metrics[5].metric("밴드 확인", f"{len(hard)+len(soft)}개", f"Hard {len(hard)}")

render_structure_bar(blocks)
structure_sum = sum(float(item.get("current_pct") or 0) for item in blocks)
if accounting.get("valid") and abs(structure_sum - 100.0) > 0.15:
    st.error(f"구조 합계가 100%와 대사되지 않습니다: {structure_sum:.3f}%")

tab_structure, tab_perf, tab_risk, tab_cash, tab_transition = st.tabs([
    "구조·밴드", "성과·보유", "분산·위험노출", "현금·배당·세금", "새 전략 전환"
])

with tab_structure:
    st.subheader("실제 보유 구조")
    st.caption("막대는 현재 보유 합계입니다. 목표는 장기 전환 목적지이며 승격 전 주문 기준이 아닙니다.")
    core_rows = [row for row in band_rows if row["block"] == "영구 코어"]
    variable_rows = [row for row in band_rows if row["block"] == "가변 성장"]
    col_core, col_variable = st.columns(2)
    with col_core:
        st.markdown("#### 영구 코어")
        fig = go.Figure()
        fig.add_bar(
            y=[row["ticker"] for row in core_rows],
            x=[row.get("current_pct") for row in core_rows],
            orientation="h", name="현재", marker_color="#315b8a",
            text=[format_percent_label(row.get("current_pct")) for row in core_rows],
            textposition="outside",
        )
        fig.add_scatter(
            y=[row["ticker"] for row in core_rows],
            x=[row.get("target_pct") for row in core_rows],
            mode="markers", name="새 전략 목표",
            marker={"symbol": "diamond", "size": 12, "color": "#e46f2e"},
        )
        fig.update_layout(height=330, margin={"l": 10, "r": 45, "t": 20, "b": 20},
                          yaxis={"autorange": "reversed"}, xaxis_title="비중(%)",
                          legend={"orientation": "h", "y": 1.12})
        st.plotly_chart(fig, width="stretch")
    with col_variable:
        st.markdown(f"#### 가변 성장·현금 · {console['market_context']['market_state']}")
        readiness = console["policy_snapshot"].get("structure_readiness") or {}
        fig = go.Figure(go.Bar(
            y=["현재 실제"], orientation="h",
            x=[sum(float(row.get("current_pct") or 0) for row in variable_rows)],
            marker_color="#315b8a", text=[
                " · ".join(
                    f"{row.get('display_label') or row['ticker']} {format_percent_label(row.get('current_pct'))}"
                    for row in variable_rows
                )
            ], textposition="inside", name="위험자산",
        ))
        cash = float(readiness.get("cash_equiv_weight_pct") or 0)
        fig.add_bar(y=["현재 실제"], x=[cash], orientation="h", marker_color="#9ca8b8",
                    text=[f"현금성 {format_percent_label(cash)}" if cash >= 2 else ""],
                    textposition="inside", name="현금성")
        fig.update_layout(barmode="stack", height=190, margin={"l": 10, "r": 20, "t": 20, "b": 35},
                          xaxis={"title": "비중(%)", "range": [0, 55]},
                          legend={"orientation": "h", "y": 1.25})
        st.plotly_chart(fig, width="stretch")
        st.caption("상태별 목표 조합과 전술 제한은 전략·전술 화면에서 확인합니다.")

    departures = [r for r in band_rows if (r.get("status") or {}).get("code") not in {"IN_BAND", "TARGET_ONLY"}]
    with st.expander(f"새 전략 후보 밴드 상세 · 이탈 {len(departures)}개", expanded=bool(departures)):
        st.info("후보 밴드는 장기 전환 나침반입니다. 현재 실제 매매 판단은 생산 정책 지시를 확인합니다.")
        for row in band_rows:
            render_band_rail(row)

with tab_perf:
    daily_rows = console["portfolio_snapshot"].get("daily_rows") or []
    show = []
    for row in daily_rows:
        show.append({
            "자산": row.get("ticker"), "수량": row.get("shares"),
            "현재가": row.get("current_price"), "평가액 USD": row.get("market_value_usd"),
            "현재 비중%": row.get("weight_pct"), "손익%": row.get("pnl_pct"),
            "일간%": row.get("daily_ret_pct"), "고점대비%": row.get("mdd_from_peak"),
        })
    if show:
        st.dataframe(show, width="stretch", hide_index=True)
    else:
        st.info("권위 포트폴리오 상세 행이 없습니다.")
    render_page_link("pages/05_performance.py", label="장기 성과·벤치마크 상세", icon="📊")

with tab_risk:
    try:
        from analyzers.exposure import compute_exposure, defensive_role_drift

        exposure = compute_exposure()
        if exposure.get("available"):
            rc = st.columns(5)
            rc[0].metric("주식 β", exposure["equity_beta"])
            rc[1].metric("총노출", f"{exposure['gross']}x")
            rc[2].metric("듀레이션", f"{exposure['duration_yr']}년")
            rc[3].metric("금 노출", f"{exposure['gold_pct']}%")
            rc[4].metric("추세 노출", f"{exposure['trend_pct']}%")
        drift = defensive_role_drift()
        if drift:
            st.dataframe(drift, width="stretch", hide_index=True)
        st.caption("실질 노출과 역할 드리프트는 관찰용이며 자동 매매에 연결되지 않습니다.")
    except Exception as exc:
        st.warning(f"위험노출 조회 실패: {exc}")

with tab_cash:
    from ui.cash_reconciliation_panel import load_cash_reconciliation_view

    live_cash = load_cash_reconciliation_view()
    live_cash_status = live_cash.get("status") or {}
    live_reconciliation = live_cash.get("reconciliation") or {}
    live_cash_equiv = live_cash.get("cash_equiv") or {}
    cash_pct = live_cash.get("cash_equiv_weight_pct")
    settled = (
        live_reconciliation.get("settled_cash_available_usd")
        if live_cash_status.get("settlement_ready")
        else accounting.get("settled_cash_available_usd")
    )
    cash_value = live_cash_equiv.get("cash_equiv_value_usd")
    cc = st.columns(4)
    cc[0].metric("현금성 비중", f"{float(cash_pct):.2f}%" if cash_pct is not None else "—")
    cc[1].metric("CASH_EQUIV 총액", f"${float(cash_value):,.2f}" if cash_value is not None else "—")
    cc[2].metric("결제 가능 USD", f"${float(settled):,.2f}" if settled is not None else "—")
    cc[3].metric("현재 상태 목표", f"{next((r['target_pct'] for r in band_rows if r['ticker']=='CASH_EQUIV'), 0):.1f}%")
    cash_status = live_cash_status or accounting.get("cash_reconciliation") or {}
    if cash_status:
        st.caption(
            f"현금 대사: {cash_status.get('label', '—')} · "
            f"확인 {cash_status.get('reconciliation_date') or '—'} · "
            f"{cash_status.get('reason') or ''}"
        )
    st.caption(
        f"구성: SGOV ${float(live_cash_equiv.get('sgov_value_usd') or 0):,.2f} + "
        f"USD/KRW 현금 ${float(live_cash_equiv.get('cash_value_usd') or 0):,.2f} · "
        "브로커 잔고 저장 즉시 반영"
    )
    render_page_link("pages/02_manual_input.py", label="현금·대사 입력", icon="🔧")
    render_page_link("pages/04_trades.py", label="거래·배당 기록", icon="🧾")

with tab_transition:
    transition = portfolio.get("transition") or {}
    funding = transition.get("funding") or {}
    st.info("장기 목적지는 adaptive_growth_v2입니다. 현재 전환 정보는 검토용이며 주문이 아닙니다.")
    tr = st.columns(4)
    tr[0].metric("상태", transition.get("state") or "—")
    tr[1].metric("자금", funding.get("state") or "—")
    tr[2].metric("검토 행동", f"{transition.get('action_count', 0)}건")
    tr[3].metric("부족액", f"${float(funding.get('cash_shortfall_pre_cost_usd') or 0):,.2f}")
    if transition.get("actions"):
        st.dataframe(transition["actions"], width="stretch", hide_index=True)
    conflicts = console["strategy_horizons"].get("conflict_count", 0)
    if conflicts:
        st.warning(f"현행 지시 중 새 전략 목표와 반대 방향 {conflicts}건 — 전략·전술 화면에서 함께 검토하세요.")
    st.caption(transition.get("next_step") or "승인 전 실행하지 않습니다.")

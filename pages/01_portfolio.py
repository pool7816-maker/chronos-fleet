"""Phase 41 새 포트폴리오 구조·밴드 화면."""

from __future__ import annotations

from strategy_registry import production_policy_display_name

import plotly.graph_objects as go
import streamlit as st

from analyzers.operations_console import _structure_blocks, asset_band_rows, build_operations_snapshot
from broker_current_portfolio import observed_usd_allocation
from database import load_satellite_asset_metadata
from satellite_taxonomy import build_satellite_group_view
from strategy_registry import destination_strategic_tickers
from ui.broker_current_portfolio_panel import (
    load_current_view,
    display_policy_snapshot,
    render_current_cash,
    render_current_positions,
    render_current_summary,
)
from ui.console_components import (
    inject_console_css,
    render_asof,
    render_authority_strip,
    render_band_card,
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
from ui.broker_refresh_panel import watch_broker_publication
watch_broker_publication(st, key="portfolio_broker_publication")
broker_view = load_current_view()
render_current_summary(st, broker_view)

try:
    console = _load_console()
except Exception as exc:
    render_current_positions(st, broker_view)
    render_current_cash(st, broker_view)
    st.error(f"원장·전략 자료를 확인하지 못했습니다: {exc}")
    st.stop()

render_authority_strip(console)
render_asof(console)
render_health_banner(console["health"], compact=True)

allocation = observed_usd_allocation(broker_view)
policy_display = display_policy_snapshot(console["policy_snapshot"], allocation)
accounting = allocation or {}
blocks = _structure_blocks(policy_display) if allocation else []
total = accounting.get("total_value_usd")
band_rows = asset_band_rows(policy_display)
try:
    satellite_metadata_rows = load_satellite_asset_metadata()
    satellite_metadata_error = ""
except Exception as exc:
    satellite_metadata_rows = []
    satellite_metadata_error = str(exc)

accounting_weights = {
    str(ticker).strip().upper(): float(weight or 0.0)
    for ticker, weight in (accounting.get("weights_pct") or {}).items()
}
strategic_tickers = destination_strategic_tickers()
satellite_tickers = {
    ticker for ticker, weight in accounting_weights.items()
    if weight > 1e-9 and ticker not in strategic_tickers
}
satellite_group_view = build_satellite_group_view(
    weights_pct=accounting_weights,
    metadata_rows=satellite_metadata_rows,
    satellite_tickers=satellite_tickers,
)
hard = [r for r in band_rows if (r.get("status") or {}).get("code") in {"BELOW_HARD", "ABOVE_HARD"}]
soft = [r for r in band_rows if (r.get("status") or {}).get("code") in {"BELOW_SOFT", "ABOVE_SOFT"}]

block_by_id = {str(block.get("id")): block for block in blocks}
growth = block_by_id.get("growth") or {}
legacy = block_by_id.get("legacy") or {}
tab_broker, tab_cash, tab_structure, tab_perf, tab_risk, tab_transition = st.tabs([
    "증권사 보유", "현금", "구조·밴드", "성과", "분산·위험노출", "v2 구조 전환"
])

with tab_broker:
    render_current_positions(st, broker_view)
    render_current_cash(st, broker_view)

def _render_structure():
    st.subheader("증권사 보유 구조")
    st.caption(f"비중은 USD 조회 합계 기준입니다. 기타 통화는 별도이며 목표는 {production_policy_display_name()}의 생산 기준입니다.")
    metrics = st.columns(4)
    metrics[0].metric("USD 자산·현금 조회 합계", f"${float(total):,.2f}")
    for col, block_id in zip(metrics[1:], ("core", "growth", "cash")):
        block = block_by_id.get(block_id) or {}
        current = float(block.get("current_pct") or 0.0)
        target = float(block.get("target_pct") or 0.0)
        col.metric(f"{block.get('label') or block_id} · 목표 {target:g}%", f"{current:.2f}%")
        col.caption(f"목표 대비 {current - target:+.2f}%p")
    detail_metrics = st.columns(3)
    detail_metrics[0].metric("QQQM+위성 통합 버킷", f"{float(growth.get('integrated_bucket_pct') or 0):.2f}%")
    detail_metrics[0].caption(
        f"QQQM {float(growth.get('qqqm_included_pct') or 0):.2f}% + "
        f"위성 {float(growth.get('satellite_included_pct') or 0):.2f}% · "
        f"목표 {float(growth.get('integrated_bucket_target_pct') or 0):g}% · "
        f"Hard {float(growth.get('integrated_bucket_hard_floor_pct') or 0):g}~"
        f"{float(growth.get('integrated_bucket_hard_cap_pct') or 0):g}%")
    detail_metrics[1].metric("조회 비중 밴드 이탈", f"{len(hard) + len(soft)}개")
    detail_metrics[1].caption(f"Hard {len(hard)} · Soft {len(soft)}")
    structure_sum = sum(float(item.get("current_pct") or 0) for item in blocks)
    legacy_pct = float(legacy.get("current_pct") or 0)
    if legacy_pct > 0.01:
        detail_metrics[2].metric("구체제 잔여", f"{legacy_pct:.2f}%")
        detail_metrics[2].caption("목표 0% · 해소 검토")
    else:
        detail_metrics[2].metric("조회 구조 합계", f"{structure_sum:.2f}%")
    render_structure_bar(blocks)
    if abs(structure_sum - 100.0) > 0.15:
        st.error(f"구조 합계가 100%와 대사되지 않습니다: {structure_sum:.3f}%")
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
            mode="markers", name=f"{production_policy_display_name()} 목표",
            marker={"symbol": "diamond", "size": 12, "color": "#e46f2e"},
        )
        fig.update_layout(height=330, margin={"l": 10, "r": 45, "t": 20, "b": 20},
                          yaxis={"autorange": "reversed"}, xaxis_title="비중(%)",
                          legend={"orientation": "h", "y": 1.12})
        st.plotly_chart(fig, width="stretch")
    with col_variable:
        st.markdown(f"#### 가변 성장·현금 · {console['market_context']['market_state']}")
        readiness = policy_display["structure_readiness"]
        fig = go.Figure()
        variable_colors = {"QLD": "#315b8a", "QQQM": "#8a61a8"}
        for row in variable_rows:
            value = float(row.get("current_pct") or 0)
            label = str(row.get("display_label") or row["ticker"])
            fig.add_bar(
                y=["증권사 조회"], orientation="h", x=[value],
                marker_color=variable_colors.get(row["ticker"], "#4f79a7"),
                text=[f"{label} {format_percent_label(value)}" if value >= 3 else ""],
                textposition="inside", name=label,
                hovertemplate=f"{label} %{{x:.2f}}%<extra></extra>",
            )
        cash = float(readiness.get("cash_equiv_weight_pct") or 0)
        fig.add_bar(y=["증권사 조회"], x=[cash], orientation="h", marker_color="#9ca8b8",
                    text=[f"현금성 {format_percent_label(cash)}" if cash >= 2 else ""],
                    textposition="inside", name="현금성")
        fig.update_layout(barmode="stack", height=190, margin={"l": 10, "r": 20, "t": 20, "b": 35},
                          xaxis={"title": "비중(%)", "range": [0, 55]},
                          legend={"orientation": "h", "y": 1.25})
        st.plotly_chart(fig, width="stretch")
        variable_total = sum(float(row.get("current_pct") or 0) for row in variable_rows) + cash
        variable_target = float(growth.get("target_pct") or 0) + float(
            block_by_id.get("cash", {}).get("target_pct") or 0)
        st.caption(
            f"현재 가변 성장·현금 합계 {variable_total:.2f}% / 상태 목표 {variable_target:.0f}% · "
            f"차이 {variable_total - variable_target:+.2f}%p. 남는 차이는 현재 영구 코어 초과와 대응합니다."
        )

    satellite_groups = satellite_group_view["groups"]
    confirmed_satellite_groups = [
        group for group in satellite_groups
        if group.get("group_cap_pct") is not None
    ]
    satellite_needs_attention = bool(
        satellite_group_view["unclassified_tickers"]
        or satellite_group_view["individual_breaches"]
        or satellite_group_view["group_breaches"]
        or satellite_metadata_error
    )
    with st.expander(
        f"🛸 위성 집중그룹 · {len(confirmed_satellite_groups)}개 확정 · 합계 "
        f"{float(satellite_group_view['total_pct']):.2f}%",
        expanded=satellite_needs_attention,
    ):
        st.caption(
            "위성 합계 자체에는 별도 상한이 없습니다. 개별 종목 2%와 같은 주 "
            "집중그룹 합계 4%를 확인하며, 위성 전체는 QQQM과 통합 성장 버킷을 공유합니다."
        )
        if satellite_metadata_error:
            st.error(f"위성 분류를 불러오지 못했습니다: {satellite_metadata_error}")
        if not satellite_groups:
            st.info("현재 보유 중인 위성 종목이 없습니다.")
        else:
            sat_metrics = st.columns(4)
            sat_metrics[0].metric("위성 합계", f"{float(satellite_group_view['total_pct']):.2f}%")
            sat_metrics[1].metric(
                "확정 집중그룹", f"{len(confirmed_satellite_groups)}개")
            sat_metrics[2].metric(
                "미분류",
                f"{len(satellite_group_view['unclassified_tickers'])}종목",
            )
            sat_metrics[3].metric(
                "상한 초과",
                f"{len(satellite_group_view['individual_breaches']) + len(satellite_group_view['group_breaches'])}건",
            )

            review_tickers = satellite_group_view.get("review_tickers") or []
            missing_tickers = [
                ticker for ticker in satellite_group_view["unclassified_tickers"]
                if ticker not in review_tickers
            ]
            if review_tickers:
                st.warning(
                    "기타·분류 재검토는 실제 산업군이 아니어서 4% 검사를 "
                    "완료하지 않습니다: " + ", ".join(review_tickers)
                )
            if missing_tickers:
                st.warning(
                    "집중그룹 미분류 — 4% 검사를 확정할 수 없습니다: "
                    + ", ".join(missing_tickers)
                )
            group_rows = []
            for group in satellite_groups:
                headroom = group.get("group_headroom_pct")
                if headroom is None:
                    headroom_display = "—"
                elif float(headroom) < 0:
                    headroom_display = f"초과 {abs(float(headroom)):.2f}%p"
                else:
                    headroom_display = f"{float(headroom):.2f}%p"
                group_rows.append({
                    "집중그룹": group["group_label"],
                    "그룹 비중": f"{float(group['weight_pct']):.2f}%",
                    "4%까지 잔여": headroom_display,
                    "상태": group["status"],
                    "구성 종목": " · ".join(group["tickers"]),
                })
            st.dataframe(group_rows, width="stretch", hide_index=True)

            group_by_key = {str(group["group_key"]): group for group in satellite_groups}
            selected_group_key = st.selectbox(
                "그룹 상세",
                options=list(group_by_key),
                format_func=lambda key: (
                    f"{group_by_key[key]['group_label']} · "
                    f"{float(group_by_key[key]['weight_pct']):.2f}%"
                ),
                key="portfolio_satellite_group_detail",
            )
            selected_group = group_by_key[selected_group_key]
            detail_rows = []
            for position in selected_group["positions"]:
                ticker = str(position["ticker"])
                market_value = accounting["market_values_usd"].get(ticker)
                individual_headroom = float(position["individual_headroom_pct"])
                detail_rows.append({
                    "종목": ticker,
                    "현재 비중": f"{float(position['weight_pct']):.2f}%",
                    "2%까지 잔여": (
                        f"초과 {abs(individual_headroom):.2f}%p"
                        if individual_headroom < 0
                        else f"{individual_headroom:.2f}%p"
                    ),
                    "개별 상태": position["individual_status"],
                    "평가액 USD": (
                        f"${market_value:,.2f}" if market_value is not None else "—"
                    ),
                    "위험 노출": position["risk_tags_display"],
                    "외부 평가 기준일": position["external_evaluation_asof"] or "—",
                })
            st.dataframe(detail_rows, width="stretch", hide_index=True)
            render_page_link(
                "pages/04_trades.py",
                label="위성 집중그룹·위험 노출 수정",
                icon="🏷️",
            )

    departures = [r for r in band_rows if (r.get("status") or {}).get("code") not in {"IN_BAND", "TARGET_ONLY"}]
    normal_bands = [row for row in band_rows if row not in departures]
    with st.expander(f"조치 확인이 필요한 현재 밴드 · {len(departures)}개", expanded=bool(departures)):
        st.info(
            f"{production_policy_display_name()}의 현재 생산 밴드입니다. Hard와 Soft 이탈은 운용 방향을 정하지만, "
            "정수 주문은 canonical 계산기·사용 가능 CASH 원장·사용자 승인을 별도로 통과해야 합니다."
        )
        for row in departures:
            render_band_card(row)
    with st.expander(f"정상 범위 현재 밴드 · {len(normal_bands)}개", expanded=False):
        for row in normal_bands:
            render_band_card(row)

with tab_structure:
    if allocation:
        _render_structure()
    else:
        st.info("확인된 증권사 USD 자료가 모이면 보유 구조를 표시합니다.")

with tab_perf:
    from broker_review_store import load_latest_review
    from ui.broker_review_panel import render_broker_review_panel
    render_broker_review_panel(load_review=load_latest_review)
    from broker_review_store import load_latest_trade_candidates
    from ui.broker_candidate_panel import render_broker_candidate_panel
    render_broker_candidate_panel(load_candidates=load_latest_trade_candidates)
    from broker_rollforward_store import load_latest_fx_review, load_latest_history_review
    from ui.broker_fx_review_panel import render_broker_fx_review_panel
    render_broker_fx_review_panel(load_review=load_latest_fx_review)
    from ui.broker_history_reconciliation_panel import render_broker_history_reconciliation_panel
    render_broker_history_reconciliation_panel(load_review=load_latest_history_review)
    from broker_collection_review import load_broker_collection_review
    from server_monitor import read_broker_status
    from ui.broker_collection_panel import render_broker_collection_panel
    render_broker_collection_panel(load_review=load_broker_collection_review, load_monitor=read_broker_status)
    from broker_sync_review import load_sync_review
    from broker_sync_snapshot import load_account_snapshot
    from ui.broker_sync_panel import render_broker_sync_panel
    render_broker_sync_panel(load_review=load_sync_review, load_accounts=load_account_snapshot)
    render_page_link("pages/05_performance.py", label="장기 성과·벤치마크 상세", icon="📊")

with tab_risk:
    try:
        from analyzers.exposure import compute_exposure

        exposure = compute_exposure(allocation["weights_pct"], allocation["cash_pct"]) if allocation else {}
        if exposure.get("available"):
            rc = st.columns(5)
            rc[0].metric("주식 β", exposure["equity_beta"])
            rc[1].metric("총노출", f"{exposure['gross']}x")
            rc[2].metric("듀레이션", f"{exposure['duration_yr']}년")
            rc[3].metric("금 노출", f"{exposure['gold_pct']}%")
            rc[4].metric("추세 노출", f"{exposure['trend_pct']}%")
        else:
            st.info("확인된 증권사 USD 자료가 모이면 위험노출을 표시합니다.")
        st.caption("증권사 USD 조회 비중으로 계산한 위험노출입니다.")
    except Exception as exc:
        st.warning(f"위험노출 조회 실패: {exc}")

with tab_cash:
    render_current_cash(st, broker_view)
    render_page_link("pages/04_trades.py", label="사용 가능 현금·거래·배당 기록", icon="🧾")

with tab_transition:
    st.info("증권사 조회 잔고와 결제·RP 자료가 대사되면 전환에 쓸 금액과 수량을 계산할 수 있습니다.")
    render_page_link("pages/01_strategy_tactics.py", label="전략·전술 열기", icon="🧭")

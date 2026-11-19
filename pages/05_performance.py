"""거래원장 장기 TWR와 일별 스냅샷 위험·수익을 분리한 성과 화면."""

from __future__ import annotations

from datetime import date, timedelta, datetime, timezone

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from analyzers.performance import (
    MIN_DAYS,
    align,
    calculate_trade_twr,
    cumulative,
    load_benchmark_returns,
    load_fleet_returns,
    load_trade_ledger,
    required_price_tickers,
    trade_ledger_coverage,
    weighted_benchmark_curve,
)
from analyzers.performance_periods import common_curve_window, slice_date_range
from ui.performance_period_panel import render_performance_period
from ui.account_startpoint_panel import render_account_startpoint_panel
from config import BENCHMARKS
from strategy_registry import benchmark_primary_tickers
from ui.console_components import inject_console_css, render_page_link


_BENCHMARK_TICKERS = benchmark_primary_tickers()
_BENCHMARK_META = {
    next(iter(item["tickers"])): item
    for item in BENCHMARKS if len(item.get("tickers") or {}) == 1
}


@st.cache_data(ttl=300, show_spinner=False)
def _load_snapshot_performance(scope: str, benchmarks: tuple[str, ...]) -> pd.DataFrame:
    fleet = load_fleet_returns(scope=scope)
    benches = [load_benchmark_returns(ticker) for ticker in benchmarks]
    if fleet.empty:
        return pd.DataFrame()
    return align(fleet, *benches)


@st.cache_data(ttl=3600, show_spinner=False)
def _download_prices(start_date: str, end_date: str, tickers: tuple[str, ...]) -> pd.DataFrame:
    """명시적 버튼 뒤에만 실행되는 조정가격 다운로드."""
    import yfinance as yf

    if not tickers:
        return pd.DataFrame()
    raw = yf.download(
        list(tickers),
        start=start_date,
        end=(date.fromisoformat(end_date) + timedelta(days=1)).isoformat(),
        auto_adjust=True,
        progress=False,
        threads=True,
    )
    if raw.empty:
        return pd.DataFrame()
    close = (
        raw["Close"]
        if isinstance(raw.columns, pd.MultiIndex)
        else raw[["Close"]].rename(columns={"Close": tickers[0]})
    )
    if isinstance(close, pd.Series):
        close = close.to_frame(name=tickers[0])
    close.columns = [str(col).upper() for col in close.columns]
    close = close.sort_index()
    close.attrs.update(provider="YAHOO_FINANCE_YFINANCE", auto_adjust=True,
                       requested_start=start_date, requested_end=end_date, fetched_at=datetime.now(timezone.utc).isoformat())
    return close


def _summary(series: pd.Series) -> dict:
    if series.empty:
        return {"return": None, "vol": None, "mdd": None, "days": 0}
    wealth = (1.0 + series).cumprod()
    drawdown = wealth / wealth.cummax() - 1.0
    return {
        "return": float(wealth.iloc[-1] - 1.0) * 100.0,
        "vol": float(series.std()) * (252 ** 0.5) * 100.0 if len(series) >= MIN_DAYS["volatility"] else None,
        "mdd": float(drawdown.min()) * 100.0 if len(series) >= MIN_DAYS["mdd"] else None,
        "days": len(series),
    }


def _curve_summary(curve: pd.Series) -> dict:
    if curve is None or curve.empty:
        return {"return": None, "vol": None, "mdd": None, "days": 0}
    rebased = curve / float(curve.iloc[0])
    returns = rebased.pct_change().dropna()
    drawdown = rebased / rebased.cummax() - 1.0
    return {
        "return": float(rebased.iloc[-1] - 1.0) * 100.0,
        "vol": float(returns.std()) * (252 ** 0.5) * 100.0 if len(returns) >= MIN_DAYS["volatility"] else None,
        "mdd": float(drawdown.min()) * 100.0 if len(returns) >= MIN_DAYS["mdd"] else None,
        "days": len(returns),
    }


def _render_curve_and_table(curves: dict[str, dict], *, title: str) -> None:
    common = common_curve_window({label: item["curve"] for label, item in curves.items()})
    if len(common) < 2:
        st.info("QQQ 등 선택 대상의 같은 기간 비교는 자료 확인 대기 중입니다.")
        return
    st.caption(f"실제 공통 비교 구간: {common.index.min().date()} ~ {common.index.max().date()} · 시작값 100")
    fig = go.Figure()
    rows = []
    fleet_return = None
    for index, (label, item) in enumerate(curves.items()):
        curve = common[label]
        if curve is None or curve.empty:
            continue
        summary = _curve_summary(curve)
        if index == 0:
            fleet_return = summary["return"]
        fig.add_trace(go.Scatter(
            x=curve.index,
            y=curve / float(curve.iloc[0]) * 100.0,
            mode="lines",
            name=label,
            line={"width": item.get("width", 2), "color": item.get("color"),
                  "dash": "solid" if index == 0 else "dash"},
        ))
        rows.append({
            "대상": label,
            "누적 수익률%": round(summary["return"], 2) if summary["return"] is not None else None,
            "함대 대비 %p": (0.0 if index == 0 else round((summary["return"] or 0) - (fleet_return or 0), 2)),
            "연율 변동성%": round(summary["vol"], 2) if summary["vol"] is not None else None,
            "최대 낙폭%": round(summary["mdd"], 2) if summary["mdd"] is not None else None,
            "수익률 관측일": summary["days"],
            "신뢰도": "기초 관찰" if summary["days"] < 63 else "3개월+" if summary["days"] < 126 else "6개월+",
        })
    if not fig.data:
        st.info("표시할 성과 곡선이 없습니다.")
        return
    fig.update_layout(
        title=title,
        height=470,
        margin={"l": 20, "r": 20, "t": 45, "b": 20},
        yaxis_title="시작값 100",
        legend={"orientation": "h", "y": 1.08},
        hovermode="x unified",
    )
    st.plotly_chart(fig, width="stretch")
    st.dataframe(rows, width="stretch", hide_index=True, column_config={
        "누적 수익률%": st.column_config.NumberColumn(format="%.2f%%"),
        "함대 대비 %p": st.column_config.NumberColumn(format="%+.2f"),
        "연율 변동성%": st.column_config.NumberColumn(format="%.2f%%"),
        "최대 낙폭%": st.column_config.NumberColumn(format="%.2f%%"),
    })


inject_console_css()
st.title("📊 성과")
render_page_link("pages/08_review_journal.py", label="투자 일지·리뷰 열기", icon="📓")
st.caption("장기 거래원장 성과와 최근 일별 스냅샷 위험지표를 서로 다른 근거로 분리해 봅니다.")

with st.expander("계좌 전체 성과 · 계산 근거 점검", expanded=False):
    from platform_api_core import readonly_snapshot
    from analyzers.account_performance_coverage import read_coverage
    from database import DatabaseUnavailable, kst_today
    from decision_snapshot import SnapshotError
    import sqlite3

    today, first = kst_today().isoformat(), None
    try:
        with readonly_snapshot() as evidence_scope:
            first = evidence_scope.connection.execute(
                "SELECT MIN(date) FROM trades WHERE date<=?", (today,)).fetchone()[0]
            account_coverage = read_coverage(evidence_scope.connection, first or today, today)
    except (DatabaseUnavailable, SnapshotError, sqlite3.Error, OSError):
        account_coverage = {"state": "UNAVAILABLE", "limitations": [
            "원장 근거를 조회하지 못했습니다. 계좌 전체 성과는 미검증입니다."]}
    st.caption(f"원장 전체 요청 구간 {first or today} ~ {today} · 현재 표는 자료 재고 점검입니다.")
    st.info("계좌 전체 수익률과 동일 입출금 QQQ 비교는 검증 대기입니다. 아래 참고 성과는 계속 볼 수 있습니다.")
    if account_coverage["state"] == "UNAVAILABLE":
        st.warning("이번 근거 점검을 완료하지 못했습니다. 조회 한도와 자료 상태를 확인해야 합니다.")
    else:
        st.dataframe([
            {"성과 지표": item["label"], "계산 상태": "근거 검증 대기"}
            for item in account_coverage["metrics"]
        ], hide_index=True, width="stretch")
        for item in account_coverage["requirements"]:
            st.markdown(f"**{item['label']}** · {item['detail']}")
        observed = {item["code"]: item["observed"] for item in account_coverage["requirements"]}
        ledger = observed["LEDGER"]
        if ledger:
            st.caption(f"원장 {ledger['rows_through_end']:,}행 · 미분류 {ledger['leg_counts'].get('UNCLASSIFIED', 0):,}행 · "
                       f"분류·수량·가격 기본 점검 이상 {ledger['invalid_trade_rows']:,}행. 원장 누락 여부는 별도 대사 전입니다.")
        st.dataframe([
            {"종목": p["ticker"], "저장 가격": p["stored_rows"], "가격일 확인": p["unique_known_sessions"],
             "요청 기간 가격일 공백": p["missing_window_sessions"], "같은 가격일 중복": p["duplicate_price_dates"],
             "같은 가격일 값 충돌": p["conflicting_price_dates"]}
            for p in observed["PRICES"].get("ticker_coverage", [])
        ], hide_index=True, width="stretch")
    for limitation in account_coverage["limitations"]:
        st.caption(limitation)

tab_long, tab_snapshot, tab_observation = st.tabs([
    "장기 운용 성과 · 거래원장",
    "최근 위험·수익 · 일별 스냅샷",
    "전략 효과 · 관찰",
])

with tab_long:
    trades = load_trade_ledger()
    coverage = trade_ledger_coverage(trades)
    if trades.empty or coverage["start"] is None:
        st.info("장기 성과를 만들 거래원장이 없습니다.")
    else:
        cards = st.columns(4)
        cards[0].metric("거래원장 시작", str(coverage["start"]))
        cards[1].metric("최근 거래", str(coverage["end"]))
        cards[2].metric("원장 전체", f"{coverage['rows']:,}행")
        cards[3].metric("자동현금 제외", f"{coverage['visible_rows']:,}행")
        st.info(
            "거래내역은 2024년부터 남아 있습니다. 이전 59거래일 표시는 거래가 사라진 것이 아니라 "
            "2026-05-08부터 생긴 일별 스냅샷만 사용한 별도 계산이었습니다."
        )

        selected_range = render_performance_period(
            key="long_perf", coverage_start=coverage["start"], anchor=date.today(),
        )
        if selected_range is None:
            st.stop()
        long_start, long_end = selected_range
        # Earlier trades establish starting holdings; later trades must not affect this period.
        period_trades = trades.loc[pd.to_datetime(trades["date"]).dt.date <= long_end]
        benchmark_by_name = {bm["name"]: bm for bm in BENCHMARKS}
        selected_names = st.multiselect(
                "장기 벤치마크 조합",
                options=list(benchmark_by_name),
                default=list(benchmark_by_name),
                format_func=lambda name: benchmark_by_name[name]["label_kr"],
                key="long_perf_benchmarks",
            )
        selected_bms = [benchmark_by_name[name] for name in selected_names]
        asset_tickers = required_price_tickers(period_trades, long_start)
        benchmark_tickers = sorted({
            ticker.upper()
            for bm in selected_bms
            for ticker in (bm.get("tickers") or {})
        })
        download_tickers = tuple(sorted(set(asset_tickers) | set(benchmark_tickers)))
        history_key = (long_start.isoformat(), long_end.isoformat(), download_tickers)
        st.warning(
            "개인정보 안내: 아래 버튼을 누르면 선택 기간의 보유·거래에 필요한 티커 목록과 "
            "시작일·종료일이 Yahoo Finance로 전송됩니다. 동의하지 않으면 누르지 않아도 최근 로컬 "
            "스냅샷 성과는 그대로 사용할 수 있습니다. 조회한 가격은 어드바이저 참고용으로 "
            "이 PC에 보관하며 다음 저장 시 교체합니다. 거래·원가 원장은 변경하지 않습니다."
        )
        if st.button(
            "📥 장기 성과 가격 불러오기·보관",
            key="long_perf_download",
            type="primary",
            help="사용자 클릭 시에만 필요한 티커와 시작일·종료일로 Yahoo Finance 조정가격을 조회합니다.",
        ):
            with st.spinner("거래 종목과 벤치마크의 조정가격을 불러오는 중입니다..."):
                st.session_state["_long_perf_key"] = history_key
                st.session_state["_long_perf_prices"] = _download_prices(*history_key)
                from analyzers.adjusted_price_snapshot import save_snapshot
                try:
                    save_snapshot(st.session_state["_long_perf_prices"], str(long_start))
                    st.success("조정가격을 이 PC의 어드바이저 참고용으로 보관했습니다.")
                except Exception:
                    st.warning("가격 보관에 실패했습니다. 화면 조회와 어드바이저 자료 갱신은 별개이며 이전 보관본은 최신으로 취급하지 마세요.")

        prices = (
            st.session_state.get("_long_perf_prices", pd.DataFrame())
            if st.session_state.get("_long_perf_key") == history_key
            else pd.DataFrame()
        )
        if prices.empty:
            st.info(
                f"선택 구간에는 거래 종목 {len(asset_tickers)}개와 벤치마크 가격이 필요합니다. "
                "페이지를 여는 것만으로 외부 조회하지 않으며 위 버튼을 누를 때만 불러옵니다."
            )
        else:
            prices = slice_date_range(prices, long_start, long_end)
            result = calculate_trade_twr(period_trades, prices, long_start)
            if not result.get("available"):
                missing = result.get("missing_tickers") or []
                st.error(
                    "장기 성과를 신뢰성 있게 만들 수 없습니다."
                    + (" 누락 가격: " + ", ".join(missing) if missing else "")
                )
            else:
                curves = {
                    "크로노스 투자자산 TWR": {
                        "curve": result["curve"], "color": "#315b8a", "width": 3,
                    }
                }
                for bm in selected_bms:
                    needed = [ticker.upper() for ticker, weight in bm["tickers"].items() if weight > 0]
                    complete = all(ticker in prices and prices[ticker].notna().any() for ticker in needed)
                    curve = weighted_benchmark_curve(prices, bm, long_start) if complete else pd.Series(dtype=float)
                    curves[bm["label_kr"]] = {
                        "curve": curve, "color": bm.get("color"), "width": 2,
                    }
                _render_curve_and_table(
                    curves,
                    title=f"거래원장 기반 장기 성과 · 요청 {long_start} ~ {long_end}",
                )
                st.caption(
                    f"거래 {result.get('mapped_trade_count', 0)}건을 미국 거래일에 정렬했습니다. "
                    f"수익률 관측 {result.get('usable_return_days', 0)}일 · "
                    f"가격 불완전으로 건너뛴 날 {result.get('incomplete_price_days', 0)}일. "
                    "TWR은 입출금 효과를 제거하며 미배치 현금·세금·수수료는 포함하지 않습니다. "
                    "휴일 거래일은 다음 미국 거래일로 매핑하고 상장 전 가격 역채움은 하지 않습니다."
                )

with tab_snapshot:
    st.caption(
        "포트폴리오 일별 비중×수익률로 최근 구성의 위험·수익을 봅니다. "
        "장기 거래원장 성과와 목적·시작일이 다릅니다."
    )
    c_scope, c_benchmark = st.columns([2, 3])
    with c_scope:
        scope_label = st.segmented_control(
            "자산 범위",
            options=["전체 자산", "코어만", "위성만"],
            default="전체 자산",
            key="snapshot_perf_scope",
        ) or "전체 자산"
    with c_benchmark:
        snapshot_benchmarks = st.multiselect(
            "로컬 벤치마크",
            options=_BENCHMARK_TICKERS,
            default=_BENCHMARK_TICKERS[:2],
            key="snapshot_perf_benchmarks",
        )
    scope = {"전체 자산": "all", "코어만": "core", "위성만": "satellite"}[scope_label]
    df = _load_snapshot_performance(scope, tuple(snapshot_benchmarks))
    missing_benchmarks = [ticker for ticker in snapshot_benchmarks if ticker not in df]
    if missing_benchmarks:
        st.info("로컬 자료가 없어 비교 대기 중인 벤치마크: " + ", ".join(missing_benchmarks))
    if df.empty or "fleet" not in df:
        st.info(f"{scope_label}의 일별 수익률 데이터가 아직 충분하지 않습니다.")
    else:
        selected_range = render_performance_period(
            key=f"snapshot_perf_{scope}", coverage_start=df.index.min().date(),
            anchor=date.today(),
        )
        if selected_range is None:
            st.stop()
        view = slice_date_range(df, *selected_range)
        st.caption(
            f"{scope_label} 가용 자료: {df.index.min().date()} ~ {df.index.max().date()} · {len(df)}관측"
        )
        if view.empty:
            st.info("선택 기간에 가용 성과 자료가 없습니다.")
        else:
            st.caption(f"실제 관측 구간: {view.index.min().date()} ~ {view.index.max().date()} · {len(view)}관측")
        if selected_range[1] > df.index.max().date():
            st.caption(f"성과는 마지막 관측일 {df.index.max().date()}까지 표시합니다.")

        if not view.empty:
            labels = {"fleet": scope_label}
            labels.update({
                ticker: str(meta.get("label_kr") or ticker)
                for ticker, meta in _BENCHMARK_META.items()
            })
            colors = {"fleet": "#202733"}
            colors.update({
                ticker: str(meta.get("color") or "#6c757d")
                for ticker, meta in _BENCHMARK_META.items()
            })
            cards = st.columns(len(view.columns))
            for col, name in zip(cards, view.columns):
                summary = _summary(view[name].dropna())
                col.metric(
                    labels.get(name, name),
                    f"{summary['return']:+.2f}%" if summary["return"] is not None else "—",
                    f"MDD {summary['mdd']:.1f}%" if summary["mdd"] is not None else None,
                )

            curve = cumulative(view.fillna(0.0), base=100.0)
            fig = go.Figure()
            for name in curve.columns:
                fig.add_trace(go.Scatter(
                    x=curve.index,
                    y=curve[name],
                    mode="lines",
                    name=labels.get(name, name),
                    line={"width": 4 if name == "fleet" else 2, "color": colors.get(name),
                          "dash": "solid" if name == "fleet" else "dash"},
                ))
            fig.update_layout(
                height=460,
                margin={"l": 20, "r": 20, "t": 35, "b": 20},
                yaxis_title="시작값 100",
                legend={"orientation": "h", "y": 1.08},
                hovermode="x unified",
            )
            st.plotly_chart(fig, width="stretch")

            rows = []
            for name in view.columns:
                summary = _summary(view[name].dropna())
                rows.append({
                    "대상": labels.get(name, name),
                    "누적 수익률%": round(summary["return"], 2) if summary["return"] is not None else None,
                    "함대 대비 %p": None,
                    "연율 변동성%": round(summary["vol"], 2) if summary["vol"] is not None else None,
                    "최대 낙폭%": round(summary["mdd"], 2) if summary["mdd"] is not None else None,
                    "관측일": summary["days"],
                    "신뢰도": "기초 관찰" if summary["days"] < 63 else "3개월+" if summary["days"] < 126 else "6개월+",
                })
            fleet_return = next((row["누적 수익률%"] for row in rows if row["대상"] == scope_label), None)
            for row in rows:
                row["함대 대비 %p"] = 0.0 if row["대상"] == scope_label else (
                    round((row["누적 수익률%"] or 0) - (fleet_return or 0), 2)
                )
            st.dataframe(rows, width="stretch", hide_index=True, column_config={
                "누적 수익률%": st.column_config.NumberColumn(format="%.2f%%"),
                "함대 대비 %p": st.column_config.NumberColumn(format="%+.2f"),
                "연율 변동성%": st.column_config.NumberColumn(format="%.2f%%"),
                "최대 낙폭%": st.column_config.NumberColumn(format="%.2f%%"),
            })

with tab_observation:
    st.caption("과거 시스템의 유용한 관찰 기능을 복원했습니다. 표본 관문 전에는 전략 변경·자동 폐기의 근거로 쓰지 않습니다.")
    try:
        from analyzers.execution_ledger import execution_rate_summary
        from analyzers.portfolio_risk_budget import rule_review_readiness
        from analyzers.shadow_portfolio import compute_rule_pnl_summary, load_shadow_curves

        shadow = load_shadow_curves()
        observations = 0 if shadow is None else len(shadow)
        st.metric("그림자 관측", f"{observations}/90일", "심사 전 최소 관찰")
        if shadow is None or shadow.empty or len(shadow) < 2:
            st.info("B0 무개입·B1 밴드 그림자 데이터 축적 대기 중입니다.")
        else:
            shadow_curve = cumulative(shadow.fillna(0.0), base=100.0)
            fig = go.Figure()
            names = {"B0_hold": "B0 · 무개입", "B1_band": "B1 · 밴드만"}
            for name in shadow_curve.columns:
                fig.add_trace(go.Scatter(
                    x=shadow_curve.index, y=shadow_curve[name], name=names.get(name, name),
                    mode="lines", line={"width": 2, "dash": "dot"},
                ))
            fig.update_layout(height=330, margin={"l": 20, "r": 20, "t": 25, "b": 20},
                              yaxis_title="시작값 100", hovermode="x unified",
                              legend={"orientation": "h", "y": 1.12})
            st.plotly_chart(fig, width="stretch")
            st.caption(f"{shadow.index.min()}~{shadow.index.max()} · {observations}관측 · 소급 재구성 없음")

        rule_pnl = compute_rule_pnl_summary()
        readiness = rule_review_readiness(rule_pnl, shadow_observations=observations)
        with st.expander("룰 P&L·재심사 준비도", expanded=False):
            if rule_pnl.get("available"):
                ready_by_id = {row["rule_id"]: row for row in readiness.get("rules") or []}
                st.dataframe([{
                    "룰": row["label"], "에피소드": row["episodes"], "측정 완료": row["measured"],
                    "30일 합 %p": row["sum_pnl_30"] if row["measured"] else None,
                    "90일 합 %p": row["sum_pnl_90"] if row["measured"] else None,
                    "표본": "충족" if row["sample_ok"] else "부족",
                    "재심사": (ready_by_id.get(row["rule_id"]) or {}).get("state", "대기"),
                } for row in rule_pnl["rules"]], width="stretch", hide_index=True)
                st.caption(rule_pnl["caption"] + " · 관문 통과도 자동 유지·폐기 결론은 아닙니다.")
            else:
                st.info("룰 귀속 에피소드 축적 대기 중입니다.")

        with st.expander("룰 발동 대비 실제 집행", expanded=False):
            execution_rows = execution_rate_summary()
            if execution_rows:
                st.dataframe([{
                    "룰": row["label"], "지시 에피소드": row["episodes"],
                    "이행": row["executed"], "미이행 확정": row["lapsed"],
                } for row in execution_rows], width="stretch", hide_index=True)
                st.caption("5영업일 내 같은 방향 거래를 이행으로 보는 정보성 대조이며 수량은 검증하지 않습니다.")
            else:
                st.info("집행 대조 가능한 BUY/SELL 에피소드가 없습니다.")
    except Exception as exc:
        st.warning(f"전략 효과 관찰 데이터를 읽지 못했습니다: {exc}")

from ui.recording_routes import legacy_writes_allowed
if not legacy_writes_allowed():
    from ui.streamlit_recording_panel import render_recording_recovery
    render_recording_recovery(st)
render_account_startpoint_panel(st, enable_storage=not legacy_writes_allowed())
from ui.declared_account_report_panel import render_declared_account_report_panel
render_declared_account_report_panel(st)

"""거래원장 장기 TWR와 일별 스냅샷 위험·수익을 분리한 성과 화면."""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from analyzers.performance import (
    PERIOD_WINDOWS,
    align,
    available_periods,
    calculate_trade_twr,
    cumulative,
    load_benchmark_returns,
    load_fleet_returns,
    load_trade_ledger,
    required_price_tickers,
    slice_period,
    trade_ledger_coverage,
    weighted_benchmark_curve,
)
from config import BENCHMARKS
from ui.console_components import inject_console_css


@st.cache_data(ttl=300, show_spinner=False)
def _load_snapshot_performance(scope: str, benchmarks: tuple[str, ...]) -> pd.DataFrame:
    fleet = load_fleet_returns(scope=scope)
    benches = [load_benchmark_returns(ticker) for ticker in benchmarks]
    if fleet.empty:
        return pd.DataFrame()
    return align(fleet, *benches)


@st.cache_data(ttl=3600, show_spinner=False)
def _download_prices(start_date: str, tickers: tuple[str, ...]) -> pd.DataFrame:
    """명시적 버튼 뒤에만 실행되는 조정가격 다운로드."""
    import yfinance as yf

    if not tickers:
        return pd.DataFrame()
    raw = yf.download(
        list(tickers),
        start=start_date,
        end=(date.today() + timedelta(days=1)).isoformat(),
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
    return close.sort_index()


def _summary(series: pd.Series) -> dict:
    if series.empty:
        return {"return": None, "vol": None, "mdd": None, "days": 0}
    wealth = (1.0 + series).cumprod()
    drawdown = wealth / wealth.cummax() - 1.0
    return {
        "return": float(wealth.iloc[-1] - 1.0) * 100.0,
        "vol": float(series.std()) * (252 ** 0.5) * 100.0,
        "mdd": float(drawdown.min()) * 100.0,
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
        "vol": float(returns.std()) * (252 ** 0.5) * 100.0 if len(returns) > 1 else None,
        "mdd": float(drawdown.min()) * 100.0,
        "days": len(returns),
    }


def _render_curve_and_table(curves: dict[str, dict], *, title: str) -> None:
    fig = go.Figure()
    rows = []
    for label, item in curves.items():
        curve = item["curve"]
        if curve is None or curve.empty:
            continue
        summary = _curve_summary(curve)
        fig.add_trace(go.Scatter(
            x=curve.index,
            y=curve / float(curve.iloc[0]) * 100.0,
            mode="lines",
            name=label,
            line={"width": item.get("width", 2), "color": item.get("color")},
        ))
        rows.append({
            "대상": label,
            "누적 수익률%": summary["return"],
            "연율 변동성%": summary["vol"],
            "최대 낙폭%": summary["mdd"],
            "수익률 관측일": summary["days"],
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
    st.dataframe(rows, width="stretch", hide_index=True)


inject_console_css()
st.title("📊 성과·벤치마크")
st.caption("장기 거래원장 성과와 최근 일별 스냅샷 위험지표를 서로 다른 근거로 분리해 봅니다.")

tab_long, tab_snapshot = st.tabs([
    "장기 운용 성과 · 거래원장",
    "최근 위험·수익 · 일별 스냅샷",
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

        suggested = max(coverage["start"], date(2025, 11, 1))
        c_start, c_bm = st.columns([1, 3])
        with c_start:
            long_start = st.date_input(
                "성과 기준 시작일",
                value=suggested,
                min_value=coverage["start"],
                max_value=coverage["end"],
                key="long_perf_start",
            )
        benchmark_by_name = {bm["name"]: bm for bm in BENCHMARKS}
        with c_bm:
            selected_names = st.multiselect(
                "장기 벤치마크 조합",
                options=list(benchmark_by_name),
                default=list(benchmark_by_name),
                format_func=lambda name: benchmark_by_name[name]["label_kr"],
                key="long_perf_benchmarks",
            )
        st.caption(
            "2025-11-01은 사령관이 말한 시스템화 시점의 임시 기본값입니다. 원장에는 공식 전략 "
            "개시일 필드가 없으므로 정확한 날짜가 확정되면 여기서 바꿔 비교합니다."
        )

        selected_bms = [benchmark_by_name[name] for name in selected_names]
        asset_tickers = required_price_tickers(trades, long_start)
        benchmark_tickers = sorted({
            ticker.upper()
            for bm in selected_bms
            for ticker in (bm.get("tickers") or {})
        })
        download_tickers = tuple(sorted(set(asset_tickers) | set(benchmark_tickers)))
        history_key = (long_start.isoformat(), download_tickers)
        st.warning(
            "개인정보 안내: 아래 버튼을 누르면 선택 기간의 보유·거래에 필요한 티커 목록과 "
            "시작일이 Yahoo Finance로 전송됩니다. 동의하지 않으면 누르지 않아도 최근 로컬 "
            "스냅샷 성과는 그대로 사용할 수 있습니다."
        )
        if st.button(
            "📥 장기 성과 가격 불러오기",
            key="long_perf_download",
            type="primary",
            help="사용자 클릭 시에만 필요한 티커와 시작일로 Yahoo Finance 조정가격을 조회합니다.",
        ):
            with st.spinner("거래 종목과 벤치마크의 조정가격을 불러오는 중입니다..."):
                st.session_state["_long_perf_key"] = history_key
                st.session_state["_long_perf_prices"] = _download_prices(*history_key)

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
            result = calculate_trade_twr(trades, prices, long_start)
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
                    curve = weighted_benchmark_curve(prices, bm, long_start)
                    if not curve.empty:
                        curves[bm["label_kr"]] = {
                            "curve": curve, "color": bm.get("color"), "width": 2,
                        }
                _render_curve_and_table(
                    curves,
                    title=f"거래원장 기반 장기 성과 · {long_start} 이후",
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
            options=["SPY", "QQQ"],
            default=["SPY", "QQQ"],
            key="snapshot_perf_benchmarks",
        )
    scope = {"전체 자산": "all", "코어만": "core", "위성만": "satellite"}[scope_label]
    df = _load_snapshot_performance(scope, tuple(snapshot_benchmarks))
    if df.empty or "fleet" not in df:
        st.info(f"{scope_label}의 일별 수익률 데이터가 아직 충분하지 않습니다.")
    else:
        period_options = available_periods(len(df))
        period = st.segmented_control(
            "기간", options=period_options, default="전체", key=f"snapshot_period_{scope}"
        )
        view = slice_period(df, period or "전체")
        start_date = df.index.min().date()
        end_date = df.index.max().date()
        st.caption(f"{scope_label} 가용 데이터: {start_date}~{end_date} · {len(df)}거래일")
        unavailable = [
            f"{label} {len(df)}/{need}일"
            for label, need in PERIOD_WINDOWS.items()
            if need is not None and len(df) <= need
        ]
        if unavailable:
            st.info(
                "전체와 실제로 다른 구간을 만들 수 없는 선택은 숨겼습니다: "
                + " · ".join(unavailable)
            )

        labels = {"fleet": scope_label, "SPY": "SPY", "QQQ": "QQQ"}
        colors = {"fleet": "#315b8a", "SPY": "#1f9d68", "QQQ": "#8a61a8"}
        cards = st.columns(len(view.columns))
        for col, name in zip(cards, view.columns):
            summary = _summary(view[name].dropna())
            col.metric(
                labels.get(name, name),
                f"{summary['return']:+.1f}%" if summary["return"] is not None else "—",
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
                line={"width": 3 if name == "fleet" else 2, "color": colors.get(name)},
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
                "누적 수익률%": summary["return"],
                "연율 변동성%": summary["vol"],
                "최대 낙폭%": summary["mdd"],
                "관측일": summary["days"],
            })
        st.dataframe(rows, width="stretch", hide_index=True)

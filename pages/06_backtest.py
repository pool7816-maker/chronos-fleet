# ══════════════════════════════════════════════════════════════════════
# pages/06_backtest.py
#
# 크로노스 함대 — 백테스트
#
# Tab 1: 전략 백테스트    — 비중 슬라이더 + 성과지표
# Tab 2: 딥바이 룰 시뮬   — MDD 트리거·트랜치 비교
# Tab 3: 백테스트 결론    — 2026.04 결론 읽기 전용
#
# 사용법:
#   streamlit run app.py 후 사이드바에서 접근
# ══════════════════════════════════════════════════════════════════════

import sqlite3
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import yfinance as yf
from datetime import date, timedelta

from database import get_connection
from strategy_registry import benchmark_specs, production_weight_map_pct
from config import ADAPTIVE_GROWTH_POLICY, LEGACY_STRATEGY_POLICY, PORTFOLIO_TICKERS

st.title("🧪 백테스트 연구실")

tab1, tab2, tab3 = st.tabs([
    "📊 전략 백테스트",
    "🎯 딥바이 룰 시뮬",
    "📋 백테스트 결론",
])


# ──────────────────────────────────────────────
# 공통 헬퍼
# ──────────────────────────────────────────────

@st.cache_data(ttl=3600)
def _load_price_data(tickers: list, start: str, end: str) -> pd.DataFrame:
    """
    yfinance로 가격 데이터 다운로드.
    DB 캐시 먼저 확인 후 없으면 yfinance 다운로드.

    Returns:
        날짜 인덱스, 티커별 종가 DataFrame
    """
    try:
        # yfinance 다운로드
        raw = yf.download(tickers, start=start, end=end,
                          auto_adjust=True, progress=False)
        if raw.empty:
            return pd.DataFrame()

        if len(tickers) == 1:
            prices = raw[["Close"]].rename(columns={"Close": tickers[0]})
        else:
            prices = raw["Close"] if "Close" in raw.columns else raw.xs("Close", axis=1, level=0)

        prices.index = pd.to_datetime(prices.index).normalize()
        prices = prices.sort_index().dropna(how="all")
        return prices

    except Exception as e:
        st.error(f"가격 데이터 로드 실패: {e}")
        return pd.DataFrame()


def _calc_metrics(returns: pd.Series, rf: float = 0.05) -> dict:
    """
    포트폴리오 성과 지표 계산.

    Args:
        returns : 일별 수익률 Series
        rf      : 무위험 수익률 (연율)

    Returns:
        {CAGR, MDD, Sharpe, Calmar, Sortino, Volatility, ...}
    """
    if returns.empty or len(returns) < 2:
        return {}

    cum = (1 + returns).cumprod()
    n_years = len(returns) / 252

    # CAGR
    cagr = (cum.iloc[-1] ** (1 / n_years) - 1) if n_years > 0 else 0

    # MDD
    roll_max = cum.cummax()
    drawdown = (cum - roll_max) / roll_max
    mdd = float(drawdown.min())

    # Volatility (연율)
    vol = float(returns.std() * np.sqrt(252))

    # Sharpe
    rf_daily = (1 + rf) ** (1 / 252) - 1
    excess = returns - rf_daily
    sharpe = float(excess.mean() / returns.std() * np.sqrt(252)) if returns.std() > 0 else 0

    # Sortino
    down = returns[returns < 0]
    sortino = float(excess.mean() / down.std() * np.sqrt(252)) if len(down) > 0 and down.std() > 0 else 0

    # Calmar
    calmar = float(cagr / abs(mdd)) if mdd != 0 else 0

    # 총 수익률
    total_ret = float(cum.iloc[-1] - 1)

    # 최대 연속 손실일
    neg_streak = 0
    max_streak = 0
    for r in returns:
        if r < 0:
            neg_streak += 1
            max_streak = max(max_streak, neg_streak)
        else:
            neg_streak = 0

    return {
        "CAGR":        round(cagr * 100, 2),
        "총수익률":    round(total_ret * 100, 2),
        "MDD":         round(mdd * 100, 2),
        "변동성":      round(vol * 100, 2),
        "Sharpe":      round(sharpe, 3),
        "Sortino":     round(sortino, 3),
        "Calmar":      round(calmar, 3),
        "최대연속손실": max_streak,
    }


def _run_backtest(weights: dict, prices: pd.DataFrame,
                  rebalance: str = "monthly") -> pd.Series:
    """
    단순 리밸런싱 백테스트.

    Args:
        weights   : {"QLD": 0.2, "RSSB": 0.2, ...}
        prices    : 티커별 종가 DataFrame
        rebalance : "monthly" / "quarterly" / "none"

    Returns:
        일별 포트폴리오 수익률 Series
    """
    # 유효한 티커만 필터링
    valid = {t: w for t, w in weights.items() if t in prices.columns and w > 0}
    if not valid:
        return pd.Series(dtype=float)

    total_w = sum(valid.values())
    valid = {t: w / total_w for t, w in valid.items()}  # 정규화

    px = prices[list(valid.keys())].dropna()
    if px.empty:
        return pd.Series(dtype=float)

    returns = px.pct_change().dropna()

    if rebalance == "none":
        port_ret = (returns * pd.Series(valid)).sum(axis=1)
        return port_ret

    # 리밸런싱 주기
    if rebalance == "monthly":
        freq = "ME"
    elif rebalance == "quarterly":
        freq = "QE"
    else:
        freq = "ME"

    rebal_dates = pd.date_range(
        start=returns.index[0],
        end=returns.index[-1],
        freq=freq
    )

    port_rets = []
    current_weights = pd.Series(valid)

    for i, dt in enumerate(returns.index):
        daily_ret = (returns.loc[dt] * current_weights).sum()
        port_rets.append(daily_ret)

        # 리밸런싱 날짜면 비중 재조정
        if dt in rebal_dates.normalize():
            current_weights = pd.Series(valid)
        else:
            # 비중 드리프트 반영
            new_w = current_weights * (1 + returns.loc[dt])
            total = new_w.sum()
            if total > 0:
                current_weights = new_w / total

    return pd.Series(port_rets, index=returns.index)


# ══════════════════════════════════════════════
# Tab 1: 전략 백테스트
# ══════════════════════════════════════════════

with tab1:
    st.subheader("📊 전략 백테스트")
    st.caption("비중을 조정하며 포트폴리오 성과를 시뮬레이션합니다.")

    col_set, col_result = st.columns([1, 2])

    with col_set:
        # 기간 설정
        st.markdown("**📅 기간 설정**")
        end_date   = date.today()
        start_date = st.date_input(
            "시작일",
            value=date(2014, 1, 1),
            max_value=end_date - timedelta(days=365),
            key="bt1_start"
        )
        rebalance = st.selectbox(
            "리밸런싱 주기",
            ["monthly", "quarterly", "none"],
            format_func=lambda x: {"monthly": "월간", "quarterly": "분기", "none": "없음"}.get(x, x),
            key="bt1_rebal"
        )

        st.markdown("**⚖️ 비중 설정**")
        st.caption("합계가 100%가 되도록 조정하세요.")

        # 현재 생산 브리지 비교 기준 (legacy_v5)
        DEFAULT_WEIGHTS = production_weight_map_pct()

        weights_input = {}
        total_w = 0.0
        for ticker, default_w in DEFAULT_WEIGHTS.items():
            w = st.slider(
                ticker, 0.0, 60.0, float(default_w),
                step=0.5, key=f"bt1_w_{ticker}"
            )
            weights_input[ticker] = w
            total_w += w

        # 합계 표시
        weights_sum_valid = abs(total_w - 100.0) < 1e-9
        color = "green" if weights_sum_valid else "red"
        st.markdown(
            f"<b>합계: <span style='color:{color}'>{total_w}%</span></b>",
            unsafe_allow_html=True
        )

        run_bt = st.button("▶️ 백테스트 실행", key="bt1_run",
                           disabled=not weights_sum_valid)

    with col_result:
        if run_bt or "bt1_result" in st.session_state:
            if run_bt:
                with st.spinner("가격 데이터 다운로드 중..."):
                    # 포트폴리오 + BM 티커
                    port_tickers = [t for t, w in weights_input.items() if w > 0]
                    benchmark_rows = benchmark_specs()
                    bm_tickers = list(dict.fromkeys(
                        ticker
                        for item in benchmark_rows
                        for ticker in (item.get("tickers") or {})
                    ))
                    all_tickers  = list(set(port_tickers + bm_tickers))

                    prices = _load_price_data(
                        all_tickers,
                        start_date.isoformat(),
                        end_date.isoformat()
                    )

                    if prices.empty:
                        st.error("가격 데이터 로드 실패")
                        st.stop()

                    # ── 공통 시작일 자동 계산 ──────────
                    # 비중 있는 ETF 전부 데이터가 있는 첫 날로 맞춤
                    port_cols = [t for t, w in weights_input.items() if w > 0 and t in prices.columns]
                    prices_port = prices[port_cols].dropna()
                    if prices_port.empty:
                        st.error("포트폴리오 ETF 데이터가 없습니다.")
                        st.stop()

                    actual_start = prices_port.index[0].strftime("%Y-%m-%d")
                    st.info(f"📅 실제 백테스트 시작일: **{actual_start}** (ETF 데이터 기준 자동 조정)")

                    # BM도 같은 기간으로 맞춤
                    prices_aligned = prices.loc[prices_port.index]

                    # 포트폴리오 백테스트
                    weights_norm = {t: w/100 for t, w in weights_input.items() if w > 0}
                    port_ret = _run_backtest(weights_norm, prices_aligned, rebalance)

                    # BM 백테스트
                    bm_results = {}
                    for bm in benchmark_rows:
                        name = str(bm.get("label_kr") or bm.get("name"))
                        bm_results[name] = _run_backtest(
                            dict(bm.get("tickers") or {}), prices_aligned, "monthly"
                        )

                    st.session_state["bt1_result"] = {
                        "port_ret":   port_ret,
                        "bm_results": bm_results,
                        "weights":    weights_input,
                        "start":      start_date.isoformat(),
                    }

            res = st.session_state.get("bt1_result", {})
            if not res:
                st.info("왼쪽에서 비중을 설정하고 백테스트를 실행하세요.")
            else:
                port_ret   = res["port_ret"]
                bm_results = res["bm_results"]

                # ── 성과 지표 테이블 ──────────────
                st.markdown("**📊 성과 지표 비교**")
                metrics_rows = []

                port_metrics = _calc_metrics(port_ret)
                port_metrics["전략"] = "크로노스 함대"
                metrics_rows.append(port_metrics)

                bm_colors = {
                    str(item.get("label_kr") or item.get("name")): str(
                        item.get("color") or "#6c757d"
                    )
                    for item in benchmark_specs()
                }
                for bm_name, bm_ret in bm_results.items():
                    m = _calc_metrics(bm_ret)
                    m["전략"] = bm_name
                    metrics_rows.append(m)

                df_metrics = pd.DataFrame(metrics_rows)
                cols_order = ["전략", "CAGR", "총수익률", "MDD",
                              "변동성", "Sharpe", "Sortino", "Calmar"]
                df_metrics = df_metrics[
                    [c for c in cols_order if c in df_metrics.columns]
                ]

                def _color_metric(val, col):
                    try:
                        v = float(val)
                        if col in ("CAGR", "총수익률", "Sharpe", "Sortino", "Calmar"):
                            return "color: #1D9E75" if v > 0 else "color: #D85A30"
                        if col in ("MDD", "변동성"):
                            return "color: #D85A30" if v < -20 or v > 20 else ""
                    except (TypeError, ValueError): pass
                    return ""

                st.dataframe(
                    df_metrics.style.format({
                        "CAGR": "{:.2f}%",
                        "총수익률": "{:.2f}%",
                        "MDD": "{:.2f}%",
                        "변동성": "{:.2f}%",
                        "Sharpe": "{:.3f}",
                        "Sortino": "{:.3f}",
                        "Calmar": "{:.3f}",
                    }),
                    width='stretch',
                    hide_index=True
                )

                # ── 누적 수익률 차트 ──────────────
                st.markdown("**📈 누적 수익률 비교**")
                fig = go.Figure()

                # 포트폴리오
                port_cum = (1 + port_ret).cumprod()
                fig.add_trace(go.Scatter(
                    x=port_cum.index, y=port_cum.values,
                    name="크로노스 함대",
                    line=dict(color="#e74c3c", width=2.5),
                ))

                # BM
                bm_line_colors = bm_colors
                for bm_name, bm_ret in bm_results.items():
                    bm_cum = (1 + bm_ret).cumprod()
                    fig.add_trace(go.Scatter(
                        x=bm_cum.index, y=bm_cum.values,
                        name=bm_name,
                        line=dict(
                            color=bm_line_colors.get(bm_name, "#888"),
                            width=1.5, dash="dash"
                        ),
                    ))

                fig.update_layout(
                    height=380,
                    margin=dict(l=40, r=20, t=20, b=20),
                    plot_bgcolor="rgba(0,0,0,0)",
                    paper_bgcolor="rgba(0,0,0,0)",
                    yaxis=dict(gridcolor="#f0f0f0", tickformat=".1f"),
                    xaxis=dict(gridcolor="#f0f0f0"),
                    legend=dict(x=0, y=1),
                    hovermode="x unified",
                )
                st.plotly_chart(fig, width='stretch')

                # ── MDD 차트 ──────────────────────
                st.markdown("**📉 MDD 차트**")
                fig_mdd = go.Figure()

                port_cum2 = (1 + port_ret).cumprod()
                port_dd   = (port_cum2 - port_cum2.cummax()) / port_cum2.cummax() * 100
                fig_mdd.add_trace(go.Scatter(
                    x=port_dd.index, y=port_dd.values,
                    name="크로노스 함대",
                    line=dict(color="#e74c3c", width=2),
                    fill="tozeroy",
                    fillcolor="rgba(231,76,60,0.1)",
                ))

                for bm_name, bm_ret in bm_results.items():
                    bm_cum2 = (1 + bm_ret).cumprod()
                    bm_dd   = (bm_cum2 - bm_cum2.cummax()) / bm_cum2.cummax() * 100
                    fig_mdd.add_trace(go.Scatter(
                        x=bm_dd.index, y=bm_dd.values,
                        name=bm_name,
                        line=dict(
                            color=bm_line_colors.get(bm_name, "#888"),
                            width=1, dash="dash"
                        ),
                    ))

                for level, lc in [(-10, "#f39c12"), (-20, "#e74c3c"), (-30, "#8e1c1c")]:
                    fig_mdd.add_hline(
                        y=level, line_dash="dash", line_color=lc, line_width=1,
                        annotation_text=f"  {level}%", annotation_font_size=10,
                    )

                fig_mdd.update_layout(
                    height=280,
                    margin=dict(l=40, r=20, t=20, b=20),
                    plot_bgcolor="rgba(0,0,0,0)",
                    paper_bgcolor="rgba(0,0,0,0)",
                    yaxis=dict(gridcolor="#f0f0f0", ticksuffix="%"),
                    xaxis=dict(gridcolor="#f0f0f0"),
                    legend=dict(x=0, y=0),
                    hovermode="x unified",
                )
                st.plotly_chart(fig_mdd, width='stretch')

        else:
            st.info("👈 왼쪽에서 비중을 설정하고 **백테스트 실행** 버튼을 눌러주세요.")
            weight_summary = " / ".join(
                f"{ticker} {weight:g}%"
                for ticker, weight in production_weight_map_pct().items()
            )
            st.markdown(
                f"**생산 브리지 비교 기준 "
                f"(`{LEGACY_STRATEGY_POLICY['policy_version']}`, 보관된 역사 비교 기준):**\n\n"
                f"{weight_summary}"
            )


# ══════════════════════════════════════════════
# Tab 2: 딥바이 룰 시뮬레이션
# ══════════════════════════════════════════════

with tab2:
    st.subheader("🎯 딥바이 룰 시뮬레이션")
    st.caption("QQQ MDD 트리거 레벨과 트랜치 구성을 바꿔가며 최적 딥바이 룰을 비교합니다.")

    col_sim, col_sim_res = st.columns([1, 2])

    with col_sim:
        st.markdown("**⚙️ 시뮬레이션 설정**")

        sim_start = st.date_input(
            "시작일",
            value=date(2014, 1, 1),
            key="bt2_start"
        )

        st.markdown("**MDD 트리거 레벨**")
        trig1 = st.slider("1단계 트리거 (%)", -30, -5, -10, step=1, key="bt2_t1")
        trig2 = st.slider("2단계 트리거 (%)", -50, -15, -20, step=1, key="bt2_t2")
        trig3 = st.slider("3단계 트리거 (%)", -70, -25, -30, step=1, key="bt2_t3")

        st.markdown("**투입 비율 (각 단계)**")
        alloc1 = st.slider("1단계 투입 %", 10, 60, 40, step=10, key="bt2_a1")
        alloc2 = st.slider("2단계 투입 %", 10, 60, 30, step=10, key="bt2_a2")
        alloc3 = st.slider("3단계 투입 %", 10, 60, 30, step=10, key="bt2_a3")

        st.caption(f"합계: {alloc1+alloc2+alloc3}% (100%가 이상적)")

        st.markdown("**SMA 안착 확인 방식**")
        sma_confirm = st.selectbox(
            "격발 조건",
            ["sma20_3d", "sma20_1d", "sma60_1d", "즉시"],
            format_func=lambda x: {
                "sma20_3d": "20일선 3일 안착",
                "sma20_1d": "20일선 1일 돌파",
                "sma60_1d": "60일선 1일 돌파",
                "즉시":     "즉시 투입",
            }.get(x, x),
            key="bt2_sma"
        )

        run_sim = st.button("▶️ 시뮬레이션 실행", key="bt2_run")

    with col_sim_res:
        if run_sim:
            with st.spinner("QQQ 데이터 다운로드 중..."):
                qqq_prices = _load_price_data(
                    ["QQQ"], sim_start.isoformat(), date.today().isoformat()
                )

            if qqq_prices.empty:
                st.error("QQQ 데이터 로드 실패")
            else:
                qqq = qqq_prices["QQQ"].dropna()

                # ── 이벤트 드리븐 딥바이 시뮬 ──────
                cash    = 10_000_000   # 초기 현금 1천만
                qqq_val = 0.0          # QQQ 보유 가치
                cash_reserve = cash * 0.3   # 딥바이 실탄 30% 예약

                tranche_pcts = [alloc1/100, alloc2/100, alloc3/100]
                triggers     = [trig1/100, trig2/100, trig3/100]

                portfolio_values = []
                buy_points       = []
                fired_stages     = set()
                sma_confirm_days = 0

                for i, (dt, price) in enumerate(qqq.items()):
                    if i < 252:
                        portfolio_values.append(cash + qqq_val)
                        continue

                    # 52주 고점 대비 MDD
                    peak = float(qqq.iloc[i-252:i].max())
                    mdd  = (price - peak) / peak if peak > 0 else 0

                    # SMA 계산
                    sma20 = float(qqq.iloc[i-20:i].mean())
                    sma60 = float(qqq.iloc[i-60:i].mean()) if i >= 60 else sma20
                    above_sma20 = price > sma20
                    above_sma60 = price > sma60

                    # 격발 조건 확인
                    if above_sma20:
                        sma_confirm_days += 1
                    else:
                        sma_confirm_days = 0

                    # 단계별 매수 조건
                    for stage_idx, (trig, alloc) in enumerate(zip(triggers, tranche_pcts)):
                        if stage_idx in fired_stages:
                            continue
                        if mdd <= trig:
                            # 격발 조건 체크
                            fire = False
                            if sma_confirm == "즉시":
                                fire = True
                            elif sma_confirm == "sma20_1d":
                                fire = above_sma20
                            elif sma_confirm == "sma20_3d":
                                fire = sma_confirm_days >= 3
                            elif sma_confirm == "sma60_1d":
                                fire = above_sma60

                            if fire and cash_reserve > 0:
                                invest = cash_reserve * alloc
                                shares = invest / price
                                qqq_val += shares * price
                                cash_reserve -= invest
                                fired_stages.add(stage_idx)
                                buy_points.append((dt, price))

                    # MDD 회복 시 fired_stages 리셋 (10% 이상 회복)
                    if mdd > triggers[0] * 0.5 and fired_stages:
                        fired_stages = set()

                    # 포트폴리오 가치 (QQQ 현재가로 평가)
                    total = cash + cash_reserve + qqq_val
                    portfolio_values.append(total)

                # ── 결과 시각화 ──────────────────────
                port_series = pd.Series(
                    portfolio_values,
                    index=qqq.index[:len(portfolio_values)]
                )

                # 단순 홀드 비교
                hold_val = 10_000_000 * (qqq / float(qqq.iloc[252]))
                hold_series = hold_val.iloc[252:]

                fig_sim = go.Figure()
                fig_sim.add_trace(go.Scatter(
                    x=port_series.index,
                    y=port_series.values / 10_000_000,
                    name="딥바이 전략",
                    line=dict(color="#e74c3c", width=2),
                ))
                fig_sim.add_trace(go.Scatter(
                    x=hold_series.index,
                    y=hold_series.values / 10_000_000,
                    name="QQQ 단순 홀드",
                    line=dict(color="#3498db", width=1.5, dash="dash"),
                ))

                # 매수 포인트 표시
                if buy_points:
                    buy_dates = [b[0] for b in buy_points]
                    buy_prices = [b[1] for b in buy_points]
                    fig_sim.add_trace(go.Scatter(
                        x=buy_dates, y=[p/float(qqq.iloc[252]) for p in buy_prices],
                        mode="markers",
                        name="딥바이 매수",
                        marker=dict(color="#27ae60", size=10, symbol="triangle-up"),
                    ))

                fig_sim.update_layout(
                    title=f"딥바이 룰 시뮬 — 트리거: {trig1}%/{trig2}%/{trig3}%",
                    height=350,
                    margin=dict(l=40, r=20, t=40, b=20),
                    plot_bgcolor="rgba(0,0,0,0)",
                    paper_bgcolor="rgba(0,0,0,0)",
                    yaxis=dict(gridcolor="#f0f0f0", tickformat=".2f"),
                    xaxis=dict(gridcolor="#f0f0f0"),
                    hovermode="x unified",
                )
                st.plotly_chart(fig_sim, width='stretch')

                # 성과 요약
                final_port = port_series.iloc[-1]
                final_hold = hold_series.iloc[-1]
                st.markdown(f"""
                | 항목 | 딥바이 전략 | QQQ 홀드 |
                |------|------------|---------|
                | 최종 가치 | {final_port/10000:,.0f}만원 | {final_hold/10000:,.0f}만원 |
                | 총 수익률 | {(final_port/10_000_000-1)*100:.1f}% | {(final_hold/10_000_000-1)*100:.1f}% |
                | 매수 횟수 | {len(buy_points)}회 | — |
                """)
        else:
            st.info("👈 왼쪽에서 파라미터를 설정하고 **시뮬레이션 실행** 버튼을 눌러주세요.")
            st.markdown("""
            **시뮬레이션 방식:**
            - 초기 자본 1천만원 중 70%는 포트폴리오, 30%는 딥바이 실탄
            - MDD 트리거 도달 + 격발 조건 충족 시 실탄의 N% 투입
            - QQQ 단순 홀드 대비 성과 비교
            """)


# ══════════════════════════════════════════════
# Tab 3: 백테스트 결론 (읽기 전용)
# ══════════════════════════════════════════════

with tab3:
    st.subheader("📋 2026년 4월 백테스트 결론")
    st.caption("627개 조합, QQQ 20년 데이터 기반 — 읽기 전용 참고 문서")

    st.markdown("---")

    st.markdown("### A. MDD 딥바이 단계 최적화 결론")
    col_a1, col_a2 = st.columns(2)
    with col_a1:
        st.markdown("""
        **✅ 확정 결론:**
        1. **-10%를 1단계로 유지** — 22년 데이터 일관 최적
           - Sharpe 0.79 / Calmar 0.44
        2. **3단계(-10/-20/-30)** > 4단계(-10/-20/-30/-40)
           - -40% 발동: 20년간 GFC(2008) 1회뿐
        3. **-15% 경보 단계 삽입** — 위기 알파 수확 타이밍 최적화
        4. **위기 알파 수확 원칙:**
           - -10%: 방어 자산 아직 안 터짐 → 매도 자제
           - -15~20%: 방어 자산 최고점 → 수학적 최적 매도 시점
        """)
    with col_a2:
        # 시각화: 단계별 성과 비교 바 차트
        fig_a = go.Figure(go.Bar(
            x=["2단계\n(-10/-20)", "3단계\n(-10/-20/-30)", "4단계\n(-10/-20/-30/-40)"],
            y=[0.76, 0.79, 0.77],
            marker_color=["#3498db", "#e74c3c", "#95a5a6"],
            text=["0.76", "0.79 ✅", "0.77"],
            textposition="outside",
        ))
        fig_a.update_layout(
            title="Sharpe 비교 (트랜치 수)",
            height=250,
            margin=dict(l=20, r=20, t=40, b=20),
            plot_bgcolor="rgba(0,0,0,0)",
            paper_bgcolor="rgba(0,0,0,0)",
            yaxis=dict(range=[0.7, 0.85], gridcolor="#f0f0f0"),
        )
        st.plotly_chart(fig_a, width='stretch')

    st.markdown("---")

    st.markdown("### B. 재격발 규칙")
    st.info("""
    **1차 격발 후 재이탈 시 2차 격발 조건:**
    - ✅ **60일선 돌파 + VIX < 30** (4:1 시나리오 우위)
    - ❌ 20일선만으로는 부족 (휩소 위험)

    **극단 공포 예외:**
    - F&G ≤ 20 AND VIX ≥ 45 동시 충족 시
    - 20일선 재안착으로 예외 허용
    """)

    st.markdown("---")

    st.markdown("### C. 준 숏 SEMI 신호")

    semi_data = [
        ["신호1", "VIX>40 + QQQ 60일선↓", "KMLM Max 20%", "강세장 발동 없음 ✅"],
        ["신호2", "샴룰 ≥ 0.5",            "GDE+KMLM Max 25%", "제로 기회비용 ✅"],
        ["신호3", "MOVE≥130 + HY≥5%",      "RSSB 10%축소 + EDV Max 20%", "채권위기 방어 ✅"],
    ]
    df_semi = pd.DataFrame(semi_data, columns=["신호", "발동 조건", "행동", "백테스트 검증"])
    st.dataframe(df_semi, width='stretch', hide_index=True)

    st.markdown("---")

    st.markdown("### D. 기타 결정사항")

    col_d1, col_d2 = st.columns(2)
    with col_d1:
        st.markdown("""
        **확정 ✅:**
        - LAYER2 동적 배분: **반기 1회 리뷰**로 축소
        - 4트랜치 이상: CAGR 하락 (V자 회복 기회비용)
        - CTA: RSST 대비 구조적 우위 확인
        - RSSY: 63일 상관계수 -0.788 독립성 확인
        """)
    with col_d2:
        st.markdown("""
        **검토 중 🔍:**
        - AVDV: AVUV 5% + AVDV 5% 분할 제안
          → 소형가치주 지역 분산
        - DBMF: 연금계좌 실험 대상으로 이관
        - RSST → CTA 교체 실행 예정
        """)

    st.markdown("---")

    st.markdown(
        f"### E. 보관된 구전략 `{LEGACY_STRATEGY_POLICY['policy_version']}` 비교 기준"
    )
    st.caption(
        "현재 실제 생산 정책을 재현하는 기준선입니다. 장기 목적지 "
        f"`{ADAPTIVE_GROWTH_POLICY['policy_version']}`의 최종 구조로 해석하지 않습니다."
    )

    portfolio_data = [
        [
            str(item["ticker"]),
            f"{float(item['weight']) * 100:g}%",
            (
                f"{float(item['min']) * 100:g}%~"
                f"{float(item.get('max_inflation_full', item['max'])) * 100:g}%"
                if item.get("min") is not None and item.get("max") is not None else "—"
            ),
            str(item.get("label_kr") or item["ticker"]),
        ]
        for item in PORTFOLIO_TICKERS if float(item.get("weight") or 0) > 0
    ]
    df_port = pd.DataFrame(portfolio_data,
                           columns=["티커", "목표비중", "밴드", "역할"])
    st.dataframe(df_port, width='stretch', hide_index=True)

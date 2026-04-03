# ══════════════════════════════════════════════════════════════════════
# pages/05_comparison.py
#
# 크로노스 함대 — 포트폴리오 현황 + BM 비교
# 현재 비중 vs 목표 비중 / 실제 납입 기준 SPY·QQQ·60/40 비교
#
# 사용법:
#   streamlit run app.py 후 사이드바에서 접근
# ══════════════════════════════════════════════════════════════════════

import streamlit as st
import sqlite3
import pandas as pd
import plotly.graph_objects as go
from datetime import date
from database import get_connection
from config import DB_PATH, PORTFOLIO_TICKERS, BENCHMARKS

st.title("📊 포트폴리오 현황 + BM 비교")

# ══════════════════════════════════════════════
# ① 현재 비중 vs 목표 비중
# ══════════════════════════════════════════════

st.subheader("⚖️ 현재 비중 vs 목표 비중")

target_map = {p["ticker"]: p["weight"] * 100
              for p in PORTFOLIO_TICKERS if p["weight"] > 0}

try:
    con = get_connection()

    # 최신 보유 비중
    cur = con.execute("""
        SELECT ticker, weight_pct FROM portfolio_holdings
        WHERE date = (SELECT MAX(date) FROM portfolio_holdings)
    """)
    holdings = {r[0]: r[1] for r in cur.fetchall()}

    # 최신 ETF 가격
    cur2 = con.execute("""
        SELECT ticker, price, ret_1m, ret_3m, ret_6m, mdd_52w
        FROM portfolio_etf
        WHERE date = (SELECT MAX(date) FROM portfolio_etf)
    """)
    etf_data = {r[0]: r for r in cur2.fetchall()}
    con.close()

    if holdings:
        rows = []
        for ticker, target in target_map.items():
            current = holdings.get(ticker, 0.0)
            diff    = current - target
            etf     = etf_data.get(ticker, {})

            rows.append({
                "티커":    ticker,
                "현재비중": f"{current:.1f}%",
                "목표비중": f"{target:.0f}%",
                "차이":    f"{diff:+.1f}%",
                "1M":     f"{etf[2]:.1f}%" if etf and etf[2] is not None else "N/A",
                "3M":     f"{etf[3]:.1f}%" if etf and etf[3] is not None else "N/A",
                "6M":     f"{etf[4]:.1f}%" if etf and etf[4] is not None else "N/A",
                "52W MDD": f"{etf[5]:.1f}%" if etf and etf[5] is not None else "N/A",
            })

        df = pd.DataFrame(rows)

        def _color_diff(val):
            if "+" in str(val):
                try:
                    v = float(str(val).replace("%","").replace("+",""))
                    if v > 5:  return "color: #D85A30; font-weight:500"
                    if v > 0:  return "color: #BA7517"
                except: pass
            elif "-" in str(val):
                try:
                    v = float(str(val).replace("%",""))
                    if v < -5: return "color: #D85A30; font-weight:500"
                    if v < 0:  return "color: #1D9E75"
                except: pass
            return ""

        def _color_ret(val):
            if "%" not in str(val): return ""
            try:
                v = float(str(val).replace("%",""))
                if v > 0: return "color: #1D9E75; font-weight:500"
                if v < 0: return "color: #D85A30; font-weight:500"
            except: pass
            return ""

        styled = (
            df.style
            .map(_color_diff, subset=["차이"])
            .map(_color_ret,  subset=["1M","3M","6M","52W MDD"])
            .set_properties(**{"text-align": "center"})
        )
        st.dataframe(styled, use_container_width=True, hide_index=True)

        # 비중 차이 바 차트
        tickers = [r["티커"] for r in rows]
        diffs   = [float(r["차이"].replace("%","").replace("+","")) for r in rows]
        colors  = ["#D85A30" if abs(d) > 5 else "#BA7517" if d > 0 else "#1D9E75"
                   for d in diffs]

        fig = go.Figure(go.Bar(
            x=tickers, y=diffs,
            marker_color=colors,
            text=[f"{d:+.1f}%" for d in diffs],
            textposition="outside"
        ))
        fig.add_hline(y=5,  line_dash="dash", line_color="#D85A30",
                      annotation_text="+5% 밴드")
        fig.add_hline(y=-5, line_dash="dash", line_color="#D85A30",
                      annotation_text="-5% 밴드")
        fig.update_layout(
            title="현재 비중 - 목표 비중 (±5% 밴드)",
            yaxis_title="차이(%)",
            height=350,
            plot_bgcolor="rgba(0,0,0,0)",
            paper_bgcolor="rgba(0,0,0,0)",
        )
        st.plotly_chart(fig, use_container_width=True)

    else:
        st.info("보유 비중 데이터가 없습니다. 04_trades에서 매매를 입력하거나 02_manual_input에서 비중을 입력해주세요.")

except Exception as e:
    st.error(f"비중 데이터 로드 실패: {e}")

st.markdown("---")

# ══════════════════════════════════════════════
# ② 실제 납입 기준 BM 비교
# ══════════════════════════════════════════════

st.subheader("📈 실제 납입 기준 BM 비교")
st.caption("매매 달력에 입력한 납입일·납입금액과 동일한 조건으로 BM을 샀을 때의 결과")

try:
    con = get_connection()
    cur = con.execute("""
        SELECT date, ticker, action, quantity, price, amount_krw
        FROM trades ORDER BY date ASC
    """)
    trades = cur.fetchall()
    con.close()

    if not trades:
        st.info("매매 기록이 없습니다. 04_trades에서 매매를 입력해주세요.")
    else:
        import yfinance as yf
        import numpy as np

        # 납입 이벤트 추출 (BUY만)
        buy_events = [
            {"date": t[0], "amount_krw": t[5]}
            for t in trades if t[2] == "BUY" and t[5] and t[5] > 0
        ]

        if not buy_events:
            st.info("BUY 기록이 없습니다.")
        else:
            # 전체 기간 설정
            start = buy_events[0]["date"]
            end   = date.today().isoformat()

            # BM 티커 목록
            bm_list = [
                {"name": "SPY 100%",     "tickers": {"SPY": 1.0},         "color": "#378ADD"},
                {"name": "QQQ 100%",     "tickers": {"QQQ": 1.0},         "color": "#1D9E75"},
                {"name": "60/40 (SPY+TLT)", "tickers": {"SPY": 0.6, "TLT": 0.4}, "color": "#BA7517"},
            ]

            # BM별 누적 수익률 계산
            fig2 = go.Figure()
            bm_summary = []

            for bm in bm_list:
                total_invested = 0.0
                total_current  = 0.0

                for event in buy_events:
                    ev_date   = event["date"]
                    ev_amount = event["amount_krw"]
                    total_invested += ev_amount

                    # 각 BM 티커별 가격 조회
                    for ticker, weight in bm["tickers"].items():
                        try:
                            hist = yf.Ticker(ticker).history(
                                start=ev_date, end=end
                            )
                            if hist.empty:
                                continue
                            buy_price = float(hist["Close"].iloc[0])
                            cur_price = float(hist["Close"].iloc[-1])
                            if buy_price > 0:
                                units = (ev_amount * weight) / buy_price
                                total_current += units * cur_price
                        except:
                            pass

                if total_invested > 0:
                    ret_pct = (total_current - total_invested) / total_invested * 100
                    bm_summary.append({
                        "BM": bm["name"],
                        "납입금": f"{total_invested/10000:,.0f}만원",
                        "현재가치": f"{total_current/10000:,.0f}만원",
                        "수익률": f"{ret_pct:+.1f}%",
                        "color": bm["color"],
                    })

            if bm_summary:
                # 요약 카드
                cols = st.columns(len(bm_summary))
                for i, bm in enumerate(bm_summary):
                    with cols[i]:
                        ret_val = float(bm["수익률"].replace("%","").replace("+",""))
                        color = "#1D9E75" if ret_val >= 0 else "#D85A30"
                        st.markdown(f"""
                        <div style="border:1px solid #ddd; border-radius:10px;
                                    padding:16px; text-align:center;">
                            <div style="font-size:13px; color:#888">{bm['BM']}</div>
                            <div style="font-size:22px; font-weight:600;
                                        color:{color}">{bm['수익률']}</div>
                            <div style="font-size:12px; color:#aaa">
                                납입 {bm['납입금']} → {bm['현재가치']}
                            </div>
                        </div>
                        """, unsafe_allow_html=True)

except Exception as e:
    st.error(f"BM 비교 실패: {e}")

st.markdown("---")

# ══════════════════════════════════════════════
# ③ 포트폴리오 ETF 상관계수 히트맵
# ══════════════════════════════════════════════

st.subheader("🔥 ETF 상관계수 현황 (63일)")

try:
    con = get_connection()
    cur = con.execute("""
        SELECT ticker, corr_63d FROM portfolio_etf
        WHERE date = (SELECT MAX(date) FROM portfolio_etf)
        AND corr_63d IS NOT NULL
    """)
    corr_rows = cur.fetchall()
    con.close()

    if corr_rows:
        corr_map = {r[0]: r[1] for r in corr_rows}
        active   = [p["ticker"] for p in PORTFOLIO_TICKERS if p["weight"] > 0]
        display  = [(t, corr_map.get(t)) for t in active]
        display  = [(t, c) for t, c in display if c is not None]

        if display:
            tickers_c = [d[0] for d in display]
            corrs_c   = [d[1] for d in display]
            colors_c  = [
                "#D85A30" if c > 0.85 else
                "#BA7517" if c > 0.40 else
                "#1D9E75"
                for c in corrs_c
            ]

            fig3 = go.Figure(go.Bar(
                x=tickers_c, y=corrs_c,
                marker_color=colors_c,
                text=[f"{c:+.3f}" for c in corrs_c],
                textposition="outside"
            ))
            fig3.add_hline(y=0.85, line_dash="dash", line_color="#D85A30",
                           annotation_text="위험 경계 (0.85)")
            fig3.add_hline(y=0.40, line_dash="dash", line_color="#BA7517",
                           annotation_text="주의 경계 (0.40)")
            fig3.update_layout(
                title="SPY 대비 63일 롤링 상관계수",
                yaxis_title="상관계수",
                yaxis_range=[-1.1, 1.1],
                height=350,
                plot_bgcolor="rgba(0,0,0,0)",
                paper_bgcolor="rgba(0,0,0,0)",
            )
            st.plotly_chart(fig3, use_container_width=True)

except Exception as e:
    st.error(f"상관계수 로드 실패: {e}")
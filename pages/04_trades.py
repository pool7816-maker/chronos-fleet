# ══════════════════════════════════════════════════════════════════════
# pages/04_trades.py
#
# 크로노스 함대 — 매매 달력 + 세금 계산
# 매매 입력 / 현재 비중 자동 역산 / TLH 게이지 / 세금 계산
#
# 사용법:
#   streamlit run app.py 후 사이드바에서 접근
#   01_dashboard 이행 체크박스 클릭 시 자동 이동 (session_state 연동)
# ══════════════════════════════════════════════════════════════════════

import streamlit as st
import sqlite3
import pandas as pd
from datetime import date
from database import get_connection, save_portfolio_holdings, save_action_log
from config import DB_PATH, PORTFOLIO_TICKERS, TAX_RATE, TAX_DEDUCTION

st.title("📅 매매 달력")

# ══════════════════════════════════════════════
# session_state에서 대시보드 연동값 확인
# ══════════════════════════════════════════════

prefill = st.session_state.get("trade_prefill", {})
if prefill:
    st.info(
        f"📡 대시보드 연동 — [{prefill.get('action')}] {prefill.get('ticker')} | "
        f"레짐: {prefill.get('regime_label')} | "
        f"VIX: {prefill.get('vix')} | QQQ MDD: {prefill.get('qqq_mdd')}"
    )

st.markdown("---")

# ══════════════════════════════════════════════
# ① 매매 입력 폼
# ══════════════════════════════════════════════

st.subheader("➕ 매매 입력")

ACTIVE_TICKERS = [p["ticker"] for p in PORTFOLIO_TICKERS if p["weight"] > 0]
ALL_TICKERS    = [p["ticker"] for p in PORTFOLIO_TICKERS]

with st.form("form_trade"):
    col1, col2, col3 = st.columns(3)

    with col1:
        trade_date = st.date_input("매매일", value=date.today())

        # 대시보드에서 넘어온 티커 자동 선택
        default_ticker = prefill.get("ticker", ACTIVE_TICKERS[0])
        if default_ticker not in ALL_TICKERS:
            default_ticker = ACTIVE_TICKERS[0]
        ticker = st.selectbox(
            "티커",
            ALL_TICKERS,
            index=ALL_TICKERS.index(default_ticker)
        )

    with col2:
        default_action = prefill.get("action", "BUY")
        action = st.selectbox(
            "매수/매도",
            ["BUY", "SELL"],
            index=0 if default_action == "BUY" else 1
        )
        quantity = st.number_input("수량 (주)", min_value=0.0, step=1.0, value=0.0)

    with col3:
        price_usd = st.number_input("체결가 (USD)", min_value=0.0, step=0.01, value=0.0)
        fx_rate   = st.number_input("환율 (원/달러)", min_value=0.0, step=1.0, value=1500.0)

    amount_krw = quantity * price_usd * fx_rate
    st.markdown(f"**원화 금액: {amount_krw:,.0f}원**")

    memo = st.text_input(
        "메모",
        value=prefill.get("regime_label", "") + (
            f" | VIX:{prefill.get('vix')} MDD:{prefill.get('qqq_mdd')}"
            if prefill else ""
        )
    )

    submitted = st.form_submit_button("💾 매매 저장")
    if submitted:
        if quantity <= 0 or price_usd <= 0:
            st.error("수량과 체결가를 입력해주세요.")
        else:
            con = get_connection()
            con.execute("""
                INSERT INTO trades (date, ticker, action, quantity, price, amount_krw, memo)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                trade_date.isoformat(), ticker, action,
                quantity, price_usd, amount_krw, memo
            ))
            con.commit()
            con.close()

            # 대시보드 연동 시 action_log 자동 기록
            if prefill:
                gear_memo = prefill.get("gear_memo", memo)
                save_action_log(
                    trade_date.isoformat(),
                    f"{action} {ticker}",
                    executed=1,
                    memo=gear_memo   # ← [main_qqq] 등 gear 키워드 포함
                )
                st.session_state.pop("trade_prefill", None)
                st.success(f"✅ 저장 완료 + 기어 상태 업데이트: {action} {ticker} {quantity}주 @ ${price_usd} ({trade_date})")
            else:
                st.success(f"저장 완료: {action} {ticker} {quantity}주 @ ${price_usd} ({trade_date})")
            st.rerun()

st.markdown("---")

# ══════════════════════════════════════════════
# ② 매매 기록 + 현재 비중 역산
# ══════════════════════════════════════════════

st.subheader("📋 매매 기록")

try:
    con = get_connection()
    cur = con.execute("""
        SELECT date, ticker, action, quantity, price, amount_krw, memo
        FROM trades ORDER BY date DESC LIMIT 100
    """)
    rows = cur.fetchall()
    con.close()

    if rows:
        df = pd.DataFrame(rows, columns=["날짜", "티커", "액션", "수량", "가격(USD)", "원화금액", "메모"])
        df["가격(USD)"] = df["가격(USD)"].map(lambda v: f"${v:.2f}" if v else "N/A")
        df["원화금액"]  = df["원화금액"].map(lambda v: f"{v:,.0f}원" if v else "N/A")

        def _color_action(val):
            if val == "BUY":
                return "color: #1D9E75; font-weight:500"
            elif val == "SELL":
                return "color: #D85A30; font-weight:500"
            return ""

        styled = df.style.map(_color_action, subset=["액션"])
        st.dataframe(styled, use_container_width=True, hide_index=True)
    else:
        st.info("매매 기록이 없습니다. 위에서 첫 매매를 입력해주세요.")

except Exception as e:
    st.error(f"매매 기록 로드 실패: {e}")

st.markdown("---")

# ══════════════════════════════════════════════
# ③ 현재 비중 역산 (trades 기반)
# ══════════════════════════════════════════════

st.subheader("⚖️ 현재 비중 (매매 기록 기반 역산)")

try:
    con = get_connection()

    # 티커별 순보유수량 계산
    cur = con.execute("""
        SELECT ticker,
               SUM(CASE WHEN action='BUY'  THEN quantity ELSE 0 END) -
               SUM(CASE WHEN action='SELL' THEN quantity ELSE 0 END) AS net_qty,
               AVG(CASE WHEN action='BUY'  THEN price ELSE NULL END) AS avg_buy
        FROM trades GROUP BY ticker
    """)
    holdings_raw = cur.fetchall()

    # 최신 ETF 가격 조회
    cur2 = con.execute("""
        SELECT ticker, price FROM portfolio_etf
        WHERE date = (SELECT MAX(date) FROM portfolio_etf)
    """)
    prices = {r[0]: r[1] for r in cur2.fetchall()}
    con.close()

    if holdings_raw:
        target_map = {p["ticker"]: p["weight"] * 100 for p in PORTFOLIO_TICKERS}
        rows_display = []
        total_val = 0.0

        for ticker, net_qty, avg_buy in holdings_raw:
            if net_qty <= 0:
                continue
            current_price = prices.get(ticker, avg_buy or 0)
            market_val = net_qty * current_price if current_price else 0
            total_val += market_val
            rows_display.append({
                "티커": ticker,
                "순보유": f"{net_qty:.0f}주",
                "평균매수가": f"${avg_buy:.2f}" if avg_buy else "N/A",
                "현재가": f"${current_price:.2f}" if current_price else "N/A",
                "평가금액(USD)": market_val,
                "목표비중": f"{target_map.get(ticker, 0):.0f}%",
            })

        if rows_display and total_val > 0:
            for r in rows_display:
                r["현재비중"] = f"{r['평가금액(USD)'] / total_val * 100:.1f}%"
                r["평가금액(USD)"] = f"${r['평가금액(USD)']:,.0f}"

            df_h = pd.DataFrame(rows_display)
            st.dataframe(df_h, use_container_width=True, hide_index=True)

            # portfolio_holdings 자동 저장
            today_str = date.today().isoformat()
            holdings_list = []
            for r_raw in holdings_raw:
                t, net_qty, avg_buy = r_raw
                if net_qty <= 0:
                    continue
                cp = prices.get(t, avg_buy or 0)
                mv = net_qty * cp if cp else 0
                pct = mv / total_val * 100 if total_val > 0 else 0
                holdings_list.append({
                    "ticker": t,
                    "weight_pct": round(pct, 2),
                    "amount_krw": 0,
                    "memo": "trades 자동 역산"
                })
            if holdings_list:
                save_portfolio_holdings(today_str, holdings_list)
        else:
            st.info("보유 중인 종목이 없습니다.")
    else:
        st.info("매매 기록이 없어 비중을 계산할 수 없습니다.")

except Exception as e:
    st.error(f"비중 역산 실패: {e}")

st.markdown("---")

# ══════════════════════════════════════════════
# ④ 세금 계산 + TLH 게이지
# ══════════════════════════════════════════════

st.subheader("💰 세금 계산 + TLH 게이지")

# 연도 선택
current_year = date.today().year
selected_year = st.selectbox(
    "조회 연도",
    options=list(range(current_year, 2023, -1)),
    index=0,
    key="tax_year"
)

try:
    con = get_connection()
    cur = con.execute("""
        SELECT ticker, action, quantity, price, amount_krw, date
        FROM trades ORDER BY date ASC
    """)
    all_trades = cur.fetchall()
    con.close()

    # FIFO 계산 — 전체 기간 매수 큐 먼저 구성
    buy_queue = {}
    realized_rows = []

    for ticker, action, qty, price_usd, amount_krw, t_date in all_trades:
        price_per = amount_krw / qty if qty > 0 else 0
        trade_year = int(t_date[:4])

        if action == "BUY":
            if ticker not in buy_queue:
                buy_queue[ticker] = []
            buy_queue[ticker].append((qty, price_per, t_date))

        elif action == "SELL":
            if ticker not in buy_queue or not buy_queue[ticker]:
                continue
            sell_total = amount_krw
            cost_total = 0.0
            remaining  = qty

            while remaining > 0 and buy_queue[ticker]:
                b_qty, b_price, b_date = buy_queue[ticker][0]
                use = min(remaining, b_qty)
                cost_total += use * b_price
                remaining  -= use
                if use == b_qty:
                    buy_queue[ticker].pop(0)
                else:
                    buy_queue[ticker][0] = (b_qty - use, b_price, b_date)

            gain = sell_total - cost_total

            # 선택 연도만 표시용으로 수집
            if trade_year == selected_year:
                realized_rows.append({
                    "날짜": t_date,
                    "티커": ticker,
                    "수량": f"{qty:.2f}주",
                    "실현손익": gain,
                })

    # 선택 연도 합계
    realized = sum(r["실현손익"] for r in realized_rows)

    # 세금 계산
    taxable   = max(0, realized - TAX_DEDUCTION)
    tax_amount = taxable * TAX_RATE
    remaining_deduction = max(0, TAX_DEDUCTION - max(0, realized))

    st.markdown(f"**{selected_year}년 실현 손익 기준**")

    col1, col2, col3 = st.columns(3)
    with col1:
        color = "🟢" if realized >= 0 else "🔴"
        st.metric("실현 손익 합계", f"{color} {realized:,.0f}원")
    with col2:
        st.metric("예상 세금 (22%)", f"{tax_amount:,.0f}원")
    with col3:
        st.metric("250만원 공제 잔여", f"{remaining_deduction:,.0f}원")

    # TLH 게이지
    st.markdown("**📊 연간 공제 한도 소진율**")
    if realized > 0:
        progress = min(1.0, realized / TAX_DEDUCTION)
        st.progress(progress)
        if realized >= TAX_DEDUCTION:
            st.warning(f"⚠️ 250만원 공제 초과 — 세금 {tax_amount:,.0f}원 발생 예정")
        else:
            st.info(f"공제 한도까지 {remaining_deduction:,.0f}원 여유 있음")
    else:
        st.progress(0.0)
        st.info(f"{selected_year}년 실현 손실 {abs(realized):,.0f}원 — 세금 없음")

    # 실현 손익 상세
    if realized_rows:
        st.markdown(f"**{selected_year}년 실현 손익 상세**")
        df_r = pd.DataFrame(realized_rows)

        def _color_gain(val):
            try:
                v = float(str(val).replace(",","").replace("원","").replace("+",""))
                if v > 0: return "color: #1D9E75; font-weight:500"
                if v < 0: return "color: #D85A30; font-weight:500"
            except: pass
            return ""

        df_r["실현손익_표시"] = df_r["실현손익"].map(lambda v: f"{v:+,.0f}원")
        df_show = df_r[["날짜","티커","수량","실현손익_표시"]].rename(
            columns={"실현손익_표시": "실현손익"}
        )
        styled = df_show.style.map(_color_gain, subset=["실현손익"])
        st.dataframe(styled, use_container_width=True, hide_index=True)
    else:
        st.info(f"{selected_year}년 실현 손익 내역이 없습니다.")

except Exception as e:
    st.error(f"세금 계산 실패: {e}")
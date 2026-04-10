# ══════════════════════════════════════════════════════════════════════
# pages/04_trades.py  v4.2
#
# 크로노스 함대 — 매매 달력 + 투자 일지
#
# Tab 1: 📋 매매 입력 & 기록
#   - 매매 입력 폼 (01_dashboard 연동 자동 완성)
#   - 현금 입출금 섹션 (원화/달러)
#   - 위성 계좌 섹션
#   - 매매 기록 테이블 (최근 100건)
#   - 현재 비중 역산 (trades 기반)
#   - 세금 계산 + TLH 게이지
#
# Tab 2: 📓 투자 일지
#   - 03_history.py Tab4에서 이전
#   - 새 일지 작성 / 목록 / 정기 리뷰
#   - KIP(Key Insight Point) 태그 시스템
#   - 월별 리뷰 작성 섹션
#
# 변경 이력:
#   v4.1  2026-04-08  gear_memo → action_log 연동
#   v4.2  2026-04-10  탭 구조 분리 + 투자일지 이전 + 현금/위성 섹션 추가
# ══════════════════════════════════════════════════════════════════════

import streamlit as st
import sqlite3
import pandas as pd
import json
from datetime import date, timedelta
from database import get_connection, save_portfolio_holdings, save_action_log
from config import DB_PATH, PORTFOLIO_TICKERS, TAX_RATE, TAX_DEDUCTION

st.title("📅 매매 달력")

# ══════════════════════════════════════════════
# 공통: trade_journal 테이블 생성 보장
# ══════════════════════════════════════════════

def _ensure_journal_table():
    try:
        con = get_connection()
        con.execute("""
            CREATE TABLE IF NOT EXISTS trade_journal (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                date         TEXT NOT NULL,
                ticker       TEXT,
                review_type  TEXT,
                tags         TEXT,
                intent       TEXT,
                expected     TEXT,
                market_context TEXT,
                actual_result  TEXT,
                error_found  TEXT,
                lesson       TEXT,
                created_at   TEXT DEFAULT (datetime('now','localtime')),
                updated_at   TEXT DEFAULT (datetime('now','localtime'))
            )
        """)
        # tags 컬럼이 없는 구버전 테이블이면 추가
        try:
            con.execute("ALTER TABLE trade_journal ADD COLUMN tags TEXT")
        except Exception:
            pass  # 이미 있으면 무시
        con.commit()
        con.close()
    except Exception as e:
        st.error(f"테이블 초기화 실패: {e}")

_ensure_journal_table()

# ══════════════════════════════════════════════
# 탭 분리
# ══════════════════════════════════════════════

tab1, tab2 = st.tabs(["📋 매매 입력 & 기록", "📓 투자 일지"])


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Tab 1: 매매 입력 & 기록
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

with tab1:

    # ── 대시보드 연동 배너 ───────────────────
    prefill = st.session_state.get("trade_prefill", {})
    if prefill:
        st.info(
            f"📡 대시보드 연동 — [{prefill.get('action')}] {prefill.get('ticker')} | "
            f"레짐: {prefill.get('regime_label')} | "
            f"VIX: {prefill.get('vix')} | QQQ MDD: {prefill.get('qqq_mdd')}"
        )

    # ══════════════════════════════════════════
    # ① 매매 입력 (포트폴리오 ETF)
    # ══════════════════════════════════════════

    st.subheader("➕ 포트폴리오 매매 입력")

    ACTIVE_TICKERS = [p["ticker"] for p in PORTFOLIO_TICKERS if p["weight"] > 0]
    ALL_TICKERS    = [p["ticker"] for p in PORTFOLIO_TICKERS]
    # 직접 입력 옵션 추가
    TICKER_OPTIONS = ALL_TICKERS + ["✏️ 직접 입력"]

    with st.form("form_trade"):
        col1, col2, col3 = st.columns(3)

        with col1:
            trade_date = st.date_input("매매일", value=date.today())

            default_ticker = prefill.get("ticker", ACTIVE_TICKERS[0])
            if default_ticker not in ALL_TICKERS:
                default_ticker = ACTIVE_TICKERS[0]
            ticker_select = st.selectbox(
                "티커",
                TICKER_OPTIONS,
                index=ALL_TICKERS.index(default_ticker) if default_ticker in ALL_TICKERS else 0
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

        # 직접 입력 처리
        ticker_custom = ""
        if ticker_select == "✏️ 직접 입력":
            ticker_custom = st.text_input("티커 직접 입력 (예: AAPL, AVDV)")

        amount_krw = quantity * price_usd * fx_rate
        st.markdown(f"**원화 금액: {amount_krw:,.0f}원**")

        memo = st.text_input(
            "메모",
            value=prefill.get("regime_label", "") + (
                f" | VIX:{prefill.get('vix')} MDD:{prefill.get('qqq_mdd')}"
                if prefill else ""
            )
        )

        TRADE_TYPE_OPTIONS = [
            "선택 (필수)",
            "신규투자 — 입금한 돈 운용 (INVEST)",
            "비중조절 — 기존 자산 간 이동 (REBAL)",
            "종목교체 — 역할 동일 종목 변경 (REPLACE)",
        ]
        TRADE_TYPE_MAP = {
            "신규투자 — 입금한 돈 운용 (INVEST)": "INVEST",
            "비중조절 — 기존 자산 간 이동 (REBAL)": "REBAL",
            "종목교체 — 역할 동일 종목 변경 (REPLACE)": "REPLACE",
        }
        trade_type = st.selectbox("매매 유형 (필수)", TRADE_TYPE_OPTIONS)

        submitted = st.form_submit_button("💾 매매 저장")
        if submitted:
            final_ticker = ticker_custom.strip().upper() if ticker_select == "✏️ 직접 입력" else ticker_select
            if not final_ticker:
                st.error("티커를 입력해주세요.")
            elif quantity <= 0 or price_usd <= 0:
                st.error("수량과 체결가를 입력해주세요.")
            elif trade_type == "선택 (필수)":
                st.error("매매 유형을 선택해주세요.")
            else:
                type_tag = TRADE_TYPE_MAP.get(trade_type, "")
                final_memo = f"[{type_tag}] {memo}".strip() if type_tag else memo
                con = get_connection()
                con.execute("""
                    INSERT INTO trades (date, ticker, action, quantity, price, amount_krw, memo)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (
                    trade_date.isoformat(), final_ticker, action,
                    quantity, price_usd, amount_krw, final_memo
                ))
                con.commit()
                con.close()

                if prefill:
                    gear_memo = prefill.get("gear_memo", memo)
                    save_action_log(
                        trade_date.isoformat(),
                        f"{action} {final_ticker}",
                        executed=1,
                        memo=gear_memo
                    )
                    st.session_state.pop("trade_prefill", None)
                    st.success(f"✅ 저장 완료 + 기어 업데이트: {action} {final_ticker} {quantity}주 @ ${price_usd}")
                else:
                    st.success(f"저장 완료: {action} {final_ticker} {quantity}주 @ ${price_usd} ({trade_date})")
                st.rerun()

    st.markdown("---")

    # ══════════════════════════════════════════
    # ② 현금 입출금 섹션
    # ══════════════════════════════════════════

    st.subheader("💵 현금 입출금")
    st.caption("원화 → 달러 환전 또는 입출금 기록. trades 테이블에 CASH 티커로 저장됩니다.")

    with st.form("form_cash"):
        col1, col2, col3 = st.columns(3)
        with col1:
            cash_date   = st.date_input("날짜", value=date.today(), key="cash_date")
            cash_type   = st.selectbox("유형", ["입금(원화→달러)", "출금(달러→원화)", "원화 입금", "원화 출금"])
        with col2:
            cash_amount_krw = st.number_input("원화 금액 (원)", min_value=0, step=10000, value=0)
            cash_fx         = st.number_input("환율", min_value=0.0, step=1.0, value=1500.0, key="cash_fx")
        with col3:
            cash_amount_usd = st.number_input("달러 금액 (USD)", min_value=0.0, step=1.0, value=0.0)
            cash_memo       = st.text_input("메모", key="cash_memo")

        submitted_cash = st.form_submit_button("💾 현금 기록 저장")
        if submitted_cash:
            if cash_amount_krw == 0 and cash_amount_usd == 0:
                st.error("금액을 입력해주세요.")
            else:
                # 원화 금액 우선, 없으면 달러×환율
                krw_val = cash_amount_krw if cash_amount_krw > 0 else cash_amount_usd * cash_fx
                usd_val = cash_amount_usd if cash_amount_usd > 0 else cash_amount_krw / cash_fx
                action_cash = "BUY" if "입금" in cash_type else "SELL"
                con = get_connection()
                con.execute("""
                    INSERT INTO trades (date, ticker, action, quantity, price, amount_krw, memo)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (
                    cash_date.isoformat(), "CASH", action_cash,
                    usd_val, 1.0, krw_val,
                    f"[현금] {cash_type} | {cash_memo}"
                ))
                con.commit()
                con.close()
                st.success(f"✅ 현금 기록 완료: {cash_type} {krw_val:,.0f}원")
                st.rerun()

    st.markdown("---")

    # ══════════════════════════════════════════
    # ③ 위성 계좌 섹션
    # ══════════════════════════════════════════

    st.subheader("🛸 위성 계좌 (Fun) 매매")
    st.caption("개별주/코인 등 위성 계좌 매매. Hard Cap 5% 적용. [SATELLITE] 태그로 구분됩니다.")

    with st.form("form_satellite"):
        col1, col2, col3 = st.columns(3)
        with col1:
            sat_date   = st.date_input("날짜", value=date.today(), key="sat_date")
            sat_ticker = st.text_input("티커 (예: CRWD, ISRG, BTC)", key="sat_ticker")
        with col2:
            sat_action   = st.selectbox("매수/매도", ["BUY", "SELL"], key="sat_action")
            sat_quantity = st.number_input("수량", min_value=0.0, step=0.01, value=0.0, key="sat_qty")
        with col3:
            sat_price = st.number_input("체결가 (USD)", min_value=0.0, step=0.01, value=0.0, key="sat_price")
            sat_fx    = st.number_input("환율", min_value=0.0, step=1.0, value=1500.0, key="sat_fx")
            sat_memo  = st.text_input("메모", key="sat_memo")

        sat_amount_krw = sat_quantity * sat_price * sat_fx
        st.markdown(f"**원화 금액: {sat_amount_krw:,.0f}원**")

        submitted_sat = st.form_submit_button("💾 위성 매매 저장")
        if submitted_sat:
            if not sat_ticker.strip():
                st.error("티커를 입력해주세요.")
            elif sat_quantity <= 0 or sat_price <= 0:
                st.error("수량과 체결가를 입력해주세요.")
            else:
                con = get_connection()
                con.execute("""
                    INSERT INTO trades (date, ticker, action, quantity, price, amount_krw, memo)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (
                    sat_date.isoformat(),
                    sat_ticker.strip().upper(),
                    sat_action,
                    sat_quantity, sat_price, sat_amount_krw,
                    f"[SATELLITE] {sat_memo}"
                ))
                con.commit()
                con.close()
                st.success(f"✅ 위성 매매 저장: {sat_action} {sat_ticker} {sat_quantity}주 @ ${sat_price}")
                st.rerun()

    st.markdown("---")

    # ══════════════════════════════════════════
    # ④ 매매 기록 테이블
    # ══════════════════════════════════════════

    st.subheader("📋 매매 기록")

    # 필터
    col_f1, col_f2, col_f3 = st.columns(3)
    with col_f1:
        filter_type = st.selectbox(
            "구분 필터",
            ["전체", "포트폴리오", "위성(SATELLITE)", "현금(CASH)",
             "신규투자(INVEST)", "비중조절(REBAL)", "종목교체(REPLACE)"],
            key="t1_filter_type"
        )
    with col_f2:
        filter_action = st.selectbox("매수/매도", ["전체", "BUY", "SELL"], key="t1_filter_action")
    with col_f3:
        filter_limit = st.selectbox("최근", [50, 100, 200, 500], index=1, key="t1_filter_limit")

    try:
        con = get_connection()

        # 필터 조건 구성
        where_clauses = []
        params = []

        if filter_type == "포트폴리오":
            port_tickers = [p["ticker"] for p in PORTFOLIO_TICKERS]
            placeholders = ",".join(["?"] * len(port_tickers))
            where_clauses.append(f"ticker IN ({placeholders})")
            params.extend(port_tickers)
        elif filter_type == "위성(SATELLITE)":
            where_clauses.append("memo LIKE '%[SATELLITE]%'")
        elif filter_type == "현금(CASH)":
            where_clauses.append("ticker = 'CASH'")
        elif filter_type == "신규투자(INVEST)":
            where_clauses.append("memo LIKE '%[INVEST]%'")
        elif filter_type == "비중조절(REBAL)":
            where_clauses.append("memo LIKE '%[REBAL]%'")
        elif filter_type == "종목교체(REPLACE)":
            where_clauses.append("memo LIKE '%[REPLACE]%'")

        if filter_action != "전체":
            where_clauses.append("action = ?")
            params.append(filter_action)

        where_sql = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""
        params.append(filter_limit)

        cur = con.execute(f"""
            SELECT date, ticker, action, quantity, price, amount_krw, memo
            FROM trades {where_sql}
            ORDER BY date DESC, rowid DESC LIMIT ?
        """, params)
        rows = cur.fetchall()
        con.close()

        if rows:
            df = pd.DataFrame(rows, columns=["날짜", "티커", "액션", "수량", "가격(USD)", "원화금액", "메모"])
            df["가격(USD)"] = df["가격(USD)"].map(lambda v: f"${v:.2f}" if v else "N/A")
            df["원화금액"]  = df["원화금액"].map(lambda v: f"{v:,.0f}원" if v else "N/A")

            def _display_action(row):
                if row["티커"] == "CASH":
                    return "💵 입금" if row["액션"] == "BUY" else "💸 출금"
                return row["액션"]
            df["액션"] = df.apply(_display_action, axis=1)

            def _color_action(val):
                if val in ("BUY", "💵 입금"):  return "color: #1D9E75; font-weight:500"
                if val in ("SELL", "💸 출금"): return "color: #D85A30; font-weight:500"
                return ""

            styled = df.style.map(_color_action, subset=["액션"])
            st.dataframe(styled, use_container_width=True, hide_index=True)
            st.caption(f"총 {len(rows)}건 표시")
        else:
            st.info("해당 조건의 매매 기록이 없습니다.")

    except Exception as e:
        st.error(f"매매 기록 로드 실패: {e}")

    st.markdown("---")

    # ══════════════════════════════════════════
    # ⑤ 현재 비중 역산 (trades 기반)
    # ══════════════════════════════════════════

    st.subheader("⚖️ 현재 비중 (매매 기록 기반 역산)")

    try:
        con = get_connection()

        cur = con.execute("""
            SELECT ticker,
                   SUM(CASE WHEN action='BUY'  THEN quantity ELSE 0 END) -
                   SUM(CASE WHEN action='SELL' THEN quantity ELSE 0 END) AS net_qty,
                   AVG(CASE WHEN action='BUY'  THEN price ELSE NULL END) AS avg_buy
            FROM trades GROUP BY ticker
        """)
        holdings_raw = cur.fetchall()

        cur2 = con.execute("""
            SELECT ticker, price FROM portfolio_etf
            WHERE date = (SELECT MAX(date) FROM portfolio_etf)
        """)
        prices = {r[0]: r[1] for r in cur2.fetchall()}
        con.close()

        if holdings_raw:
            target_map    = {p["ticker"]: p["weight"] * 100 for p in PORTFOLIO_TICKERS}
            PORT_TICKERS  = {p["ticker"] for p in PORTFOLIO_TICKERS}  # 포트폴리오 티커 집합
            rows_port     = []   # 포트폴리오 행
            rows_satellite = []  # 위성 행
            total_val     = 0.0

            for ticker, net_qty, avg_buy in holdings_raw:
                if net_qty is None or net_qty <= 0:
                    continue
                if ticker == "CASH":  # 현금은 비중 역산 제외
                    continue
                current_price = prices.get(ticker, avg_buy or 0)
                market_val    = net_qty * current_price if current_price else 0
                total_val    += market_val

                # 포트폴리오 vs 위성 분류
                # config에 없는 티커 or 목표비중 0인 비-모니터링 티커 → 위성
                is_satellite = ticker not in PORT_TICKERS
                row = {
                    "티커":          ticker,
                    "순보유":        f"{net_qty:.2f}주",
                    "평단(참고)":    f"${avg_buy:.2f}" if avg_buy else "N/A",  # ★ 전량매도 후 재매수 시 부정확할 수 있음
                    "현재가":        f"${current_price:.2f}" if current_price else "N/A",
                    "평가금액(USD)": market_val,
                    "목표비중":      f"{target_map.get(ticker, 0):.0f}%",
                }
                if is_satellite:
                    rows_satellite.append(row)
                else:
                    rows_port.append(row)

            if (rows_port or rows_satellite) and total_val > 0:

                def _calc_display(rows):
                    for r in rows:
                        current_pct = r["평가금액(USD)"] / total_val * 100
                        target_pct  = float(r["목표비중"].replace("%",""))
                        diff = current_pct - target_pct
                        r["현재비중"] = f"{current_pct:.1f}%"
                        r["괴리율"]   = f"{diff:+.1f}%"
                        r["평가금액(USD)"] = f"${r['평가금액(USD)']:,.0f}"

                def _color_diff_h(val):
                    if "%" not in str(val): return ""
                    try:
                        v = float(str(val).replace("%","").replace("+",""))
                        if abs(v) > 5: return "color: #D85A30; font-weight:500"
                        if v > 0:      return "color: #BA7517"
                        if v < 0:      return "color: #1D9E75"
                    except: pass
                    return ""

                # ── 포트폴리오 테이블 ─────────────────
                if rows_port:
                    _calc_display(rows_port)
                    df_port = pd.DataFrame(rows_port)
                    styled_port = df_port.style.map(_color_diff_h, subset=["괴리율"])
                    st.dataframe(styled_port, use_container_width=True, hide_index=True)
                    st.caption("💡 '평단(참고)'은 전량 매도 후 재매수 이력이 있으면 부정확할 수 있습니다.")

                # ── 위성 계좌 별도 표시 + Hard Cap 경고 ─
                if rows_satellite:
                    st.markdown("**🛸 위성 계좌**")
                    _calc_display(rows_satellite)
                    sat_total_pct = sum(
                        float(r["현재비중"].replace("%","")) for r in rows_satellite
                    )
                    # 0순위 Hard Cap 5% 검증
                    if sat_total_pct > 5.0:
                        st.error(
                            f"🚨 [0순위 위성 Hard Cap 위반] 위성 합계 {sat_total_pct:.1f}% > 5.0% "
                            f"— 즉시 매도하여 Hard Cap 이내로 복귀하십시오."
                        )
                    else:
                        st.info(f"🛸 위성 합계: {sat_total_pct:.1f}% / Hard Cap 5.0% — 정상")
                    df_sat = pd.DataFrame(rows_satellite)
                    st.dataframe(df_sat.style.map(_color_diff_h, subset=["괴리율"]),
                                 use_container_width=True, hide_index=True)

                # ── portfolio_holdings 자동 저장 ──────
                today_str = date.today().isoformat()
                holdings_list = []
                for r_raw in holdings_raw:
                    t, net_qty, avg_buy = r_raw
                    if net_qty is None or net_qty <= 0 or t == "CASH":
                        continue
                    cp  = prices.get(t, avg_buy or 0)
                    mv  = net_qty * cp if cp else 0
                    pct = mv / total_val * 100 if total_val > 0 else 0
                    holdings_list.append({
                        "ticker":     t,
                        "weight_pct": round(pct, 2),
                        "amount_krw": 0,
                        "memo":       "trades 자동 역산"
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

    # ══════════════════════════════════════════
    # ⑥ 세금 계산 + TLH 게이지
    # ══════════════════════════════════════════

    st.subheader("💰 세금 계산 + TLH 게이지")

    current_year  = date.today().year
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

        buy_queue     = {}
        realized_rows = []

        for ticker, action, qty, price_usd, amount_krw, t_date in all_trades:
            if ticker == "CASH":  # 현금 입출금은 세금 계산 제외
                continue
            price_per  = amount_krw / qty if qty and qty > 0 else 0
            trade_year = int(t_date[:4])

            if action == "BUY":
                if ticker not in buy_queue:
                    buy_queue[ticker] = []
                buy_queue[ticker].append((qty, price_per, t_date))

            elif action == "SELL":
                if ticker not in buy_queue or not buy_queue[ticker]:
                    continue
                sell_total = amount_krw or 0
                cost_total = 0.0
                remaining  = qty

                while remaining > 0 and buy_queue.get(ticker):
                    b_qty, b_price, b_date = buy_queue[ticker][0]
                    use = min(remaining, b_qty)
                    cost_total += use * b_price
                    remaining  -= use
                    if use == b_qty:
                        buy_queue[ticker].pop(0)
                    else:
                        buy_queue[ticker][0] = (b_qty - use, b_price, b_date)

                gain = sell_total - cost_total

                if trade_year == selected_year:
                    realized_rows.append({
                        "날짜":   t_date,
                        "티커":   ticker,
                        "수량":   f"{qty:.2f}주",
                        "실현손익": gain,
                    })

        realized  = sum(r["실현손익"] for r in realized_rows)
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


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Tab 2: 투자 일지
# (03_history.py Tab4에서 이전 — v4.2)
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

with tab2:
    st.subheader("📓 투자 일지")

    # KIP 태그 정의
    KIP_TAGS = [
        "📌 핵심 인사이트 (KIP)",
        "⚠️ 실수/오류",
        "🎯 매매 근거",
        "🔄 레짐 변화",
        "💡 시스템 개선",
        "📊 백테스트 결론",
        "🌊 시장 관찰",
        "🧠 심리 기록",
    ]

    TYPE_KR = {
        "trade":     "매매 일지",
        "monthly":   "월간 리뷰",
        "quarterly": "분기 리뷰",
        "semi":      "반기 리뷰",
        "annual":    "연간 리뷰",
    }

    journal_tab = st.radio(
        "보기",
        ["✍️ 새 일지 작성", "📋 일지 목록", "🔍 정기 리뷰"],
        horizontal=True,
        key="t2_mode"
    )

    # ── 새 일지 작성 ──────────────────────────
    if journal_tab == "✍️ 새 일지 작성":
        st.markdown("**새 투자 일지 작성**")

        with st.form("form_journal"):
            col1, col2, col3 = st.columns(3)
            with col1:
                j_date = st.date_input("날짜", value=date.today())
            with col2:
                j_ticker = st.text_input("연관 티커 (없으면 공백)")
            with col3:
                j_type = st.selectbox(
                    "리뷰 유형",
                    list(TYPE_KR.keys()),
                    format_func=lambda x: TYPE_KR.get(x, x)
                )

            # KIP 태그 멀티셀렉트
            j_tags = st.multiselect(
                "🏷️ KIP 태그 (복수 선택 가능)",
                KIP_TAGS,
                help="Key Insight Point — 나중에 검색·필터링에 활용됩니다."
            )

            j_intent   = st.text_area("매매 의도 / 작성 배경", height=80)
            j_expected = st.text_area("예상 효과 / 목표", height=80)
            j_result   = st.text_area("실제 결과 (나중에 채워도 됨)", height=80)
            j_error    = st.text_area("발견된 오류 / 실수", height=60)
            j_lesson   = st.text_area("💡 교훈 / 다음에 다를 점", height=60)

            # 현재 레짐 스냅샷 자동 첨부
            try:
                con = get_connection()
                snap = con.execute("""
                    SELECT qqq_mdd, vix, macro_light, vix_weather, label
                    FROM regime_log ORDER BY date DESC LIMIT 1
                """).fetchone()
                con.close()
                if snap:
                    market_ctx = json.dumps({
                        "qqq_mdd":    snap[0],
                        "vix":        snap[1],
                        "macro_light":snap[2],
                        "vix_weather":snap[3],
                        "label":      snap[4],
                    }, ensure_ascii=False)
                else:
                    market_ctx = "{}"
            except Exception:
                market_ctx = "{}"

            st.caption(f"📸 자동 레짐 스냅샷: {market_ctx}")

            submitted = st.form_submit_button("💾 일지 저장")
            if submitted:
                try:
                    con = get_connection()
                    con.execute("""
                        INSERT INTO trade_journal
                        (date, ticker, review_type, tags, intent, expected,
                         market_context, actual_result, error_found, lesson)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        j_date.isoformat(),
                        j_ticker or None,
                        j_type,
                        json.dumps(j_tags, ensure_ascii=False),
                        j_intent,
                        j_expected,
                        market_ctx,
                        j_result,
                        j_error,
                        j_lesson,
                    ))
                    con.commit()
                    con.close()
                    st.success(f"✅ 일지 저장 완료 ({j_date} / {TYPE_KR.get(j_type, j_type)})")
                    st.rerun()
                except Exception as e:
                    st.error(f"저장 실패: {e}")

    # ── 일지 목록 ──────────────────────────────
    elif journal_tab == "📋 일지 목록":
        st.markdown("**투자 일지 목록**")

        col_f1, col_f2 = st.columns(2)
        with col_f1:
            type_filter = st.selectbox(
                "유형 필터",
                ["전체"] + list(TYPE_KR.keys()),
                format_func=lambda x: "전체" if x == "전체" else TYPE_KR.get(x, x),
                key="t2_type_filter"
            )
        with col_f2:
            tag_filter = st.selectbox(
                "KIP 태그 필터",
                ["전체"] + KIP_TAGS,
                key="t2_tag_filter"
            )

        try:
            con = get_connection()
            if type_filter == "전체":
                df_j = pd.read_sql_query("""
                    SELECT id, date, ticker, review_type, tags, intent, lesson, created_at
                    FROM trade_journal ORDER BY date DESC LIMIT 100
                """, con)
            else:
                df_j = pd.read_sql_query("""
                    SELECT id, date, ticker, review_type, tags, intent, lesson, created_at
                    FROM trade_journal WHERE review_type = ?
                    ORDER BY date DESC LIMIT 100
                """, con, params=(type_filter,))
            con.close()

            # 태그 필터 적용 (in-memory)
            if tag_filter != "전체" and not df_j.empty:
                def _has_tag(tags_json):
                    try:
                        tags = json.loads(tags_json or "[]")
                        return tag_filter in tags
                    except:
                        return False
                df_j = df_j[df_j["tags"].apply(_has_tag)]

            if df_j.empty:
                st.info("일지가 없습니다. '새 일지 작성'에서 첫 일지를 작성해주세요.")
            else:
                # 태그 표시 가공
                def _format_tags(tags_json):
                    try:
                        tags = json.loads(tags_json or "[]")
                        return " ".join(tags) if tags else "-"
                    except:
                        return "-"

                df_j["tags"] = df_j["tags"].apply(_format_tags)
                df_j["review_type"] = df_j["review_type"].map(
                    lambda x: TYPE_KR.get(x, x)
                )
                df_j.columns = ["ID", "날짜", "티커", "유형", "태그", "의도", "교훈", "작성일"]
                st.dataframe(df_j, use_container_width=True, hide_index=True)
                st.caption(f"총 {len(df_j)}건")

                # 상세 보기
                st.markdown("**📖 상세 보기**")
                selected_id = st.number_input(
                    "ID 입력", min_value=1, step=1, key="t2_detail_id"
                )
                if st.button("상세 보기", key="t2_detail_btn"):
                    con = get_connection()
                    row = con.execute("""
                        SELECT * FROM trade_journal WHERE id = ?
                    """, (selected_id,)).fetchone()
                    con.close()
                    if row:
                        # tags 컬럼 위치 확인 (id,date,ticker,review_type,tags,intent,...)
                        tags_display = ""
                        try:
                            tags_display = " ".join(json.loads(row[4] or "[]"))
                        except:
                            pass

                        st.markdown(f"**날짜:** {row[1]}  |  **티커:** {row[2] or '없음'}  |  **유형:** {TYPE_KR.get(row[3], row[3])}")
                        if tags_display:
                            st.markdown(f"**태그:** {tags_display}")
                        st.markdown(f"**의도:** {row[5]}")
                        st.markdown(f"**예상:** {row[6]}")
                        st.markdown(f"**결과:** {row[8]}")
                        st.markdown(f"**오류:** {row[9]}")
                        st.markdown(f"**교훈:** {row[10]}")
                        try:
                            ctx = json.loads(row[7] or "{}")
                            if ctx:
                                st.json(ctx)
                        except Exception:
                            pass
                    else:
                        st.warning(f"ID {selected_id} 일지를 찾을 수 없습니다.")

        except Exception as e:
            st.error(f"일지 로드 실패: {e}")

    # ── 정기 리뷰 ──────────────────────────────
    elif journal_tab == "🔍 정기 리뷰":
        st.markdown("**정기 리뷰 현황**")
        st.caption("월간/분기/반기/연간 리뷰 작성 현황을 확인합니다.")

        try:
            con = get_connection()
            df_review = pd.read_sql_query("""
                SELECT review_type,
                       COUNT(*) as count,
                       MAX(date) as last_date
                FROM trade_journal
                WHERE review_type != 'trade'
                GROUP BY review_type
                ORDER BY last_date DESC
            """, con)
            con.close()

            if df_review.empty:
                st.info("정기 리뷰 기록이 없습니다. '새 일지 작성'에서 리뷰 유형을 선택해 작성해주세요.")
            else:
                df_review["review_type"] = df_review["review_type"].map(
                    lambda x: TYPE_KR.get(x, x)
                )
                today_d = date.today()
                df_review["last_date"] = pd.to_datetime(df_review["last_date"])
                df_review["경과일"] = df_review["last_date"].apply(
                    lambda x: (today_d - x.date()).days if pd.notna(x) else 999
                )

                warn_days = {"월간 리뷰": 35, "분기 리뷰": 95, "반기 리뷰": 185, "연간 리뷰": 370}

                df_review.columns = ["유형", "총 건수", "마지막 작성일", "경과일"]
                for _, row in df_review.iterrows():
                    warn = warn_days.get(row["유형"], 999)
                    icon = "⚠️" if row["경과일"] > warn else "✅"
                    st.markdown(
                        f"{icon} **{row['유형']}** — "
                        f"마지막: {str(row['마지막 작성일'])[:10]} "
                        f"({row['경과일']}일 경과) / 총 {row['총 건수']}건"
                    )

        except Exception as e:
            st.error(f"정기 리뷰 현황 로드 실패: {e}")

        # ── 월별 리뷰 작성 섹션 ──────────────
        st.markdown("---")
        st.markdown("**📅 월별 리뷰 바로 작성**")

        current_month = date.today().replace(day=1)
        review_months = [(current_month - timedelta(days=30*i)).strftime("%Y-%m") for i in range(6)]

        col1, col2 = st.columns(2)
        with col1:
            review_month = st.selectbox("리뷰 월", review_months, key="t2_review_month")
        with col2:
            review_type_m = st.selectbox(
                "유형",
                ["monthly", "quarterly", "semi", "annual"],
                format_func=lambda x: TYPE_KR.get(x, x),
                key="t2_review_type"
            )

        with st.form("form_monthly_review"):
            mr_content = st.text_area(
                f"{review_month} 리뷰 작성",
                height=200,
                placeholder="이번 달 시장 환경, 주요 매매, 레짐 변화, 교훈 등을 자유롭게 작성하세요."
            )
            mr_lesson = st.text_area("핵심 교훈", height=80)
            mr_tags   = st.multiselect("KIP 태그", KIP_TAGS, key="t2_mr_tags")

            submitted_mr = st.form_submit_button("💾 월간 리뷰 저장")
            if submitted_mr:
                if not mr_content.strip():
                    st.error("내용을 입력해주세요.")
                else:
                    try:
                        review_date = review_month + "-01"
                        con = get_connection()
                        con.execute("""
                            INSERT INTO trade_journal
                            (date, ticker, review_type, tags, intent, lesson, market_context)
                            VALUES (?, NULL, ?, ?, ?, ?, '{}')
                        """, (
                            review_date,
                            review_type_m,
                            json.dumps(mr_tags, ensure_ascii=False),
                            mr_content,
                            mr_lesson,
                        ))
                        con.commit()
                        con.close()
                        st.success(f"✅ {review_month} {TYPE_KR.get(review_type_m)} 저장 완료")
                        st.rerun()
                    except Exception as e:
                        st.error(f"저장 실패: {e}")
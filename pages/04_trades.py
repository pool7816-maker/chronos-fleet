# ══════════════════════════════════════════════════════════════════════
# pages/04_trades.py  v4.4
#
# 크로노스 함대 — 매매 달력 + 투자 일지
#
# Tab 1: 📋 매매 입력 & 기록
#   - 매매 입력 폼 (01_dashboard 연동 자동 완성)
#   - 현금 입출금 섹션 (원화/달러)
#   - 위성 계좌 섹션
#   - 매매 기록 테이블 (날짜 범위 검색 포함)
#   - 현재 비중 역산 (trades 기반)
#   - 세금 계산 + TLH 게이지
#
# Tab 2: 📓 투자 일지
#   - 유형별 동적 PART 폼 (daily 8 PART, 나머지 6 PART)
#   - KIP(Key Insight Point) 태그 시스템
#   - 일지 목록: 유형/태그/날짜 필터 + 미리보기 컬럼
#   - 일지 편집/삭제: 유형/태그/날짜 필터
#
# 변경 이력:
#   v4.1  2026-04-08  gear_memo → action_log 연동
#   v4.2  2026-04-09  탭 구조 분리 + 투자일지 이전 + 현금/위성 섹션 추가
#   v4.31 2026-04-10  강제 탭 이동 시스템(Segmented Control) + 매매-일지 연동 최적화
#   v4.4  2026-04-13  PART 구조 폼 전면 교체 + body JSON 저장 + 검색 강화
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
        # v4.31 추가: 태그 및 연동 매매 컬럼 보장
        try:
            con.execute("ALTER TABLE trade_journal ADD COLUMN tags TEXT")
        except Exception: pass
        try:
            con.execute("ALTER TABLE trade_journal ADD COLUMN linked_trades TEXT")
        except Exception: pass
        try:
            con.execute("ALTER TABLE trade_journal ADD COLUMN body TEXT")
        except Exception: pass

        con.commit()
        con.close()
    except Exception as e:
        st.error(f"테이블 초기화 실패: {e}")

_ensure_journal_table()

# ══════════════════════════════════════════════
# v4.31 업그레이드: 세션 기반 네비게이션 (에러 없는 강제 이동)
# ══════════════════════════════════════════════

if "active_tab" not in st.session_state:
    st.session_state["active_tab"] = "📋 매매 입력 & 기록"

# 상단 네비게이션 바 (에러 방지를 위해 key 속성을 제거한 유연한 방식)
tabs = ["📋 매매 입력 & 기록", "📓 투자 일지"]
selected_tab = st.segmented_control(
    "이동", 
    options=tabs, 
    default=st.session_state["active_tab"],
    label_visibility="collapsed"
)

# 사용자 클릭 시 세션 업데이트
if selected_tab:
    st.session_state["active_tab"] = selected_tab

# 판정 변수 정의 (이게 위에 있어야 아래 if is_tab1: 에서 노란 줄이 안 뜹니다)
is_tab1 = (st.session_state["active_tab"] == "📋 매매 입력 & 기록")
is_tab2 = (st.session_state["active_tab"] == "📓 투자 일지")

# ── 토스트 알림: rerun 이후 다음 사이클에서 표시 ──
# st.toast()는 st.rerun() 직전에 호출하면 렌더 전에 페이지가 교체되어
# 표시되지 않으므로, session_state에 저장 후 다음 렌더에서 표시한다.
def _notify(msg: str, icon: str = "✅") -> None:
    """다음 rerun 후 화면에 토스트를 표시하도록 예약한다."""
    st.session_state["_pending_toast"] = {"msg": msg, "icon": icon}

if "_pending_toast" in st.session_state:
    _t = st.session_state.pop("_pending_toast")
    st.toast(_t["msg"], icon=_t["icon"])


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Tab 1: 매매 입력 & 기록
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

if is_tab1:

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
                
                # 1. 주식 매매 본거래 기록
                con.execute("""
                    INSERT INTO trades (date, ticker, action, quantity, price, amount_krw, memo)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (
                    trade_date.isoformat(), final_ticker, action,
                    quantity, price_usd, amount_krw, final_memo
                ))
                
                # 2. [Auto-CASH Sync] 현금 연동 기록 몰래 추가
                cash_action = "SELL" if action == "BUY" else "BUY"
                cash_qty_usd = quantity * price_usd
                auto_cash_memo = f"[자동현금동기화] {final_ticker} {action} ({type_tag})"
                
                con.execute("""
                    INSERT INTO trades (date, ticker, action, quantity, price, amount_krw, memo)
                    VALUES (?, 'CASH', ?, ?, 1.0, ?, ?)
                """, (
                    trade_date.isoformat(), cash_action, cash_qty_usd, amount_krw, auto_cash_memo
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
                    _notify(f"✅ 저장 완료 + 기어 업데이트: {action} {final_ticker} {quantity}주 @ ${price_usd}", icon="✅")
                else:
                    _notify(f"✅ 저장 완료: {action} {final_ticker} {quantity}주 @ ${price_usd} ({trade_date})", icon="✅")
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
                _notify(f"✅ 현금 기록 완료: {cash_type} {krw_val:,.0f}원", icon="✅")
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
                
                # 1. 위성 계좌 본거래 기록
                sat_clean_ticker = sat_ticker.strip().upper()
                con.execute("""
                    INSERT INTO trades (date, ticker, action, quantity, price, amount_krw, memo)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (
                    sat_date.isoformat(),
                    sat_clean_ticker,
                    sat_action,
                    sat_quantity, sat_price, sat_amount_krw,
                    f"[SATELLITE] {sat_memo}"
                ))
                
                # 2. [Auto-CASH Sync] 현금 연동 기록 몰래 추가
                sat_cash_action = "SELL" if sat_action == "BUY" else "BUY"
                sat_cash_qty_usd = sat_quantity * sat_price
                sat_auto_cash_memo = f"[자동현금동기화] 위성({sat_clean_ticker}) {sat_action}"
                
                con.execute("""
                    INSERT INTO trades (date, ticker, action, quantity, price, amount_krw, memo)
                    VALUES (?, 'CASH', ?, ?, 1.0, ?, ?)
                """, (
                    sat_date.isoformat(), sat_cash_action, sat_cash_qty_usd, sat_amount_krw, sat_auto_cash_memo
                ))
                
                con.commit()
                con.close()
                _notify(f"✅ 위성 매매 저장: {sat_action} {sat_ticker} {sat_quantity}주 @ ${sat_price}", icon="✅")
                st.rerun()

    st.markdown("---")

    # ══════════════════════════════════════════
    # ④ 매매 기록 테이블
    # ══════════════════════════════════════════

    st.subheader("📋 매매 기록")

    # 필터 — 1행: 구분/매수매도/최근, 2행: 날짜 범위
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

    col_d1, col_d2 = st.columns(2)
    with col_d1:
        filter_date_from = st.date_input("시작 날짜", value=None, key="t1_date_from")
    with col_d2:
        filter_date_to   = st.date_input("종료 날짜", value=None, key="t1_date_to")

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

        if filter_date_from:
            where_clauses.append("date >= ?")
            params.append(filter_date_from.isoformat())
        if filter_date_to:
            where_clauses.append("date <= ?")
            params.append(filter_date_to.isoformat())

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

    # -----------------------------------------------------------------
    # v4.31 신규: 매매 기록 관리 (수정/삭제 통합 패널)
    # -----------------------------------------------------------------
    st.markdown("---")

    with st.expander("⚙️ 매매 기록 수정 및 삭제 (Control Panel)"):
        from database import get_connection, delete_trade, update_trade
        import pandas as pd

        # 필터
        cp_col1, cp_col2, cp_col3, cp_col4 = st.columns(4)
        with cp_col1:
            cp_ticker = st.text_input("티커 검색", placeholder="예: QQQ", key="cp_ticker")
        with cp_col2:
            cp_action = st.selectbox("매수/매도", ["전체", "BUY", "SELL"], key="cp_action")
        with cp_col3:
            cp_date_from = st.date_input("시작 날짜", value=None, key="cp_date_from")
        with cp_col4:
            cp_date_to   = st.date_input("종료 날짜", value=None, key="cp_date_to")

        try:
            cp_where = []
            cp_params = []
            if cp_ticker.strip():
                cp_where.append("ticker = ?")
                cp_params.append(cp_ticker.strip().upper())
            if cp_action != "전체":
                cp_where.append("action = ?")
                cp_params.append(cp_action)
            if cp_date_from:
                cp_where.append("date >= ?")
                cp_params.append(cp_date_from.isoformat())
            if cp_date_to:
                cp_where.append("date <= ?")
                cp_params.append(cp_date_to.isoformat())
            cp_where_sql = ("WHERE " + " AND ".join(cp_where)) if cp_where else ""

            con = get_connection()
            df_for_edit = pd.read_sql(
                f"SELECT rowid AS trade_id, date, action, ticker, quantity, price, amount_krw FROM trades {cp_where_sql} ORDER BY date DESC LIMIT 200",
                con, params=cp_params if cp_params else None
            )
            con.close()

            if not df_for_edit.empty:
                st.caption(f"{len(df_for_edit)}건 조회됨")
                # 선택 옵션 생성
                options = df_for_edit.apply(
                    lambda x: f"[{x['trade_id']}] {x['date']} | {x['action']} | {x['ticker']} | {x['quantity']}주",
                    axis=1
                ).tolist()

                selected_trade = st.selectbox("🎯 수정 또는 삭제할 기록을 선택하세요", options)
                
                # ✅ 버그 완벽 해결: [123] 형태에서 123만 정확히 추출 (리스트 에러 방지)
                target_rowid = int(selected_trade.split("]")[0].replace("[", ""))
                
                # ✅ 버그 완벽 해결: .iloc 뒤에 [0] 추가하여 정확한 1개 행 추출
                target_data = df_for_edit[df_for_edit['trade_id'] == target_rowid].iloc[0]
                
                st.markdown("##### 📝 데이터 수정")
                
                # ✅ CASH(현금) 여부 판별
                is_cash = (str(target_data['ticker']).upper() == "CASH")
                
                col1, col2, col3 = st.columns(3)
                
                with col1:
                    edit_date = st.text_input("날짜 (YYYY-MM-DD)", str(target_data['date']))
                    if is_cash:
                        action_list_cash = ["입금 (BUY)", "출금 (SELL)"]
                        idx = 0 if str(target_data['action']) == "BUY" else 1
                        sel_action = st.selectbox("구분", action_list_cash, index=idx)
                        edit_action = "BUY" if "입금" in sel_action else "SELL"
                    else:
                        action_list = ["BUY", "SELL"]
                        idx = action_list.index(str(target_data['action'])) if str(target_data['action']) in action_list else 0
                        edit_action = st.selectbox("구분 (Action)", action_list, index=idx)
                        
                with col2:
                    edit_ticker = st.text_input("티커", str(target_data['ticker']), disabled=is_cash)
                    if is_cash:
                        edit_quantity = st.number_input("달러 금액 ($)", value=float(target_data['quantity']), step=10.0, format="%.2f")
                    else:
                        edit_quantity = st.number_input("수량 (주)", value=float(target_data['quantity']), step=0.0001, format="%.4f")
                        
                with col3:
                    if is_cash:
                        edit_price = 1.0  # 현금은 단가 1.0 고정
                        qty_c = float(target_data['quantity'])
                        amt_c = float(target_data['amount_krw'])
                        ex_rate = (amt_c / qty_c) if qty_c > 0 else 1500.0
                        st.text_input("당시 적용 환율 (참고용)", value=f"{ex_rate:,.2f} 원/$", disabled=True)
                        edit_amount = st.number_input("투입된 원화 총액 (원)", value=float(target_data['amount_krw']), step=1000.0)
                    else:
                        edit_price = st.number_input("체결 단가 ($)", value=float(target_data['price']), step=1.0, format="%.2f")
                        edit_amount = st.number_input("투입 원화 금액 (원)", value=float(target_data['amount_krw']), step=1000.0)

                # --- v4.31: 매매 유형 및 메모 수정 필드 추가 ---
                st.markdown("---")
                con_m = get_connection()
                # rowid를 사용하여 정확한 메모 조회
                existing_memo = con_m.execute("SELECT memo FROM trades WHERE rowid=?", (target_rowid,)).fetchone()[0] or ""
                con_m.close()

                col_m1, col_m2 = st.columns([1, 2])
                with col_m1:
                    edit_type = st.selectbox("매매 유형", ["INVEST", "REBAL", "REPLACE"], 
                                             index=2 if "REPLACE" in existing_memo else (1 if "REBAL" in existing_memo else 0))
                with col_m2:
                    edit_memo_text = st.text_input("메모 내용", value=existing_memo.replace("[INVEST]","").replace("[REBAL]","").replace("[REPLACE]","").strip())

                st.markdown("<br>", unsafe_allow_html=True)
                
                col_btn1, col_btn2 = st.columns(2)
                
                with col_btn1:
                    if st.button("💾 위 내용으로 덮어쓰기 (수정)", use_container_width=True):
                        # 최종 메모 생성 (유형 태그 결합)
                        final_memo = f"[{edit_type}] {edit_memo_text}".strip()

                        # database.py의 update_trade 함수에 final_memo 전달
                        if update_trade(target_rowid, edit_date, edit_action, edit_ticker, edit_quantity, edit_price, edit_amount, final_memo):
                            _notify(f"✅ ID {target_rowid} 수정 완료", icon="✅")
                            st.rerun()
                        else:
                            st.error("수정에 실패했습니다.")

                with col_btn2:
                    del_chk = st.checkbox(
                        "삭제 확인 (되돌릴 수 없음)",
                        key=f"del_trade_confirm_{target_rowid}"
                    )
                    if st.button(
                        "🗑️ 영구 삭제",
                        type="primary",
                        use_container_width=True,
                        disabled=not del_chk,
                    ):
                        if delete_trade(target_rowid):
                            _notify(f"🗑️ ID {target_rowid} 삭제 완료", icon="⚠️")
                            st.rerun()
                        else:
                            st.error("삭제에 실패했습니다.")
                    
                    # --- v4.31 신규: 일지 작성 및 탭 강제 이동 ---
                    st.markdown("---")
                    if st.button("🚀 이 매매 기록으로 지금 바로 일지 작성하기", use_container_width=True, type="secondary"):
                        # 1. 일지 탭으로 넘길 데이터 세팅
                        st.session_state["journal_prefill_trades"] = [target_rowid]
                        
                        # ✅ v4.31 핵심 수정: 위젯의 고유 키값을 직접 변경하여 조종간을 강제로 꺾음
                        st.session_state["nav_bar"] = "📓 투자 일지"
                        st.session_state["active_tab"] = "📓 투자 일지"
                        
                        # 2. 앱 재실행하여 화면 전환
                        st.rerun()
            else:
                st.info("조회된 매매 기록이 없습니다.")
                
        except Exception as e:
            st.error(f"매매 기록 관리 로드 실패: {e}")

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
# Tab 2: 투자 일지 (v4.4 — 일간/주간 추가, 유형별 동적 폼)
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

elif is_tab2:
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

    # v4.4: daily/weekly 추가, trade는 맨 끝으로
    TYPE_KR = {
        "daily":     "📅 일간 시장 일지",
        "weekly":    "📆 주간 리뷰",
        "monthly":   "🗓️ 월간 리뷰",
        "quarterly": "📊 분기 리뷰",
        "semi":      "📈 반기 리뷰",
        "annual":    "🏆 연간 리뷰",
        "trade":     "🔖 매매 일지",
    }

    # 유형별 폼 필드 라벨 (label, placeholder, height)
    # v4.4: 실제 사용 폼(01~05.txt) 기반 PART 구조로 전면 교체
    # body TEXT 컬럼에 JSON 저장: [{"part":"PART1","label":"...","content":"..."}]
    FORM_LABELS = {
        "daily": [
            ("⚙️ PART 1. 거시 경제 및 유동성",
             "성장/물가: 샴룰, ISM, 구리/금 비율, 기대인플레 등 주요 지표. 유동성: TNX, DXY, 환율 등",
             120),
            ("🌊 PART 2. 금융 스트레스 & 테일 리스크",
             "변동성 삼각(VIX, MOVE, SKEW) 비교 분석. 신용 스프레드(HY/IG) 변동.",
             100),
            ("🔍 PART 3. 주식 시장 내부 지형 & 심리",
             "대형주 쏠림도(RSP vs SPY), 소형가치주(AVUV) 승자 판독. 풋콜 비율, GRID 극단값.",
             100),
            ("🛡️ PART 4. 자산군 상관관계 일간 점검",
             "채권 방어력(RSSB, EDV) 무력화 징후. 대안자산(KMLM, CTA, RSST) 쿠션 역할.",
             100),
            ("⚡ PART 5. 트리거 발동 & 오늘의 액션",
             "추세 이탈(QQQ 20/60/120일선) 여부. 시스템 격발 여부. 당일 Action Plan: 🟢유지/🟡관찰/🔴대응",
             120),
            ("📰 PART 6. 핵심 뉴스 및 인과관계",
             "오늘 핵심 뉴스가 특정 자산군/매크로 지표에 미친 영향을 명확히 매칭.",
             80),
            ("🛠️ PART 7. 데일리 시스템 미세 진단",
             "현재 위험 기준(Trigger)과 시장 체감 사이 괴리가 느껴지는 수치 1줄 기록 (주간 리뷰 참고용).",
             60),
            ("🛠️ PART 8. 사령관 리뷰",
             "사령관 직접 작성.",
             100),
        ],
        "weekly": [
            ("🛑 PART 1. 주간 사후 복기 (평점: __/100)",
             "🎯 종합 평점. 🟢 적중·방어 성공. 🔴 오류·맹점. 🧠 트레이딩 심리 평가.",
             120),
            ("📈 PART 2. 주간 모멘텀 & 추세 점검",
             "핵심 자산 이평선(QQQ, EDV 20/60일선). VIX·MOVE 주간 평균 변화율. PC비율·GRID 추이.",
             100),
            ("🛡️ PART 3. 단기 방어선 작동 평가",
             "하방 압력 시 비상관 자산(CTA, KMLM) 쿠션 역할 수행 여부. 발동된 기계적 알림 상태.",
             100),
            ("🔮 PART 4. 차주 시나리오 & 액션 플랜",
             "다음 주 핵심 이벤트(CPI, 파월 발언 등). 주간 전술 지침: 헷지유지/비중확대/관망.",
             100),
            ("🛠️ PART 5. 시스템 & 알고리즘 업데이트",
             "잦은 휩쏘 유발 단기 지표가 있다면 임계값 조정 제안. (예: 풋콜 비율 경계 수치 조정)",
             80),
            ("🛠️ PART 6. 사령관 리뷰",
             "사령관 직접 작성.",
             100),
        ],
        "monthly": [
            ("🛑 PART 1. 월간 사후 복기 (평점: __/100)",
             "🎯 월간 평점. 🟢 시나리오 적중. 🔴 기회비용·맹점. 🧠 심리·실행력(기계적 리밸런싱 완료 여부).",
             120),
            ("🌍 PART 2. 매크로 펀더멘털 & 레짐 이동",
             "성장: SAHM룰, ISM PMI, 구리/금 비율. 물가/유동성: T10YIE, DXY, 실질금리. 👉 현재 매크로 레짐 선고.",
             100),
            ("⚡ PART 3. 위험 자산 상관관계 & 방어력",
             "주식-채권(RSSB) 1M vs 3M 롤링 상관계수 비교 (구조적 붕괴 여부). KMLM·RSST 월간 방어 기여도.",
             100),
            ("🔮 PART 4. 1~3개월 시나리오 & 월간 리밸런싱",
             "향후 3개월 Base/Risk 시나리오. 타겟 자산 비중 조정 및 현금(SGOV 등) 확보율.",
             100),
            ("🛠️ PART 5. 시스템 & 알고리즘 업데이트",
             "신규 지표 추가 제안. 샴룰·구리금 비율 등 거시 지표의 경계/위험 기준치 수정 제안.",
             80),
            ("🛠️ PART 6. 사령관 리뷰",
             "사령관 직접 작성.",
             100),
        ],
        "quarterly": [
            ("🛑 PART 1. 분기 시스템 사후 복기 (평점: __/100)",
             "🎯 종합 평점. 🟢 전략적 승리. 🔴 전략적 패배. 🧠 분기 운용 철학: 규칙 준수 vs 내러티브에 휩쓸림.",
             120),
            ("🏛️ PART 2. 매크로 스토리 & 통화정책 결산",
             "연준 스탠스 진단(점도표 변화, T10Y2Y 괴리). 분기 메가 테마(AI 고도화, 금리 인하 지연 등).",
             100),
            ("🔍 PART 3. 주식 시장 내부 지형도 심층 진단",
             "질적 건전성: RSP vs SPY 분기 추세. AVUV vs SPY 승자 판독. SKEW·GRID 분기 평균 극단값.",
             100),
            ("🔮 PART 4. 전략적 자산 배분(SAA) 조정",
             "분기별 승자/패자 자산 평가에 따른 다음 분기 Base Allocation 재설정. 주식/장기채/비상관 타겟 비율.",
             100),
            ("🛠️ PART 5. 시스템 & 알고리즘 업데이트",
             "내부 지형 지표 룰 개정: 대형주 과열 기준(RSP/SPY 이격도), 옵션 심리 지표 트리거값 재조정 사유 및 결과.",
             80),
            ("🛠️ PART 6. 사령관 리뷰",
             "사령관 직접 작성.",
             100),
        ],
        "semi": [
            ("🛑 PART 1. 반기 시스템 사후 복기 (평점: __/100)",
             "🎯 반기 평점. 🟢 전략적 승리. 🔴 구조적 실패. 🧠 시스템 신뢰도 점검.",
             120),
            ("🌍 PART 2. 반기 매크로 회고 & 레짐 변화",
             "반기 동안의 경제 사이클 이동 경로. 주요 거시 패러다임 변화 및 지정학 영향.",
             100),
            ("⚡ PART 3. 자산 상관관계 & 포트폴리오 방어력",
             "반기 롤링 상관계수 결산. 비상관 자산(KMLM, CTA, 금)의 반기 헷징 성적표.",
             100),
            ("🔮 PART 4. 하반기/내년 상반기 전략 & 자산 배분",
             "향후 6개월 Base/Bull/Bear 시나리오. 자산군별 타겟 비중 및 리스크 예산 재설정.",
             100),
            ("🛠️ PART 5. 시스템 & 알고리즘 업데이트",
             "반기 성과 기반 지표·룰 개정. 위험 임계값(VIX, 샴룰 등) 수치 재조정 제안.",
             80),
            ("🛠️ PART 6. 사령관 리뷰",
             "사령관 직접 작성.",
             100),
        ],
        "annual": [
            ("🛑 PART 1. 연간 시스템 전면 감사 (평점: __/100)",
             "🎯 총평·평점. 🟢 시스템이 살려낸 치명적 위기. 🔴 구조적 결함. 🧠 알고리즘 100% 신뢰 여부.",
             140),
            ("🌍 PART 2. 거시경제 회고 & 부채 사이클 위치",
             "글로벌 장기 부채 사이클 위치(팽창/수축/스태그플레이션). 연간 패러다임 시프트.",
             100),
            ("⚡ PART 3. 장기 상관관계 최종 선고 (60/40 Audit)",
             "1년 롤링 상관계수 결산: 주식-채권 동조화 진단. 리스크 패리티(KMLM, CTA, 금) 헷징 성과.",
             100),
            ("🔮 PART 4. 내년도 메가트렌드 시나리오 & 목표 비중",
             "내년 핵심 3대 시나리오(Base/Bull/Bear). 자산군별 최종 타겟 비중 및 운용 원칙 재수립.",
             100),
            ("🛠️ PART 5. 시스템 아키텍처 개편 계획",
             "❌ 알고리즘 삭제/폐기. ➕ 신규 지표 편입. ⚠️ 핵심 트리거 전면 재수립(VIX, 샴룰, 환율 임계값 수치화).",
             120),
            ("🛠️ PART 6. 사령관 리뷰",
             "사령관 직접 작성.",
             120),
        ],
        "trade": [
            ("🎯 매매 의도 / 작성 배경", "왜 이 매매를 했나요? 어떤 신호나 근거가 있었나요?", 80),
            ("📐 예상 효과 / 목표",      "무엇을 기대했나요? 목표 수익률이나 방어 목적은?", 80),
            ("📊 실제 결과 (나중에 채워도 됨)", "결과는 어땠나요? 목표 대비 실제 성과는?", 80),
            ("⚠️ 발견된 오류 / 실수",   "실수나 오류가 있었다면? 시스템을 어겼나요?", 60),
            ("💡 교훈 / 다음에 다를 점", "다음엔 어떻게 할 건가요?", 60),
        ],
    }

    def _get_labels(rtype: str) -> list:
        """유형에 맞는 폼 라벨 리스트 반환."""
        return FORM_LABELS.get(rtype, FORM_LABELS["trade"])

    # ── 정기 리뷰 현황 (항상 상단 표시) ──────────
    try:
        con = get_connection()
        df_rv = pd.read_sql_query("""
            SELECT review_type, COUNT(*) as cnt, MAX(date) as last_date
            FROM trade_journal
            WHERE review_type IN ('daily','weekly','monthly','quarterly','semi','annual')
            GROUP BY review_type
        """, con)
        con.close()
        if not df_rv.empty:
            _warn_days = {"daily": 2, "weekly": 8, "monthly": 35,
                          "quarterly": 95, "semi": 185, "annual": 370}
            _today_rv = date.today()
            with st.expander("📊 정기 리뷰 현황", expanded=False):
                _cols = st.columns(len(df_rv))
                for _i, (_, _row) in enumerate(df_rv.iterrows()):
                    _elapsed = (_today_rv - pd.to_datetime(_row["last_date"]).date()).days
                    _warn = _warn_days.get(_row["review_type"], 999)
                    _icon = "⚠️" if _elapsed > _warn else "✅"
                    with _cols[_i]:
                        st.metric(
                            label=f"{_icon} {TYPE_KR.get(_row['review_type'], _row['review_type'])}",
                            value=f"{_elapsed}일 경과",
                            delta=f"총 {int(_row['cnt'])}건 | {str(_row['last_date'])[:10]}",
                            delta_color="off"
                        )
    except Exception:
        pass

    # v4.4: 탭 2개로 통합 — 새 일지 작성(모든 유형) / 일지 목록
    journal_tab = st.radio(
        "보기",
        ["✍️ 새 일지 작성", "📋 일지 목록"],
        horizontal=True,
        key="t2_mode"
    )

    # ── 새 일지 작성 ──────────────────────────
    if journal_tab == "✍️ 새 일지 작성":
        st.markdown("**새 투자 일지 작성**")

        # v4.4: 유형 선택을 폼 밖에서 먼저 해야 동적 폼 가능
        col1, col2, col3 = st.columns(3)
        with col1:
            j_date = st.date_input("날짜", value=date.today(), key="j_date_input")
        with col2:
            j_ticker = st.text_input("연관 티커 (없으면 공백)", key="j_ticker_input")
        with col3:
            j_type = st.selectbox(
                "일지 유형",
                list(TYPE_KR.keys()),
                format_func=lambda x: TYPE_KR.get(x, x),
                key="j_type_selector"
            )

        # 유형에 맞는 라벨 로드
        labels = _get_labels(j_type)

        # 유형별 안내 배너
        type_info = {
            "daily":     "📅 **일간 시장 일지** — 매일 시장을 관찰하고 인사이트를 쌓는 공간입니다.",
            "weekly":    "📆 **주간 리뷰** — 한 주를 돌아보고 다음 주 전략을 정리합니다.",
            "trade":     "🔖 **매매 일지** — 매매 결정의 근거와 결과, 교훈을 기록합니다.",
            "monthly":   "🗓️ **월간 리뷰** — 한 달을 총결산하고 다음 달 방향을 정립합니다.",
            "quarterly": "📊 **분기 리뷰** — 분기 성과를 전략 관점에서 검토합니다.",
            "semi":      "📈 **반기 리뷰** — 반년 흐름을 보고 시스템을 점검합니다.",
            "annual":    "🏆 **연간 리뷰** — 한 해 전체를 되돌아보고 다음 해를 계획합니다.",
        }
        st.info(type_info.get(j_type, ""))

        with st.form("form_journal"):
            # KIP 태그
            j_tags = st.multiselect(
                "🏷️ KIP 태그 (복수 선택 가능)",
                KIP_TAGS,
                help="Key Insight Point — 나중에 검색·필터링에 활용됩니다."
            )

            # 매매 일지에만 관련 매매 연결 표시
            j_linked_ids = []
            if j_type == "trade":
                st.markdown("---")
                st.markdown("##### 🔗 관련 매매 연결")
                con = get_connection()
                recent_trades_df = pd.read_sql("""
                    SELECT rowid AS trade_id, date, ticker, action
                    FROM trades ORDER BY date DESC LIMIT 100
                """, con)
                con.close()
                trade_options = []
                if not recent_trades_df.empty:
                    trade_options = recent_trades_df.apply(
                        lambda x: f"[{x['trade_id']}] {x['date']} | {x['ticker']} {x['action']}",
                        axis=1
                    ).tolist()
                prefilled_ids = st.session_state.get("journal_prefill_trades", [])
                default_sel = []
                if prefilled_ids and trade_options:
                    default_sel = [opt for opt in trade_options
                                   if int(opt.split(']')[0].replace('[', '')) in prefilled_ids]
                ms_key = f"journal_trades_sync_{prefilled_ids}"
                j_linked = st.multiselect(
                    "🔗 이 일지와 관련된 매매를 선택하세요",
                    options=trade_options,
                    default=default_sel,
                    key=ms_key
                )
                j_linked_ids = [int(opt.split(']')[0].replace('[', '')) for opt in j_linked]

            st.markdown("---")

            # v4.4: 유형별 동적 필드 (PART 수 가변)
            fields = [
                st.text_area(lbl, height=ht, placeholder=ph)
                for lbl, ph, ht in labels
            ]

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

            submitted = st.form_submit_button("💾 일지 저장", use_container_width=True)

            if submitted:
                try:
                    # body: 모든 PART를 JSON으로 저장
                    body_parts = [
                        {"part": f"PART{i+1}", "label": lbl, "content": content}
                        for i, ((lbl, _, _), content) in enumerate(zip(labels, fields))
                    ]
                    body_json = json.dumps(body_parts, ensure_ascii=False)
                    # 레거시 컬럼: 처음 5개 PART 매핑 (없으면 빈 문자열)
                    _f = fields + [""] * 5
                    con = get_connection()
                    con.execute("""
                        INSERT INTO trade_journal
                        (date, ticker, review_type, tags, linked_trades, intent, expected,
                         market_context, actual_result, error_found, lesson, body)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        j_date.isoformat(),
                        j_ticker.upper() or None,
                        j_type,
                        json.dumps(j_tags, ensure_ascii=False),
                        json.dumps(j_linked_ids),
                        _f[0], _f[1],
                        market_ctx,
                        _f[2], _f[3], _f[4],
                        body_json,
                    ))
                    con.commit()
                    con.close()
                    st.session_state.pop("journal_prefill_trades", None)
                    _notify(f"✅ 일지 저장 완료 ({j_date} / {TYPE_KR.get(j_type, j_type)})", icon="✅")
                    st.rerun()
                except Exception as e:
                    st.error(f"저장 실패: {e}")

    # ── 일지 목록 ──────────────────────────────
    elif journal_tab == "📋 일지 목록":
        st.markdown("**투자 일지 목록**")

        col_f1, col_f2, col_f3, col_f4 = st.columns(4)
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
        with col_f3:
            date_from = st.date_input(
                "시작 날짜",
                value=None,
                key="t2_date_from"
            )
        with col_f4:
            date_to = st.date_input(
                "종료 날짜",
                value=None,
                key="t2_date_to"
            )

        try:
            con = get_connection()
            where_clauses = []
            params = []
            if type_filter != "전체":
                where_clauses.append("review_type = ?")
                params.append(type_filter)
            if date_from:
                where_clauses.append("date >= ?")
                params.append(date_from.isoformat())
            if date_to:
                where_clauses.append("date <= ?")
                params.append(date_to.isoformat())
            where_sql = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""
            df_j = pd.read_sql_query(
                f"""SELECT id, date, ticker, review_type, tags, intent, body, created_at
                    FROM trade_journal {where_sql}
                    ORDER BY date DESC LIMIT 200""",
                con, params=params if params else None
            )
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
                # ── 미리보기: body PART1 우선, 없으면 intent fallback ──
                def _make_preview(row):
                    try:
                        body_raw = row.get("body") or ""
                        if body_raw:
                            parts = json.loads(body_raw)
                            text = parts[0].get("content", "") if parts else ""
                        else:
                            text = row.get("intent") or ""
                        text = (text or "").strip().replace("\n", " ")
                        return text[:75] + "…" if len(text) > 75 else (text or "-")
                    except Exception:
                        return (row.get("intent") or "-")[:75]

                df_j["미리보기"] = df_j.apply(_make_preview, axis=1)

                # 태그 표시 가공
                def _format_tags(tags_json):
                    try:
                        tags = json.loads(tags_json or "[]")
                        return " ".join(tags) if tags else "-"
                    except:
                        return "-"

                df_j["tags"]        = df_j["tags"].apply(_format_tags)
                df_j["review_type"] = df_j["review_type"].map(lambda x: TYPE_KR.get(x, x))
                df_j["ticker"]      = df_j["ticker"].fillna("")

                df_show = df_j[["id", "date", "review_type", "ticker", "tags", "미리보기", "created_at"]].copy()
                df_show.columns = ["ID", "날짜", "유형", "티커", "태그", "미리보기", "작성일"]
                # 작성일 짧게
                df_show["작성일"] = df_show["작성일"].str[:10]

                st.dataframe(df_show, use_container_width=True, hide_index=True)
                st.caption(f"총 {len(df_show)}건")

                # --- v4.32 업그레이드: 일지 관리(수정/삭제) Control Panel ---
                st.markdown("---")
                with st.expander("🛠️ 일지 상세 보기 및 편집/삭제", expanded=False):
                    # 필터 먼저
                    ef_col1, ef_col2, ef_col3, ef_col4 = st.columns(4)
                    with ef_col1:
                        ef_type = st.selectbox(
                            "유형 필터",
                            ["전체"] + list(TYPE_KR.keys()),
                            format_func=lambda x: "전체" if x == "전체" else TYPE_KR.get(x, x),
                            key="ef_type_filter"
                        )
                    with ef_col2:
                        ef_tag = st.selectbox("태그 필터", ["전체"] + KIP_TAGS, key="ef_tag_filter")
                    with ef_col3:
                        ef_date_from = st.date_input("시작 날짜", value=None, key="ef_date_from")
                    with ef_col4:
                        ef_date_to = st.date_input("종료 날짜", value=None, key="ef_date_to")

                    con_e = get_connection()
                    ef_where = []
                    ef_params = []
                    if ef_type != "전체":
                        ef_where.append("review_type = ?")
                        ef_params.append(ef_type)
                    if ef_date_from:
                        ef_where.append("date >= ?")
                        ef_params.append(ef_date_from.isoformat())
                    if ef_date_to:
                        ef_where.append("date <= ?")
                        ef_params.append(ef_date_to.isoformat())
                    ef_where_sql = ("WHERE " + " AND ".join(ef_where)) if ef_where else ""
                    df_all_j = pd.read_sql_query(
                        f"SELECT id, date, ticker, review_type, tags FROM trade_journal {ef_where_sql} ORDER BY date DESC",
                        con_e, params=ef_params if ef_params else None
                    )
                    con_e.close()

                    # 태그 필터 (in-memory)
                    if ef_tag != "전체" and not df_all_j.empty:
                        df_all_j = df_all_j[df_all_j["tags"].apply(
                            lambda t: ef_tag in json.loads(t or "[]") if t else False
                        )]

                    if not df_all_j.empty:
                        # 선택용 옵션 생성
                        edit_opts = df_all_j.apply(lambda x: f"[{x['id']}] {x['date']} | {x['ticker'] if x['ticker'] else '-'} ({TYPE_KR.get(x['review_type'], x['review_type'])})", axis=1).tolist()
                        target_label = st.selectbox("🎯 열람 또는 편집할 일지를 선택하세요", options=["-- 선택하세요 --"] + edit_opts)

                        if target_label != "-- 선택하세요 --":
                            # ID 추출 (버그 수정 완료)
                            target_id = int(target_label.split(']')[0].replace('[', ''))
                            
                            con_s = get_connection()
                            target_row = pd.read_sql_query("SELECT * FROM trade_journal WHERE id = ?", con_s, params=(target_id,))
                            con_s.close()

                            if not target_row.empty:
                                target_data = target_row.iloc[0]
                                
                                # 유형을 먼저 읽어 동적 라벨 결정
                                e_type_current = target_data['review_type']
                                e_labels = _get_labels(e_type_current)

                                with st.form(f"edit_form_{target_id}"):
                                    st.info(f"📝 ID {target_id}번 | {TYPE_KR.get(e_type_current, e_type_current)}")
                                    e_col1, e_col2 = st.columns(2)
                                    with e_col1:
                                        e_date = st.date_input("날짜", value=pd.to_datetime(target_data['date']))
                                    with e_col2:
                                        e_ticker = st.text_input("티커", value=target_data['ticker'] if target_data['ticker'] else "")

                                    e_tags = st.multiselect("KIP 태그", KIP_TAGS, default=json.loads(target_data['tags'] or "[]"))

                                    st.markdown("---")

                                    # v4.4: body JSON 우선 로드, 없으면 레거시 5컬럼 fallback
                                    stored = []
                                    body_raw = target_data.get('body') or ""
                                    if body_raw:
                                        try:
                                            stored = [p.get("content", "") for p in json.loads(body_raw)]
                                        except Exception:
                                            stored = []
                                    if not stored:
                                        stored = [
                                            target_data.get('intent') or "",
                                            target_data.get('expected') or "",
                                            target_data.get('actual_result') or "",
                                            target_data.get('error_found') or "",
                                            target_data.get('lesson') or "",
                                        ]
                                    # PART 수에 맞게 패딩
                                    while len(stored) < len(e_labels):
                                        stored.append("")
                                    e_fields = [
                                        st.text_area(e_labels[i][0], value=stored[i], height=e_labels[i][2])
                                        for i in range(len(e_labels))
                                    ]

                                    # 매매 일지일 때만 연관 매매 표시
                                    new_linked_ids = []
                                    if e_type_current == "trade":
                                        saved_links = json.loads(target_data['linked_trades'] or "[]")
                                        st.markdown("🔗 **관련 매매 재연결 (최근 100건)**")
                                        con_t = get_connection()
                                        trade_df = pd.read_sql_query(
                                            "SELECT rowid AS t_id, date, ticker, action FROM trades ORDER BY date DESC LIMIT 100",
                                            con_t
                                        )
                                        con_t.close()
                                        trade_opts = trade_df.apply(
                                            lambda x: f"[{x['t_id']}] {x['date']} | {x['ticker']} {x['action']}", axis=1
                                        ).tolist()
                                        default_links = [opt for opt in trade_opts
                                                         if int(opt.split(']')[0].replace('[', '')) in saved_links]
                                        e_links = st.multiselect("연동할 매매 선택", options=trade_opts, default=default_links)
                                        new_linked_ids = [int(opt.split(']')[0].replace('[', '')) for opt in e_links]

                                    # 삭제 확인 체크박스
                                    e_del_confirm = st.checkbox(
                                        "🔴 삭제 확인 (되돌릴 수 없음)",
                                        key=f"del_journal_confirm_{target_id}"
                                    )

                                    st.markdown("<br>", unsafe_allow_html=True)
                                    eb1, eb2 = st.columns(2)
                                    with eb1:
                                        if st.form_submit_button("💾 수정 내용 저장", use_container_width=True):
                                            from database import update_journal
                                            # body JSON 재생성
                                            e_body_parts = [
                                                {"part": f"PART{i+1}", "label": e_labels[i][0], "content": e_fields[i]}
                                                for i in range(len(e_labels))
                                            ]
                                            e_body_json = json.dumps(e_body_parts, ensure_ascii=False)
                                            _ef = e_fields + [""] * 5
                                            if update_journal(
                                                target_id, e_date.isoformat(),
                                                e_ticker.upper() if e_ticker else None,
                                                e_type_current,
                                                json.dumps(e_tags, ensure_ascii=False),
                                                _ef[0], _ef[1], _ef[2], _ef[3], _ef[4],
                                                json.dumps(new_linked_ids),
                                                e_body_json
                                            ):
                                                _notify(f"✅ ID {target_id} 일지 수정 완료", icon="✅")
                                                st.rerun()
                                    with eb2:
                                        if st.form_submit_button("🗑️ 이 일지 영구 삭제", type="primary", use_container_width=True):
                                            if not e_del_confirm:
                                                st.error("삭제하려면 위 '삭제 확인' 체크박스를 먼저 체크해주세요.")
                                            else:
                                                from database import delete_journal
                                                if delete_journal(target_id):
                                                    _notify(f"🗑️ ID {target_id} 일지 삭제 완료", icon="⚠️")
                                                    st.rerun()
                    else:
                        st.info("작성된 일지가 없습니다.")

        except Exception as e:
            st.error(f"일지 로드 실패: {e}")


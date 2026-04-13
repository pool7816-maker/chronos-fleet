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
#   v4.2  2026-04-09  탭 구조 분리 + 투자일지 이전 + 현금/위성 섹션 추가
#   v4.31 2026-04-10  강제 탭 이동 시스템(Segmented Control) + 매매-일지 연동 최적화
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
                    st.toast(f"✅ 저장 완료 + 기어 업데이트: {action} {final_ticker} {quantity}주 @ ${price_usd}", icon="✅")
                else:
                    st.toast(f"✅ 저장 완료: {action} {final_ticker} {quantity}주 @ ${price_usd} ({trade_date})", icon="✅")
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
                st.toast(f"✅ 현금 기록 완료: {cash_type} {krw_val:,.0f}원", icon="✅")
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
                st.toast(f"✅ 위성 매매 저장: {sat_action} {sat_ticker} {sat_quantity}주 @ ${sat_price}", icon="✅")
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

    # -----------------------------------------------------------------
    # v4.31 신규: 매매 기록 관리 (수정/삭제 통합 패널)
    # -----------------------------------------------------------------
    st.markdown("---")

    with st.expander("⚙️ 매매 기록 수정 및 삭제 (Control Panel)"):
        from database import get_connection, delete_trade, update_trade
        import pandas as pd
        
        try:
            con = get_connection()
            df_for_edit = pd.read_sql(
                "SELECT rowid AS trade_id, date, action, ticker, quantity, price, amount_krw FROM trades ORDER BY date DESC LIMIT 50", 
                con
            )
            con.close()
            
            if not df_for_edit.empty:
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
                            st.toast(f"✅ ID {target_rowid} 수정 완료", icon="✅")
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
                            st.toast(f"🗑️ ID {target_rowid} 삭제 완료", icon="⚠️")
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

    # v4.4: daily/weekly 추가
    TYPE_KR = {
        "daily":     "📅 일간 시장 일지",
        "weekly":    "📆 주간 리뷰",
        "trade":     "🔖 매매 일지",
        "monthly":   "🗓️ 월간 리뷰",
        "quarterly": "📊 분기 리뷰",
        "semi":      "📈 반기 리뷰",
        "annual":    "🏆 연간 리뷰",
    }

    # 유형별 폼 필드 라벨 (label, placeholder, height)
    # DB 저장 컬럼: intent / expected / actual_result / error_found / lesson
    FORM_LABELS = {
        "daily": [
            ("📊 오늘의 시장 환경",    "지수·금리·환율 움직임 등 오늘의 주요 수치를 기록하세요.",     100),
            ("🧭 나의 판단 / 해석",    "오늘 시장 움직임을 어떻게 읽었나요?",                        100),
            ("💡 주목할 인사이트",     "새로 발견한 패턴이나 핵심 인사이트가 있다면?",               100),
            ("🗺️ 레짐과의 부합 여부", "현재 레짐(기어·VIX·MDD)과 오늘 시장이 일치했나요?",          60),
            ("📌 내일 관찰 포인트",    "내일 주시할 지표나 가격대는?",                               60),
        ],
        "weekly": [
            ("📈 주간 주요 변화",      "이번 주 시장·포트 주요 변화를 요약하세요.",                  100),
            ("🔄 레짐 변화 체크",      "레짐·기어·VIX 흐름에 변화가 있었나요?",                      80),
            ("⚔️ 핵심 매매 요약",      "이번 주 실행한 매매와 근거를 기록하세요.",                   100),
            ("📅 다음 주 전략",        "다음 주에 주시할 이벤트·전략 방향은?",                       80),
            ("💡 이번 주 교훈",        "이번 주에서 배운 것은?",                                     60),
        ],
        "trade": [
            ("🎯 매매 의도 / 작성 배경", "왜 이 매매를 했나요?",                                    80),
            ("📐 예상 효과 / 목표",      "무엇을 기대했나요?",                                       80),
            ("📊 실제 결과 (나중에 채워도 됨)", "결과는 어땠나요?",                                  80),
            ("⚠️ 발견된 오류 / 실수",   "실수나 오류가 있었다면?",                                   60),
            ("💡 교훈 / 다음에 다를 점", "다음엔 어떻게 할 건가요?",                                 60),
        ],
        "_periodic": [
            ("🌐 시장 환경 요약",       "기간 중 시장·거시 환경을 요약하세요.",                     120),
            ("⚖️ 전략 자기평가",        "내 전략은 이 기간에 잘 작동했나요?",                       100),
            ("🔖 주요 매매 평가",       "핵심 매매의 결과와 평가를 기록하세요.",                     100),
            ("📅 다음 기간 계획",       "다음 기간의 방향과 계획은?",                                80),
            ("💡 핵심 교훈",            "이 기간에서 가장 중요한 배움은?",                            60),
        ],
    }

    def _get_labels(rtype: str) -> list:
        """유형에 맞는 폼 라벨 리스트 반환."""
        if rtype in ("monthly", "quarterly", "semi", "annual"):
            return FORM_LABELS["_periodic"]
        return FORM_LABELS.get(rtype, FORM_LABELS["trade"])

    # v4.4: 탭 순서 변경 — 새 일지 → 정기 리뷰 → 일지 목록
    journal_tab = st.radio(
        "보기",
        ["✍️ 새 일지 작성", "🔍 정기 리뷰 작성", "📋 일지 목록"],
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

            # v4.4: 유형별 동적 필드
            fields = [
                st.text_area(labels[0][0], height=labels[0][2], placeholder=labels[0][1]),
                st.text_area(labels[1][0], height=labels[1][2], placeholder=labels[1][1]),
                st.text_area(labels[2][0], height=labels[2][2], placeholder=labels[2][1]),
                st.text_area(labels[3][0], height=labels[3][2], placeholder=labels[3][1]),
                st.text_area(labels[4][0], height=labels[4][2], placeholder=labels[4][1]),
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
                    con = get_connection()
                    con.execute("""
                        INSERT INTO trade_journal
                        (date, ticker, review_type, tags, linked_trades, intent, expected,
                         market_context, actual_result, error_found, lesson)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        j_date.isoformat(),
                        j_ticker.upper() or None,
                        j_type,
                        json.dumps(j_tags, ensure_ascii=False),
                        json.dumps(j_linked_ids),
                        fields[0], fields[1],
                        market_ctx,
                        fields[2], fields[3], fields[4],
                    ))
                    con.commit()
                    con.close()
                    st.session_state.pop("journal_prefill_trades", None)
                    st.toast(f"✅ 일지 저장 완료 ({j_date} / {TYPE_KR.get(j_type, j_type)})", icon="✅")
                    st.rerun()
                except Exception as e:
                    st.error(f"저장 실패: {e}")

    # ── 정기 리뷰 작성 ────────────────────────
    elif journal_tab == "🔍 정기 리뷰 작성":
        st.markdown("**정기 리뷰 현황 및 작성**")

        # 리뷰 현황 게이지
        try:
            con = get_connection()
            df_review = pd.read_sql_query("""
                SELECT review_type, COUNT(*) as count, MAX(date) as last_date
                FROM trade_journal
                WHERE review_type IN ('daily','weekly','monthly','quarterly','semi','annual')
                GROUP BY review_type
            """, con)
            con.close()

            warn_days = {
                "📅 일간 시장 일지": 2, "📆 주간 리뷰": 8,
                "🗓️ 월간 리뷰": 35, "📊 분기 리뷰": 95,
                "📈 반기 리뷰": 185, "🏆 연간 리뷰": 370,
            }
            today_d = date.today()

            if not df_review.empty:
                df_review["type_kr"] = df_review["review_type"].map(lambda x: TYPE_KR.get(x, x))
                df_review["last_date"] = pd.to_datetime(df_review["last_date"])
                df_review["경과일"] = df_review["last_date"].apply(
                    lambda x: (today_d - x.date()).days if pd.notna(x) else 9999
                )
                cols_g = st.columns(3)
                for i, (_, row) in enumerate(df_review.iterrows()):
                    w = warn_days.get(row["type_kr"], 999)
                    icon = "⚠️" if row["경과일"] > w else "✅"
                    with cols_g[i % 3]:
                        st.metric(
                            label=f"{icon} {row['type_kr']}",
                            value=f"{row['경과일']}일 경과",
                            delta=f"총 {int(row['count'])}건 | 마지막 {str(row['last_date'])[:10]}",
                            delta_color="off"
                        )
            else:
                st.info("아직 작성된 정기 리뷰가 없습니다.")
        except Exception as e:
            st.error(f"현황 로드 실패: {e}")

        st.markdown("---")

        # 정기 리뷰 작성 폼 (유형 선택 → 동적 폼)
        col_r1, col_r2, col_r3 = st.columns(3)
        with col_r1:
            review_type_m = st.selectbox(
                "리뷰 유형",
                ["daily", "weekly", "monthly", "quarterly", "semi", "annual"],
                format_func=lambda x: TYPE_KR.get(x, x),
                key="t2_review_type"
            )
        with col_r2:
            if review_type_m == "daily":
                r_date = st.date_input("날짜", value=date.today(), key="r_date")
            elif review_type_m == "weekly":
                # 주의 시작일 (월요일) 계산
                today_d2 = date.today()
                monday = today_d2 - timedelta(days=today_d2.weekday())
                r_date = st.date_input("주 시작일 (월요일)", value=monday, key="r_date")
            else:
                current_month = date.today().replace(day=1)
                review_months = [(current_month - timedelta(days=30*i)).strftime("%Y-%m") for i in range(8)]
                review_month_sel = st.selectbox("기준 월", review_months, key="t2_review_month")
                r_date = date.fromisoformat(review_month_sel + "-01")
        with col_r3:
            r_tags = st.multiselect("KIP 태그", KIP_TAGS, key="t2_mr_tags")

        r_labels = _get_labels(review_type_m)

        type_info_r = {
            "daily":     "📅 오늘 하루의 시장을 기록하세요. 매일 쌓인 일지가 후에 주·월간 리뷰의 원재료가 됩니다.",
            "weekly":    "📆 이번 주 흐름을 정리하고 다음 주를 준비하세요.",
            "monthly":   "🗓️ 이번 달 전략·매매·교훈을 총결산하세요.",
            "quarterly": "📊 분기 성과를 시스템 관점에서 검토하세요.",
            "semi":      "📈 반년 흐름을 보고 시스템을 점검·업그레이드하세요.",
            "annual":    "🏆 한 해를 마무리하고 다음 해 전략을 수립하세요.",
        }
        st.info(type_info_r.get(review_type_m, ""))

        with st.form("form_periodic_review"):
            r_fields = [
                st.text_area(r_labels[0][0], height=r_labels[0][2], placeholder=r_labels[0][1], key="rf0"),
                st.text_area(r_labels[1][0], height=r_labels[1][2], placeholder=r_labels[1][1], key="rf1"),
                st.text_area(r_labels[2][0], height=r_labels[2][2], placeholder=r_labels[2][1], key="rf2"),
                st.text_area(r_labels[3][0], height=r_labels[3][2], placeholder=r_labels[3][1], key="rf3"),
                st.text_area(r_labels[4][0], height=r_labels[4][2], placeholder=r_labels[4][1], key="rf4"),
            ]

            # 현재 레짐 스냅샷 자동 첨부
            try:
                con = get_connection()
                snap_r = con.execute(
                    "SELECT qqq_mdd, vix, macro_light, vix_weather, label FROM regime_log ORDER BY date DESC LIMIT 1"
                ).fetchone()
                con.close()
                r_market_ctx = json.dumps({
                    "qqq_mdd": snap_r[0], "vix": snap_r[1],
                    "macro_light": snap_r[2], "vix_weather": snap_r[3], "label": snap_r[4],
                }, ensure_ascii=False) if snap_r else "{}"
            except Exception:
                r_market_ctx = "{}"

            submitted_r = st.form_submit_button("💾 리뷰 저장", use_container_width=True)
            if submitted_r:
                if not any(f.strip() for f in r_fields):
                    st.error("내용을 최소 하나 이상 입력해주세요.")
                else:
                    try:
                        con = get_connection()
                        con.execute("""
                            INSERT INTO trade_journal
                            (date, ticker, review_type, tags, linked_trades, intent, expected,
                             market_context, actual_result, error_found, lesson)
                            VALUES (?, NULL, ?, ?, '[]', ?, ?, ?, ?, ?, ?)
                        """, (
                            r_date.isoformat(), review_type_m,
                            json.dumps(r_tags, ensure_ascii=False),
                            r_fields[0], r_fields[1], r_market_ctx,
                            r_fields[2], r_fields[3], r_fields[4],
                        ))
                        con.commit()
                        con.close()
                        st.toast(f"✅ {TYPE_KR.get(review_type_m)} 저장 완료 ({r_date})", icon="✅")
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

                # --- v4.32 업그레이드: 일지 관리(수정/삭제) Control Panel ---
                st.markdown("---")
                with st.expander("🛠️ 일지 상세 보기 및 편집/삭제", expanded=False):
                    con_e = get_connection()
                    # ID를 명확히 가져오기 위해 SQL 조회
                    df_all_j = pd.read_sql_query("SELECT id, date, ticker, review_type FROM trade_journal ORDER BY date DESC", con_e)
                    con_e.close()

                    if not df_all_j.empty:
                        # 선택용 옵션 생성
                        edit_opts = df_all_j.apply(lambda x: f"[{x['id']}] {x['date']} | {x['ticker'] if x['ticker'] else '전체'} ({TYPE_KR.get(x['review_type'], x['review_type'])})", axis=1).tolist()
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

                                    # v4.4: 유형별 동적 편집 필드
                                    stored = [
                                        target_data.get('intent') or "",
                                        target_data.get('expected') or "",
                                        target_data.get('actual_result') or "",
                                        target_data.get('error_found') or "",
                                        target_data.get('lesson') or "",
                                    ]
                                    e_fields = [
                                        st.text_area(e_labels[i][0], value=stored[i], height=e_labels[i][2])
                                        for i in range(5)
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
                                            if update_journal(
                                                target_id, e_date.isoformat(),
                                                e_ticker.upper() if e_ticker else None,
                                                e_type_current,
                                                json.dumps(e_tags, ensure_ascii=False),
                                                e_fields[0], e_fields[1], e_fields[2], e_fields[3], e_fields[4],
                                                json.dumps(new_linked_ids)
                                            ):
                                                st.toast(f"✅ ID {target_id} 일지 수정 완료", icon="✅")
                                                st.rerun()
                                    with eb2:
                                        if st.form_submit_button("🗑️ 이 일지 영구 삭제", type="primary", use_container_width=True):
                                            if not e_del_confirm:
                                                st.error("삭제하려면 위 '삭제 확인' 체크박스를 먼저 체크해주세요.")
                                            else:
                                                from database import delete_journal
                                                if delete_journal(target_id):
                                                    st.toast(f"🗑️ ID {target_id} 일지 삭제 완료", icon="⚠️")
                                                    st.rerun()
                    else:
                        st.info("작성된 일지가 없습니다.")

        except Exception as e:
            st.error(f"일지 로드 실패: {e}")


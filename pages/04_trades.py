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
from database import (
    get_connection, save_portfolio_holdings, save_action_log,
    save_broadcast, update_broadcast, delete_broadcast,
)
from config import DB_PATH, PORTFOLIO_TICKERS, TAX_RATE, TAX_DEDUCTION

# ── 방송 아카이브 상수 ─────────────────────────────────────────────────
BROADCAST_SOURCES = ["슈카", "박종훈", "기타"]

# 방송 주장과 연결 가능한 시스템 지표 목록
BROADCAST_INDICATORS = [
    # 선택 안 함
    "",
    # 변동성
    "VIX", "VXN", "MOVE", "SKEW",
    # 신용 스트레스
    "HY_SPREAD", "IG_SPREAD", "HY_IG_SPREAD", "STLFSI4",
    # 경기 사이클
    "SAHM_RULE", "T10Y2Y", "UMCSENT",
    # 금리
    "TNX", "T10YIE", "REAL_RATE",
    # 달러 / 환율
    "DXY", "USD/KRW",
    # 원자재 / 성장 선행
    "COPPER_GOLD_RATIO", "GOLD", "WTI",
    # 심리
    "GRID", "PC_EQUITY", "PC_TOTAL",
    # 지수
    "NDX", "INX", "RUT",
]

VERDICT_LABELS = {
    "pending": "🔄 보류",
    "correct": "✅ 맞음",
    "wrong":   "❌ 틀림",
}

# 모든 탭에서 공유 — 탭 블록 내부 선언 금지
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

# 신규 테이블 보장 (broadcast_log, prediction_verdict, review_settlement)
from database import init_new_tables, migrate_broadcast_log
init_new_tables()
migrate_broadcast_log()

# ══════════════════════════════════════════════
# v4.31 업그레이드: 세션 기반 네비게이션 (에러 없는 강제 이동)
# ══════════════════════════════════════════════

if "active_tab" not in st.session_state:
    st.session_state["active_tab"] = "📋 매매 입력 & 기록"

# 상단 네비게이션 바 (에러 방지를 위해 key 속성을 제거한 유연한 방식)
_TABS = [
    "📋 매매 입력 & 기록",
    "📓 투자 일지",
    "📺 방송 아카이브",
    "⚖️ 포트폴리오 현황",
    "📊 리뷰 결산",
]

selected_tab = st.segmented_control(
    "이동",
    options=_TABS,
    default=st.session_state["active_tab"],
    label_visibility="collapsed"
)

if selected_tab:
    st.session_state["active_tab"] = selected_tab

is_tab1 = (st.session_state["active_tab"] == _TABS[0])
is_tab2 = (st.session_state["active_tab"] == _TABS[1])
is_tab3 = (st.session_state["active_tab"] == _TABS[2])
is_tab5 = (st.session_state["active_tab"] == _TABS[3])
is_tab4 = (st.session_state["active_tab"] == _TABS[4])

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

    # ── 최신 원달러 환율 자동 조회 ──────────────────────────────────────
    # market_indicators 테이블에서 가장 최근 USD/KRW 값을 읽어 폼 기본값으로 사용
    _default_fx = 1400.0
    try:
        _fx_con = get_connection()
        _fx_row = _fx_con.execute(
            "SELECT value FROM market_indicators WHERE keyword='USD/KRW' ORDER BY date DESC LIMIT 1"
        ).fetchone()
        if _fx_row and _fx_row[0]:
            _default_fx = round(float(_fx_row[0]), 0)
        _fx_con.close()
    except Exception:
        pass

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

    # 신규투자 선택 시만 즉시 표시 (form 밖이므로 선택 즉시 반응)
    is_new_deposit = False
    if trade_type == "신규투자 — 입금한 돈 운용 (INVEST)":
        is_new_deposit = st.checkbox(
            "💰 이 매수가 외부 신규 입금 자금입니다 (BM 미러링용 현금입금 자동 생성)",
            value=True,
            help="체크 시 별도 현금 입금 기록 없이 BM이 자동으로 같은 금액을 매수합니다. "
                 "기존 SGOV/현금 재배치라면 체크 해제.",
        )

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
            fx_rate   = st.number_input("환율 (원/달러)", min_value=0.0, step=1.0, value=_default_fx)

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
                try:
                    # 1. 주식 매매 본거래 기록
                    con.execute("""
                        INSERT INTO trades (date, ticker, action, quantity, price, amount_krw, memo)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                    """, (
                        trade_date.isoformat(), final_ticker, action,
                        quantity, price_usd, amount_krw, final_memo
                    ))

                    # 2. [자동현금동기화] — 기존 현금 잔고 차감
                    cash_action = "SELL" if action == "BUY" else "BUY"
                    cash_qty_usd = quantity * price_usd
                    auto_cash_memo = f"[자동현금동기화] {final_ticker} {action} ({type_tag})"
                    con.execute("""
                        INSERT INTO trades (date, ticker, action, quantity, price, amount_krw, memo)
                        VALUES (?, 'CASH', ?, ?, 1.0, ?, ?)
                    """, (
                        trade_date.isoformat(), cash_action, cash_qty_usd, amount_krw, auto_cash_memo
                    ))

                    # 3. 신규 입금 체크 시 → [현금]입금 자동 생성 (BM 트리거)
                    if is_new_deposit and action == "BUY":
                        con.execute("""
                            INSERT INTO trades (date, ticker, action, quantity, price, amount_krw, memo)
                            VALUES (?, 'CASH', 'BUY', ?, 1.0, ?, ?)
                        """, (
                            trade_date.isoformat(), cash_qty_usd, amount_krw,
                            f"[현금]입금 | 신규투자 자동생성 ({final_ticker} {quantity}주)"
                        ))

                    con.commit()
                except Exception as _e:
                    con.rollback()
                    st.error(f"❌ 저장 실패 (롤백됨): {_e}")
                    con.close()
                    st.stop()
                finally:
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
            cash_fx         = st.number_input("환율", min_value=0.0, step=1.0, value=_default_fx, key="cash_fx")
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
    # ③ 위성 계좌 (Fun) 매매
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
            sat_fx    = st.number_input("환율", min_value=0.0, step=1.0, value=_default_fx, key="sat_fx")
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
                sat_clean_ticker = sat_ticker.strip().upper()
                con.execute("""
                    INSERT INTO trades (date, ticker, action, quantity, price, amount_krw, memo)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (
                    sat_date.isoformat(), sat_clean_ticker, sat_action,
                    sat_quantity, sat_price, sat_amount_krw,
                    f"[SATELLITE] {sat_memo}"
                ))
                sat_cash_action  = "SELL" if sat_action == "BUY" else "BUY"
                sat_cash_qty_usd = sat_quantity * sat_price
                con.execute("""
                    INSERT INTO trades (date, ticker, action, quantity, price, amount_krw, memo)
                    VALUES (?, 'CASH', ?, ?, 1.0, ?, ?)
                """, (
                    sat_date.isoformat(), sat_cash_action, sat_cash_qty_usd, sat_amount_krw,
                    f"[자동현금동기화] 위성({sat_clean_ticker}) {sat_action}"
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
            st.dataframe(styled, width='stretch', hide_index=True)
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
                    if st.button("💾 위 내용으로 덮어쓰기 (수정)", width='stretch'):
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
                        width='stretch',
                        disabled=not del_chk,
                    ):
                        if delete_trade(target_rowid):
                            _notify(f"🗑️ ID {target_rowid} 삭제 완료", icon="⚠️")
                            st.rerun()
                        else:
                            st.error("삭제에 실패했습니다.")
                    
                    # --- v4.31 신규: 일지 작성 및 탭 강제 이동 ---
                    st.markdown("---")
                    if st.button("🚀 이 매매 기록으로 지금 바로 일지 작성하기", width='stretch', type="secondary"):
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
            st.error(f"일지 로드 실패: {e}")

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Tab 3: 방송 아카이브
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

if is_tab3:
    st.subheader("📺 방송 아카이브")

    # ── 헬퍼: broadcast_log 조회 ───────────────────────────────────────
    def _broadcast_load(
        source_filter: str = "전체",
        date_from: str = "",
        date_to: str = "",
        tag_filter: str = "전체",
        verdict_filter: str = "전체",
    ) -> pd.DataFrame:
        """필터 조건에 맞는 broadcast_log 반환. 오류 시 빈 DataFrame."""
        try:
            where, params = [], []
            if source_filter != "전체":
                where.append("source = ?"); params.append(source_filter)
            if date_from:
                where.append("date >= ?"); params.append(date_from)
            if date_to:
                where.append("date <= ?"); params.append(date_to)
            if verdict_filter != "전체":
                where.append("verify_result = ?"); params.append(verdict_filter)
            where_sql = ("WHERE " + " AND ".join(where)) if where else ""
            con = get_connection()
            df = pd.read_sql_query(
                f"""SELECT id, date, source, title, core_claim,
                           logic_basis, my_stance, linked_indicator,
                           verify_date, verify_result, tags
                    FROM broadcast_log {where_sql}
                    ORDER BY date DESC""",
                con, params=params or None,
            )
            con.close()
            # 태그 인메모리 필터 (SQLite JSON 미지원 대응)
            if tag_filter != "전체" and not df.empty:
                df = df[df["tags"].apply(
                    lambda t: tag_filter in json.loads(t or "[]")
                )]
            return df
        except Exception as e:
            st.error(f"방송 기록 조회 실패: {e}")
            return pd.DataFrame()

    # ── 서브탭 ────────────────────────────────────────────────────────
    bc_tab1, bc_tab2 = st.tabs(["✍️ 기록 작성", "📋 목록 & 검증"])

    # ════════════════════════════════════════
    # 서브탭 1: 기록 작성
    # ════════════════════════════════════════
    with bc_tab1:
        with st.form("form_broadcast"):
            bc_col1, bc_col2 = st.columns(2)
            with bc_col1:
                bc_date = st.date_input("방송 날짜", value=date.today())
            with bc_col2:
                bc_verify_date = st.date_input(
                    "검증 예정일",
                    value=date.today() + timedelta(days=14),
                )
                bc_stance = st.selectbox(
                    "나의 동의 여부",
                    ["pending", "동의", "부분동의", "반대"],
                    format_func=lambda x: {
                        "pending": "— 미정",
                        "동의": "✅ 동의",
                        "부분동의": "🔶 부분동의",
                        "반대": "❌ 반대",
                    }.get(x, x),
                )

            bc_title = st.text_input("방송 제목 / 에피소드")
            bc_claim = st.text_area(
                "핵심 주장 *",
                height=200,
                placeholder="예: 관세 협상 타결 시 QQQ V자 반등 가능\n\n방송 요약 전체를 붙여넣어도 됩니다.",
            )
            bc_logic = st.text_area(
                "근거 지표 / 논리",
                height=80,
                placeholder="예: 미중 협상 타임라인, 달러 약세 전환 신호",
            )
            bc_indicator = st.selectbox(
                "연결 시스템 지표 (검증 시 자동 조회)",
                BROADCAST_INDICATORS,
                format_func=lambda x: "— 없음" if x == "" else x,
            )

            bc_submitted = st.form_submit_button("💾 저장", width='stretch')

        if bc_submitted:
            if not bc_claim.strip():
                st.error("핵심 주장은 필수입니다.")
            else:
                try:
                    save_broadcast(
                        date_str=bc_date.isoformat(),
                        source="",
                        title=bc_title.strip(),
                        core_claim=bc_claim.strip(),
                        logic_basis=bc_logic.strip(),
                        my_stance=bc_stance,
                        linked_indicator=bc_indicator,
                        verify_date=bc_verify_date.isoformat(),
                        tags_json="[]",
                    )
                    _notify("✅ 방송 기록 저장 완료")
                    st.rerun()
                except Exception as e:
                    st.error(f"저장 실패: {e}")

    # ════════════════════════════════════════
    # 서브탭 2: 목록 & 검증
    # ════════════════════════════════════════
    with bc_tab2:
        # ── 필터 바 ───────────────────────────────────────────────────
        f_col1, f_col2, f_col3, f_col4, f_col5 = st.columns(5)
        with f_col1:
            f_source = st.selectbox("출처", ["전체"] + BROADCAST_SOURCES, key="bc_f_src")
        with f_col2:
            f_tag = st.selectbox("태그", ["전체"] + KIP_TAGS, key="bc_f_tag")
        with f_col3:
            f_verdict = st.selectbox(
                "검증 결과",
                ["전체"] + list(VERDICT_LABELS.keys()),
                format_func=lambda x: "전체" if x == "전체" else VERDICT_LABELS[x],
                key="bc_f_verdict",
            )
        with f_col4:
            f_date_from = st.date_input("시작일", value=None, key="bc_f_from")
        with f_col5:
            f_date_to = st.date_input("종료일", value=None, key="bc_f_to")

        df_bc = _broadcast_load(
            source_filter=f_source,
            date_from=f_date_from.isoformat() if f_date_from else "",
            date_to=f_date_to.isoformat() if f_date_to else "",
            tag_filter=f_tag,
            verdict_filter=f_verdict if f_verdict != "전체" else "전체",
        )

        if df_bc.empty:
            st.info("조건에 맞는 방송 기록이 없습니다.")
        else:
            # ── 요약 메트릭 ───────────────────────────────────────────
            total = len(df_bc)
            correct = (df_bc["verify_result"] == "correct").sum()
            wrong   = (df_bc["verify_result"] == "wrong").sum()
            pending = (df_bc["verify_result"] == "pending").sum() + df_bc["verify_result"].isna().sum()
            hit_rate = f"{correct / (correct + wrong) * 100:.0f}%" if (correct + wrong) > 0 else "—"

            m1, m2, m3, m4, m5 = st.columns(5)
            m1.metric("전체", total)
            m2.metric("✅ 맞음", correct)
            m3.metric("❌ 틀림", wrong)
            m4.metric("🔄 보류", pending)
            m5.metric("적중률", hit_rate)

            st.markdown("---")

            # ── 목록 테이블 ───────────────────────────────────────────
            df_bc_show = df_bc[["id","date","title","core_claim","my_stance","verify_date","verify_result"]].copy()
            df_bc_show["판정"] = df_bc_show["verify_result"].map(
                lambda x: VERDICT_LABELS.get(x or "pending", "🔄 보류")
            )
            df_bc_show["입장"] = df_bc_show["my_stance"].map(lambda x: {
                "pending":"— 미정","동의":"✅ 동의",
                "부분동의":"🔶 부분동의","반대":"❌ 반대",
            }.get(x or "pending", x or "—"))
            df_bc_show = df_bc_show.rename(columns={
                "date":"날짜","title":"제목","core_claim":"핵심 주장","verify_date":"검증 예정일",
            })[["날짜","제목","핵심 주장","입장","검증 예정일","판정"]]
            st.dataframe(df_bc_show, width='stretch', hide_index=True)
            st.caption(f"총 {len(df_bc_show)}건")

            # ── 🛠️ 상세 보기 및 편집/삭제 ────────────────────────────
            st.markdown("---")
            with st.expander("🛠️ 방송 기록 상세 보기 및 편집/삭제", expanded=False):
                ef_col1, ef_col2, ef_col3 = st.columns(3)
                with ef_col1:
                    ef_verdict = st.selectbox(
                        "판정 필터",
                        ["전체"] + list(VERDICT_LABELS.keys()),
                        format_func=lambda x: "전체" if x == "전체" else VERDICT_LABELS[x],
                        key="bc_ef_verdict",
                    )
                with ef_col2:
                    ef_date_from = st.date_input("시작일", value=None, key="bc_ef_from")
                with ef_col3:
                    ef_date_to = st.date_input("종료일", value=None, key="bc_ef_to")

                # 필터 적용
                df_ef = df_bc.copy()
                if ef_verdict != "전체":
                    df_ef = df_ef[df_ef["verify_result"] == ef_verdict]
                if ef_date_from:
                    df_ef = df_ef[df_ef["date"] >= ef_date_from.isoformat()]
                if ef_date_to:
                    df_ef = df_ef[df_ef["date"] <= ef_date_to.isoformat()]

                if df_ef.empty:
                    st.info("조건에 맞는 기록이 없습니다.")
                else:
                    ef_opts = df_ef.apply(
                        lambda x: f"[{x['id']}] {x['date']} | {(x['title'] or x['core_claim'])[:40]}",
                        axis=1,
                    ).tolist()
                    ef_target = st.selectbox(
                        "🎯 편집할 기록 선택",
                        ["-- 선택하세요 --"] + ef_opts,
                        key="bc_ef_target",
                    )

                    if ef_target != "-- 선택하세요 --":
                        ef_id = int(ef_target.split("]")[0].replace("[", ""))
                        ef_row = df_ef[df_ef["id"] == ef_id].iloc[0]

                        with st.form(f"bc_edit_form_{ef_id}"):
                            e_col1, e_col2 = st.columns(2)
                            with e_col1:
                                e_title = st.text_input(
                                    "제목",
                                    value=ef_row.get("title") or "",
                                    key=f"bc_et_{ef_id}",
                                )
                                e_claim = st.text_area(
                                    "핵심 주장",
                                    value=ef_row.get("core_claim") or "",
                                    height=120,
                                    key=f"bc_ec_{ef_id}",
                                )
                                e_logic = st.text_area(
                                    "근거",
                                    value=ef_row.get("logic_basis") or "",
                                    height=80,
                                    key=f"bc_el_{ef_id}",
                                )
                            with e_col2:
                                e_stance = st.selectbox(
                                    "나의 입장",
                                    ["pending","동의","부분동의","반대"],
                                    index=["pending","동의","부분동의","반대"].index(
                                        ef_row.get("my_stance") or "pending"
                                    ) if (ef_row.get("my_stance") or "pending")
                                        in ["pending","동의","부분동의","반대"] else 0,
                                    format_func=lambda x: {
                                        "pending":"— 미정","동의":"✅ 동의",
                                        "부분동의":"🔶 부분동의","반대":"❌ 반대",
                                    }.get(x, x),
                                    key=f"bc_es_{ef_id}",
                                )
                                e_indicator = st.selectbox(
                                    "검증 지표 (선택)",
                                    BROADCAST_INDICATORS,
                                    index=BROADCAST_INDICATORS.index(ef_row["linked_indicator"])
                                          if ef_row.get("linked_indicator") in BROADCAST_INDICATORS
                                          else 0,
                                    format_func=lambda x: "— 없음" if x == "" else x,
                                    key=f"bc_ei_{ef_id}",
                                )
                                e_verify_date = st.date_input(
                                    "검증 예정일",
                                    value=pd.to_datetime(ef_row["verify_date"]).date()
                                          if ef_row.get("verify_date") else date.today(),
                                    key=f"bc_evd_{ef_id}",
                                )
                                e_verdict = st.selectbox(
                                    "판정",
                                    list(VERDICT_LABELS.keys()),
                                    index=list(VERDICT_LABELS.keys()).index(
                                        ef_row.get("verify_result") or "pending"
                                    ),
                                    format_func=lambda x: VERDICT_LABELS[x],
                                    key=f"bc_evr_{ef_id}",
                                )
                                e_del_confirm = st.checkbox(
                                    "🔴 삭제 확인 (되돌릴 수 없음)",
                                    key=f"bc_edit_del_{ef_id}",
                                )

                            eb1, eb2 = st.columns(2)
                            with eb1:
                                if st.form_submit_button("💾 수정 저장", width='stretch'):
                                    if update_broadcast(
                                        ef_id,
                                        title=e_title.strip(),
                                        core_claim=e_claim.strip(),
                                        logic_basis=e_logic.strip(),
                                        my_stance=e_stance,
                                        linked_indicator=e_indicator,
                                        verify_date=e_verify_date.isoformat(),
                                        verify_result=e_verdict,
                                    ):
                                        _notify("✅ 방송 기록 수정 완료")
                                        st.rerun()
                                    else:
                                        st.error("저장 실패")
                            with eb2:
                                if st.form_submit_button(
                                    "🗑️ 영구 삭제", width='stretch', type="primary"
                                ):
                                    if not e_del_confirm:
                                        st.error("삭제 확인 체크박스를 먼저 체크해주세요.")
                                    elif delete_broadcast(ef_id):
                                        _notify("🗑️ 방송 기록 삭제 완료", icon="⚠️")
                                        st.rerun()

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Tab 4: 리뷰 결산
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

if is_tab4:
    st.subheader("📊 리뷰 결산")

    # ══════════════════════════════════════════════════════════════════
    # 헬퍼 함수
    # ══════════════════════════════════════════════════════════════════

    def _settle_period_options(period_type: str) -> list[str]:
        """
        기간 유형별 선택 가능한 period_key 목록 반환.
        v4.7 Phase2④: trade_journal ∪ broadcast_log 날짜 병합 —
        방송만 있고 매매가 없는 기간도 결산 가능.
        """
        try:
            con = get_connection()
            if period_type == "weekly":
                cur = con.execute("""
                    SELECT DISTINCT pk FROM (
                        SELECT strftime('%Y-W%W', date) AS pk
                          FROM trade_journal WHERE date IS NOT NULL
                        UNION
                        SELECT strftime('%Y-W%W', date) AS pk
                          FROM broadcast_log  WHERE date IS NOT NULL
                    ) WHERE pk IS NOT NULL
                    ORDER BY pk DESC LIMIT 52
                """)
            elif period_type == "monthly":
                cur = con.execute("""
                    SELECT DISTINCT pk FROM (
                        SELECT strftime('%Y-%m', date) AS pk
                          FROM trade_journal WHERE date IS NOT NULL
                        UNION
                        SELECT strftime('%Y-%m', date) AS pk
                          FROM broadcast_log  WHERE date IS NOT NULL
                    ) WHERE pk IS NOT NULL
                    ORDER BY pk DESC LIMIT 24
                """)
            elif period_type == "quarterly":
                cur = con.execute("""
                    SELECT DISTINCT pk FROM (
                        SELECT strftime('%Y', date) || '-Q' ||
                               CAST((CAST(strftime('%m', date) AS INTEGER) + 2) / 3 AS TEXT) AS pk
                          FROM trade_journal WHERE date IS NOT NULL
                        UNION
                        SELECT strftime('%Y', date) || '-Q' ||
                               CAST((CAST(strftime('%m', date) AS INTEGER) + 2) / 3 AS TEXT) AS pk
                          FROM broadcast_log  WHERE date IS NOT NULL
                    ) WHERE pk IS NOT NULL
                    ORDER BY pk DESC LIMIT 12
                """)
            elif period_type == "yearly":
                cur = con.execute("""
                    SELECT DISTINCT pk FROM (
                        SELECT strftime('%Y', date) AS pk
                          FROM trade_journal WHERE date IS NOT NULL
                        UNION
                        SELECT strftime('%Y', date) AS pk
                          FROM broadcast_log  WHERE date IS NOT NULL
                    ) WHERE pk IS NOT NULL
                    ORDER BY pk DESC LIMIT 5
                """)
            else:
                con.close()
                return []
            rows = [r[0] for r in cur.fetchall() if r[0]]
            con.close()
            return rows
        except Exception as e:
            st.error(f"기간 목록 조회 실패: {e}")
            return []

    def _load_system_candidates(date_from: str, date_to: str) -> pd.DataFrame:
        """
        regime_log + action_log 에서 기간 내 시스템 예측/권고 후보 반환.
        컬럼: source_id, predict_date, prediction_text, source_table
        """
        try:
            con = get_connection()
            # regime_log: action_items가 있는 행만
            df_regime = pd.read_sql_query("""
                SELECT
                    date        AS source_id,
                    date        AS predict_date,
                    label || ' — ' || COALESCE(action_items, '') AS prediction_text,
                    'regime_log' AS source_table
                FROM regime_log
                WHERE date BETWEEN ? AND ?
                  AND action_items IS NOT NULL
                  AND action_items != ''
                ORDER BY date DESC
            """, con, params=(date_from, date_to))

            # action_log: suggested_action
            df_action = pd.read_sql_query("""
                SELECT
                    CAST(rowid AS TEXT) AS source_id,
                    date                AS predict_date,
                    suggested_action    AS prediction_text,
                    'action_log'        AS source_table
                FROM action_log
                WHERE date BETWEEN ? AND ?
                ORDER BY date DESC
            """, con, params=(date_from, date_to))

            con.close()
            return pd.concat([df_regime, df_action], ignore_index=True)
        except Exception as e:
            st.error(f"시스템 후보 조회 실패: {e}")
            return pd.DataFrame()

    def _load_broadcast_candidates(date_from: str, date_to: str) -> pd.DataFrame:
        """기간 내 broadcast_log 후보 반환."""
        try:
            con = get_connection()
            df = pd.read_sql_query("""
                SELECT
                    CAST(id AS TEXT) AS source_id,
                    date             AS predict_date,
                    CASE
                        WHEN title != '' AND title IS NOT NULL
                        THEN title || ' — ' || core_claim
                        ELSE core_claim
                    END              AS prediction_text,
                    verify_date,
                    verify_result
                FROM broadcast_log
                WHERE date BETWEEN ? AND ?
                ORDER BY date DESC
            """, con, params=(date_from, date_to))
            con.close()
            # 빈 결과도 컬럼 보장
            if df.empty:
                return pd.DataFrame(columns=[
                    "source_id", "predict_date", "prediction_text",
                    "verify_date", "verify_result",
                ])
            return df
        except Exception as e:
            st.error(f"방송 후보 조회 실패: {e}")
            return pd.DataFrame(columns=[
                "source_id", "predict_date", "prediction_text",
                "verify_date", "verify_result",
            ])

    def _load_journal_candidates(date_from: str, date_to: str) -> pd.DataFrame:
        """
        기간 내 trade_journal(일간 리뷰) 후보 반환.
        PART5(트리거/액션) 내용만 추출 — body JSON 파싱.
        """
        try:
            con = get_connection()
            df_raw = pd.read_sql_query("""
                SELECT
                    CAST(id AS TEXT) AS source_id,
                    date             AS predict_date,
                    body,
                    review_type
                FROM trade_journal
                WHERE date BETWEEN ? AND ?
                  AND review_type = 'daily'
                  AND body IS NOT NULL
                ORDER BY date DESC
            """, con, params=(date_from, date_to))
            con.close()

            rows = []
            for _, r in df_raw.iterrows():
                try:
                    parts = json.loads(r["body"] or "[]")
                    # PART5 = index 4
                    part5 = parts[4].get("content", "") if len(parts) > 4 else ""
                    if not part5.strip():
                        continue
                    rows.append({
                        "source_id":       r["source_id"],
                        "predict_date":    r["predict_date"],
                        "prediction_text": f"[일지 PART5] {part5[:120]}{'...' if len(part5) > 120 else ''}",
                    })
                except Exception:
                    continue
            return pd.DataFrame(rows)
        except Exception as e:
            st.error(f"일지 후보 조회 실패: {e}")
            return pd.DataFrame()

    _VERDICT_COLUMNS = [
        "id", "source_type", "source_id", "prediction_text",
        "predict_date", "verify_date", "actual_value", "verdict",
    ]

    def _load_verdicts(period_key: str) -> pd.DataFrame:
        try:
            con = get_connection()
            df = pd.read_sql_query("""
                SELECT id, source_type, source_id, prediction_text,
                       predict_date, verify_date, actual_value, verdict
                FROM prediction_verdict
                WHERE period_key = ?
                ORDER BY predict_date ASC
            """, con, params=(period_key,))
            con.close()
            # 빈 결과여도 컬럼 보장
            if df.empty:
                return pd.DataFrame(columns=_VERDICT_COLUMNS)
            return df
        except Exception:
            return pd.DataFrame(columns=_VERDICT_COLUMNS)

    def _upsert_verdict(period_key: str, source_type: str, source_id: str,
                        prediction_text: str, predict_date: str,
                        verify_date: str, actual_value: str, verdict: str) -> None:
        """prediction_verdict UPSERT — 동일 (period_key, source_type, source_id) 중복 방지."""
        con = get_connection()
        con.execute("""
            INSERT INTO prediction_verdict
                (period_key, source_type, source_id, prediction_text,
                 predict_date, verify_date, actual_value, verdict)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(period_key, source_type, source_id) DO UPDATE SET
                actual_value = excluded.actual_value,
                verdict      = excluded.verdict
        """, (period_key, source_type, source_id, prediction_text,
              predict_date, verify_date, actual_value, verdict))
        con.commit()
        con.close()

    def _delete_verdicts(ids: list[int]) -> None:
        """id 목록으로 prediction_verdict 행 삭제."""
        if not ids:
            return
        con = get_connection()
        con.execute(
            f"DELETE FROM prediction_verdict WHERE id IN ({','.join('?' * len(ids))})",
            ids,
        )
        con.commit()
        con.close()

    def _update_verdict_fields(row_id: int, verdict: str, actual_value: str) -> None:
        """verdict / actual_value 필드만 수정."""
        con = get_connection()
        con.execute(
            "UPDATE prediction_verdict SET verdict=?, actual_value=? WHERE id=?",
            (verdict, actual_value, row_id),
        )
        con.commit()
        con.close()

    # prediction_verdict UNIQUE 제약 보장 (마이그레이션)
    try:
        con_pv = get_connection()
        con_pv.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS uix_verdict_key
            ON prediction_verdict(period_key, source_type, source_id)
        """)
        con_pv.commit()
        con_pv.close()
    except Exception:
        pass

    # ══════════════════════════════════════════════════════════════════
    # AI 일괄 판정 헬퍼
    # ══════════════════════════════════════════════════════════════════
    def _build_period_context(df: str, dt: str) -> str:
        """기간 내 DB 데이터를 조회해 AI context 문자열로 반환."""
        _lines = []
        try:
            _ctx_con = get_connection()

            # 1. regime_log: 날짜별 VIX, macro, gear, action
            _reg_rows = _ctx_con.execute("""
                SELECT date, label, vix, macro_light, gear_state, action_items
                FROM regime_log WHERE date BETWEEN ? AND ? ORDER BY date
            """, (df, dt)).fetchall()
            if _reg_rows:
                _lines.append("■ 레짐 일지 (날짜|레짐|VIX|매크로|기어|액션):")
                for _r in _reg_rows:
                    try:
                        _act = json.loads(_r[5] or "[]")
                        _act_str = " / ".join(
                            f"{a.get('action','')} {a.get('ticker','')} — {a.get('reason','')[:40]}"
                            for a in _act
                        )
                    except Exception:
                        _act_str = str(_r[5] or "")[:80]
                    _lines.append(
                        f"  {_r[0]} | {str(_r[1] or '')[:18]} | VIX {_r[2]} | "
                        f"macro:{_r[3]} | gear:{_r[4]} | {_act_str}"
                    )

            # 2. portfolio_etf: QQQ/QLD 가격 + SMA 상태
            _etf_rows = _ctx_con.execute("""
                SELECT date, ticker, price, ret_1m, sma20_st, sma60_st
                FROM portfolio_etf
                WHERE ticker IN ('QQQ','QLD') AND date BETWEEN ? AND ?
                ORDER BY date, ticker
            """, (df, dt)).fetchall()
            if _etf_rows:
                _lines.append("■ QQQ/QLD 가격 추이:")
                _prev_date = None
                for _r in _etf_rows:
                    if _r[0] != _prev_date:
                        _prev_date = _r[0]
                    _lines.append(
                        f"  {_r[0]} {_r[1]}: ${_r[2]} (1M수익:{_r[3]}%) "
                        f"SMA20:{_r[4]} SMA60:{_r[5]}"
                    )

            # 3. qqq_sma: 연속 상회일수
            _sma_rows = _ctx_con.execute("""
                SELECT date, current, diff_pct, consec_days, status
                FROM qqq_sma WHERE date BETWEEN ? AND ? ORDER BY date
            """, (df, dt)).fetchall()
            if _sma_rows:
                _lines.append("■ QQQ SMA20 연속 상회 추적:")
                for _r in _sma_rows:
                    _lines.append(
                        f"  {_r[0]}: QQQ=${_r[1]} diff={_r[2]}% "
                        f"연속{_r[3]}일 | {str(_r[4] or '')[:40]}"
                    )

            # 4. trade_journal: PART5(트리거) + PART8(사령관 리뷰)
            _jnl_rows = _ctx_con.execute("""
                SELECT date, body FROM trade_journal
                WHERE date BETWEEN ? AND ? ORDER BY date
            """, (df, dt)).fetchall()
            if _jnl_rows:
                _lines.append("■ 일지 PART5(트리거) + PART8(사령관 리뷰):")
                for _date_val, _body_raw in _jnl_rows:
                    try:
                        _parts = json.loads(_body_raw or "[]")
                        for _p in _parts:
                            if _p.get("part") in ("PART5", "PART8"):
                                _content = str(_p.get("content", ""))[:300]
                                _lines.append(
                                    f"  {_date_val} [{_p['part']}]: {_content}"
                                )
                    except Exception:
                        pass

            _ctx_con.close()
        except Exception:
            pass

        return "\n".join(_lines)

    def _call_ai_batch(items: list, model_key: str, context: str = "") -> list | None:
        """Claude 또는 Gemini API에 예측 항목 목록을 전송하고 판정 결과 JSON 배열을 반환."""
        import requests as _req
        import re as _re
        from database import get_anthropic_key as _gak, get_gemini_key as _ggk

        _ctx_block = f"\n\n[기간 실제 데이터]\n{context}" if context else ""

        _sys_prompt = f"""당신은 크로노스 함대 투자 시스템의 예측 판정관입니다.
오늘 날짜: {date.today().isoformat()}

아래 예측 항목들을 검토하고, 각각에 대해 판정을 내려주세요.
반드시 다음 JSON 배열 형식으로만 답변하세요 (다른 설명 불필요):
[{{"source_type": "원래값", "source_id": "원래값", "verdict": "correct/wrong/pending", "actual_value": "실제결과 요약", "reason": "판정 근거 한 줄"}}]

판정 기준:
- correct: 예측이 실제로 맞았음
- wrong: 예측이 실제로 틀렸음
- pending: 아직 검증 시점이 아니거나 판단 불가{_ctx_block}"""

        _user_content = json.dumps(items, ensure_ascii=False)

        # ── Gemini 계열 ──────────────────────────────────────
        _GEMINI_MAP = {
            "gemini-flash":   "gemini-3-flash-preview",
            "gemini-pro":     "gemini-3.1-pro-preview",
        }
        if model_key in _GEMINI_MAP:
            _gkey = _ggk()
            if not _gkey:
                return None
            _gmodel = _GEMINI_MAP[model_key]
            _url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{_gmodel}:generateContent?key={_gkey}"
            )
            _gpayload = {
                "system_instruction": {"parts": [{"text": _sys_prompt}]},
                "contents": [{"role": "user", "parts": [{"text": _user_content}]}],
            }
            _resp = _req.post(_url, json=_gpayload, timeout=90)
            _resp.raise_for_status()
            _text = _resp.json()["candidates"][0]["content"]["parts"][0]["text"]
            _text = _re.sub(r"```(?:json)?", "", _text).strip().rstrip("`").strip()
            return json.loads(_text)

        # ── Claude 계열 ──────────────────────────────────────
        _CLAUDE_MAP = {
            "claude-haiku":  "claude-haiku-4-5-20251001",
            "claude-sonnet": "claude-sonnet-4-6",
        }
        _api_key = _gak()
        if not _api_key:
            return None
        _headers = {
            "x-api-key": _api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        _payload = {
            "model": _CLAUDE_MAP.get(model_key, "claude-haiku-4-5-20251001"),
            "max_tokens": 4000,
            "system": _sys_prompt,
            "messages": [{"role": "user", "content": _user_content}],
        }
        _resp = _req.post(
            "https://api.anthropic.com/v1/messages",
            headers=_headers,
            json=_payload,
            timeout=90,
        )
        _resp.raise_for_status()
        _text = _resp.json()["content"][0]["text"]
        _text = _re.sub(r"```(?:json)?", "", _text).strip().rstrip("`").strip()
        return json.loads(_text)

    # ══════════════════════════════════════════════════════════════════
    # STEP 1: 기간 선택
    # ══════════════════════════════════════════════════════════════════
    st.markdown("### 1️⃣ 기간 선택")
    p_col1, p_col2 = st.columns(2)
    with p_col1:
        period_type = st.selectbox(
            "리뷰 주기",
            ["weekly", "monthly", "quarterly", "yearly", "custom"],
            format_func=lambda x: {
                "weekly": "📅 주간", "monthly": "📆 월간",
                "quarterly": "🗓️ 분기", "yearly": "📅 연간",
                "custom":   "🎯 커스텀 범위",
            }[x],
            key="settle_period_type",
        )
    with p_col2:
        if period_type == "custom":
            # 커스텀: date_input range — 방송/매매 무관한 임의 범위 선택
            _today   = date.today()
            _default = (_today - timedelta(days=7), _today)
            _range = st.date_input(
                "기간 범위 (시작일 ~ 종료일)",
                value=_default,
                key="settle_custom_range",
            )
            if isinstance(_range, (tuple, list)) and len(_range) == 2 \
                    and _range[0] is not None and _range[1] is not None:
                _df_d, _dt_d = _range
                if _df_d > _dt_d:
                    st.error("종료일이 시작일보다 앞섭니다.")
                    st.stop()
                date_from  = _df_d.isoformat()
                date_to    = _dt_d.isoformat()
                period_key = f"custom-{date_from}_{date_to}"
            else:
                st.warning("시작일과 종료일을 모두 선택하세요.")
                st.stop()
        else:
            period_options = _settle_period_options(period_type)
            if not period_options:
                st.info("해당 주기에 일지/방송 데이터가 없습니다. 일간 일지 작성 또는 방송 기록을 먼저 남겨주세요.")
                st.stop()
            period_key = st.selectbox(
                "기간 선택",
                period_options,
                key="settle_period_key",
            )

    # period_key → date_from / date_to 변환 (custom 은 위에서 이미 설정됨)
    if period_type != "custom":
        try:
            if period_type == "weekly":
                # 예: 2026-W15
                yr, wk = period_key.split("-W")
                import datetime as _dt
                _d = _dt.date.fromisocalendar(int(yr), int(wk), 1)
                date_from = _d.isoformat()
                date_to   = (_d + timedelta(days=6)).isoformat()
            elif period_type == "monthly":
                yr, mo = period_key.split("-")
                import calendar as _cal
                last_day = _cal.monthrange(int(yr), int(mo))[1]
                date_from = f"{yr}-{mo}-01"
                date_to   = f"{yr}-{mo}-{last_day:02d}"
            elif period_type == "quarterly":
                yr, q = period_key.split("-Q")
                q = int(q)
                mo_start = (q - 1) * 3 + 1
                mo_end   = mo_start + 2
                import calendar as _cal
                last_day = _cal.monthrange(int(yr), mo_end)[1]
                date_from = f"{yr}-{mo_start:02d}-01"
                date_to   = f"{yr}-{mo_end:02d}-{last_day:02d}"
            elif period_type == "yearly":
                date_from = f"{period_key}-01-01"
                date_to   = f"{period_key}-12-31"
        except Exception as e:
            st.error(f"기간 파싱 실패: {e}")
            st.stop()

    st.caption(f"📅 대상 기간: {date_from} ~ {date_to}")
    st.markdown("---")

    # ══════════════════════════════════════════════════════════════════
    # STEP 2: 자료 선택기
    # ══════════════════════════════════════════════════════════════════
    st.markdown("### 2️⃣ 비교 자료 선택")

    src_col1, src_col2 = st.columns(2)

    with src_col1:
        st.markdown("**🤖 시스템 자료**")
        use_regime = st.checkbox("regime_log (레짐 판정 + 권고)", value=True)
        use_action = st.checkbox("action_log (트리거 권고)")

        # 투자 일지 개별 선택
        st.markdown("**📓 투자 일지 선택**")
        df_journal_all = _load_journal_candidates(date_from, date_to)
        if df_journal_all.empty:
            st.caption("해당 기간에 일간 일지가 없습니다.")
            selected_journal_ids: list[str] = []
        else:
            journal_opts = {
                row["source_id"]: f"[{row['predict_date']}] {row['prediction_text'][:50]}..."
                for _, row in df_journal_all.iterrows()
            }
            selected_journal_labels = st.multiselect(
                "포함할 일지 선택",
                options=list(journal_opts.values()),
                default=list(journal_opts.values()),
                key="settle_journal_sel",
            )
            # label → source_id 역변환
            label_to_id = {v: k for k, v in journal_opts.items()}
            selected_journal_ids = [
                label_to_id[lb] for lb in selected_journal_labels
                if lb in label_to_id
            ]

    with src_col2:
        st.markdown("**📺 방송 자료**")
        df_bc_all = _load_broadcast_candidates(date_from, date_to)
        if df_bc_all.empty:
            st.caption("해당 기간에 방송 기록이 없습니다.")
            selected_bc_ids: list[str] = []
        else:
            bc_opts = {
                row["source_id"]: f"[{row['predict_date']}] {row['prediction_text'][:50]}..."
                for _, row in df_bc_all.iterrows()
            }
            selected_bc_labels = st.multiselect(
                "포함할 방송 선택",
                options=list(bc_opts.values()),
                default=list(bc_opts.values()),
                key="settle_bc_sel",
            )
            label_to_bc_id = {v: k for k, v in bc_opts.items()}
            selected_bc_ids = [
                label_to_bc_id[lb] for lb in selected_bc_labels
                if lb in label_to_bc_id
            ]

    # ── 후보 데이터 수집 ──────────────────────────────────────────────
    sys_dfs = []
    if use_regime or use_action:
        df_sys_all = _load_system_candidates(date_from, date_to)
        if not df_sys_all.empty:
            allowed_tables = []
            if use_regime: allowed_tables.append("regime_log")
            if use_action: allowed_tables.append("action_log")
            sys_dfs.append(df_sys_all[df_sys_all["source_table"].isin(allowed_tables)])

    if selected_journal_ids:
        df_journal_sel = df_journal_all[
            df_journal_all["source_id"].isin(selected_journal_ids)
        ].copy()
        df_journal_sel["source_table"] = "journal"
        sys_dfs.append(df_journal_sel)

    df_sys = pd.concat(sys_dfs, ignore_index=True) if sys_dfs else pd.DataFrame()

    # 선택된 방송만 필터링
    df_bc = df_bc_all[
        df_bc_all["source_id"].isin(selected_bc_ids)
    ] if not df_bc_all.empty and selected_bc_ids else pd.DataFrame(
        columns=["source_id", "predict_date", "prediction_text", "verify_date", "verify_result"]
    )

    st.markdown("---")

    # ══════════════════════════════════════════════════════════════════
    # STEP 3: AI 일괄 판정
    # ══════════════════════════════════════════════════════════════════
    st.markdown("### 3️⃣ AI 일괄 판정")

    _AI_SK = f"ai_batch_results_{period_key}"   # session_state 키

    # 판정 대기 중인 항목 수집
    _existing_vd = _load_verdicts(period_key)

    def _is_pending(df_cand: pd.DataFrame, stype: str) -> pd.DataFrame:
        if df_cand.empty:
            return pd.DataFrame()
        pending_rows = []
        for _, r in df_cand.iterrows():
            sid = str(r["source_id"])
            saved = _existing_vd[
                (_existing_vd["source_type"] == stype) &
                (_existing_vd["source_id"] == sid)
            ]
            if saved.empty or saved.iloc[0]["verdict"] == "pending":
                pending_rows.append(r)
        return pd.DataFrame(pending_rows) if pending_rows else pd.DataFrame()

    _pending_sys = _is_pending(df_sys, "system")
    _pending_bc  = _is_pending(df_bc,  "broadcast")
    _pending_total = len(_pending_sys) + len(_pending_bc)

    _AI_MODEL_OPTIONS = [
        "claude-haiku",
        "claude-sonnet",
        "gemini-flash",
        "gemini-pro",
    ]
    _AI_MODEL_LABELS = {
        "claude-haiku":  "⚡ Claude Haiku (빠름)",
        "claude-sonnet": "🧠 Claude Sonnet (정확)",
        "gemini-flash":  "✨ Gemini 3 Flash (빠름)",
        "gemini-pro":    "💎 Gemini 3.1 Pro (정확)",
    }

    ai_col1, ai_col2, ai_col3 = st.columns([2, 1, 1])
    with ai_col1:
        _ai_model = st.selectbox(
            "AI 모델",
            _AI_MODEL_OPTIONS,
            format_func=lambda x: _AI_MODEL_LABELS[x],
            key="ai_batch_model",
        )
    with ai_col2:
        st.metric("판정 대기", f"{_pending_total}건")
    with ai_col3:
        st.write("")
        st.write("")
        _run_ai = st.button(
            "🤖 AI 판정 실행",
            disabled=(_pending_total == 0),
            width='stretch',
            key="ai_batch_run",
        )

    if _run_ai:
        _batch_items = []
        for _, r in _pending_sys.iterrows():
            _batch_items.append({
                "source_type": "system",
                "source_id": str(r["source_id"]),
                "predict_date": str(r["predict_date"]),
                "prediction_text": str(r["prediction_text"]),
                "date_from": date_from,
                "date_to": date_to,
            })
        for _, r in _pending_bc.iterrows():
            _batch_items.append({
                "source_type": "broadcast",
                "source_id": str(r["source_id"]),
                "predict_date": str(r["predict_date"]),
                "prediction_text": str(r["prediction_text"]),
                "date_from": date_from,
                "date_to": date_to,
            })

        with st.spinner(f"DB 컨텍스트 수집 중..."):
            _period_ctx = _build_period_context(date_from, date_to)

        with st.spinner(f"AI 판정 중... ({len(_batch_items)}건)"):
            try:
                _ai_results = _call_ai_batch(_batch_items, _ai_model, _period_ctx)
                if _ai_results:
                    st.session_state[_AI_SK] = _ai_results
                else:
                    st.error("API 키가 없거나 응답이 비어있습니다.")
            except Exception as _e:
                st.error(f"AI 판정 오류: {_e}")

    # 결과 미리보기 + 편집
    if _AI_SK in st.session_state and st.session_state[_AI_SK]:
        _res = st.session_state[_AI_SK]
        st.caption(f"AI 판정 결과 {len(_res)}건 — 수정 후 일괄 저장하세요.")

        _res_df = pd.DataFrame(_res)
        for _col in ["source_type", "source_id", "verdict", "actual_value", "reason"]:
            if _col not in _res_df.columns:
                _res_df[_col] = ""

        _edited = st.data_editor(
            _res_df[["source_type", "source_id", "verdict", "actual_value", "reason"]],
            column_config={
                "source_type":  st.column_config.TextColumn("유형", disabled=True),
                "source_id":    st.column_config.TextColumn("ID",   disabled=True),
                "verdict":      st.column_config.SelectboxColumn(
                    "판정",
                    options=list(VERDICT_LABELS.keys()),
                    required=True,
                ),
                "actual_value": st.column_config.TextColumn("실제 결과"),
                "reason":       st.column_config.TextColumn("판정 근거"),
            },
            width='stretch',
            hide_index=True,
            key="ai_batch_editor",
        )

        _save_col, _clear_col = st.columns(2)
        with _save_col:
            if st.button("✅ 일괄 저장", width='stretch', key="ai_batch_save"):
                _src_map: dict = {}
                for _, r in df_sys.iterrows():
                    _src_map[("system", str(r["source_id"]))] = r
                for _, r in df_bc.iterrows():
                    _src_map[("broadcast", str(r["source_id"]))] = r

                _saved_cnt = 0
                for _, er in _edited.iterrows():
                    _key = (str(er["source_type"]), str(er["source_id"]))
                    _orig = _src_map.get(_key)
                    if _orig is None:
                        continue
                    _upsert_verdict(
                        period_key=period_key,
                        source_type=str(er["source_type"]),
                        source_id=str(er["source_id"]),
                        prediction_text=str(_orig["prediction_text"]),
                        predict_date=str(_orig["predict_date"]),
                        verify_date=date.today().isoformat(),
                        actual_value=str(er.get("actual_value", "") or ""),
                        verdict=str(er["verdict"]),
                    )
                    _saved_cnt += 1

                del st.session_state[_AI_SK]
                _notify(f"✅ {_saved_cnt}건 일괄 저장 완료")
                st.rerun()

        with _clear_col:
            if st.button("🗑️ 결과 지우기", width='stretch', key="ai_batch_clear"):
                del st.session_state[_AI_SK]
                st.rerun()

    # ── 저장된 판정 현황 (수정/삭제 가능) ──────────────────────────
    st.markdown("---")
    _saved_all = _load_verdicts(period_key)
    if not _saved_all.empty:
        with st.expander(f"📋 저장된 판정 현황 ({len(_saved_all)}건)", expanded=False):
            st.caption("판정·실제결과 수정 후 💾 저장, 체크박스 선택 후 🗑️ 삭제")

            _edit_df = _saved_all[["id", "source_type", "predict_date", "verdict", "actual_value", "prediction_text"]].copy()
            _edit_df.insert(0, "삭제", False)

            _edited_saved = st.data_editor(
                _edit_df,
                column_config={
                    "삭제":             st.column_config.CheckboxColumn("🗑️", width="small"),
                    "id":               st.column_config.NumberColumn("ID", disabled=True, width="small"),
                    "source_type":      st.column_config.TextColumn("유형", disabled=True, width="small"),
                    "predict_date":     st.column_config.TextColumn("예측일", disabled=True, width="small"),
                    "verdict":          st.column_config.SelectboxColumn(
                        "판정",
                        options=list(VERDICT_LABELS.keys()),
                        required=True,
                        width="small",
                    ),
                    "actual_value":     st.column_config.TextColumn("실제결과", width="medium"),
                    "prediction_text":  st.column_config.TextColumn("예측내용", disabled=True, width="large"),
                },
                width='stretch',
                hide_index=True,
                key=f"saved_verdict_editor_{period_key}",
            )

            sv_col1, sv_col2 = st.columns(2)
            with sv_col1:
                if st.button("💾 수정 저장", width='stretch', key="saved_verdict_save"):
                    _mod_cnt = 0
                    for _, er in _edited_saved.iterrows():
                        if er.get("삭제"):
                            continue
                        _orig_row = _saved_all[_saved_all["id"] == er["id"]]
                        if _orig_row.empty:
                            continue
                        _orig = _orig_row.iloc[0]
                        if er["verdict"] != _orig["verdict"] or str(er.get("actual_value","") or "") != str(_orig.get("actual_value","") or ""):
                            _update_verdict_fields(int(er["id"]), er["verdict"], str(er.get("actual_value","") or ""))
                            _mod_cnt += 1
                    if _mod_cnt:
                        _notify(f"✅ {_mod_cnt}건 수정 완료")
                        st.rerun()
                    else:
                        st.info("변경된 항목이 없습니다.")

            with sv_col2:
                _to_delete = _edited_saved[_edited_saved["삭제"] == True]
                if st.button(
                    f"🗑️ 선택 삭제 ({len(_to_delete)}건)",
                    disabled=(len(_to_delete) == 0),
                    width='stretch',
                    key="saved_verdict_delete",
                ):
                    _delete_verdicts([int(i) for i in _to_delete["id"].tolist()])
                    _notify(f"🗑️ {len(_to_delete)}건 삭제 완료")
                    st.rerun()

    st.markdown("---")

    # ══════════════════════════════════════════════════════════════════
    # STEP 4: 스코어카드
    # ══════════════════════════════════════════════════════════════════
    st.markdown("### 4️⃣ 스코어카드")

    df_verdicts = _load_verdicts(period_key)

    def _calc_score(df: pd.DataFrame, source_type: str) -> dict:
        """source_type별 적중률 계산."""
        sub = df[df["source_type"] == source_type]
        total   = len(sub)
        correct = (sub["verdict"] == "correct").sum()
        wrong   = (sub["verdict"] == "wrong").sum()
        pending = (sub["verdict"] == "pending").sum()
        hit_rate = (
            f"{correct / (correct + wrong) * 100:.0f}%"
            if (correct + wrong) > 0 else "—"
        )
        return {
            "total": int(total), "correct": int(correct),
            "wrong": int(wrong), "pending": int(pending),
            "hit_rate": hit_rate,
        }

    sys_score = _calc_score(df_verdicts, "system")
    bc_score  = _calc_score(df_verdicts, "broadcast")

    # 스코어 계산 시 자동 저장 (텍스트 필드는 STEP 5에서 별도 저장)
    from database import upsert_settlement
    upsert_settlement(
        period_type=period_type,
        period_key=period_key,
        system_score=sys_score,
        broadcast_score=bc_score,
    )

    sc_col1, sc_col2 = st.columns(2)
    for col, label, score, icon in [
        (sc_col1, "시스템 (크로노스)", sys_score, "🤖"),
        (sc_col2, "방송",              bc_score,  "📺"),
    ]:
        with col:
            st.markdown(f"**{icon} {label}**")
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("전체",   score["total"])
            m2.metric("✅ 적중", score["correct"])
            m3.metric("❌ 틀림", score["wrong"])
            m4.metric("적중률", score["hit_rate"])

    st.markdown("---")

    # ══════════════════════════════════════════════════════════════════
    # STEP 5: 결산 코멘트 저장
    # ══════════════════════════════════════════════════════════════════
    st.markdown("### 5️⃣ 사령관 결산 코멘트")

    # 기존 저장값 불러오기
    try:
        con_set = get_connection()
        saved_settle = pd.read_sql_query(
            "SELECT * FROM review_settlement WHERE period_key = ?",
            con_set, params=(period_key,)
        )
        con_set.close()
        s = saved_settle.iloc[0] if not saved_settle.empty else {}
    except Exception:
        s = {}

    with st.form("form_settlement"):
        cm_col1, cm_col2 = st.columns(2)
        with cm_col1:
            st.markdown("**🤖 시스템**")
            sys_strength = st.text_area(
                "강점",
                value=s.get("system_strength", "") or "",
                height=80, key="cm_sys_str",
            )
            sys_weakness = st.text_area(
                "부족한 점",
                value=s.get("system_weakness", "") or "",
                height=80, key="cm_sys_weak",
            )
        with cm_col2:
            st.markdown("**📺 방송**")
            bc_strength = st.text_area(
                "강점",
                value=s.get("broadcast_strength", "") or "",
                height=80, key="cm_bc_str",
            )
            bc_weakness = st.text_area(
                "부족한 점",
                value=s.get("broadcast_weakness", "") or "",
                height=80, key="cm_bc_weak",
            )

        commander_note = st.text_area(
            "🎖️ 사령관 종합 코멘트",
            value=s.get("commander_note", "") or "",
            height=100,
        )

        if st.form_submit_button("💾 결산 저장", width='stretch'):
            from database import upsert_settlement
            if upsert_settlement(
                period_type=period_type,
                period_key=period_key,
                system_score=sys_score,
                broadcast_score=bc_score,
                system_strength=sys_strength,
                system_weakness=sys_weakness,
                broadcast_strength=bc_strength,
                broadcast_weakness=bc_weakness,
                commander_note=commander_note,
            ):
                _notify("✅ 결산 저장 완료")
                st.rerun()
            else:
                st.error("결산 저장 실패")

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Tab 5: 포트폴리오 현황
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

if is_tab5:
    st.subheader("⚖️ 포트폴리오 현황")

    # ══════════════════════════════════════════
    # ① 현재 비중 역산 (trades 기반)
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

        # ── 위성 티커 현재가 동적 조회 ─────────────────────────────────────
        # portfolio_etf에 없는 위성 종목(CRWD/ISRG/GOOGL 등)은 yfinance로 실시간 조회
        _sat_needed = [
            r[0] for r in holdings_raw
            if r[1] and r[1] > 0 and r[0] not in prices and r[0] != "CASH"
        ]
        if _sat_needed:
            import yfinance as yf
            with st.spinner(f"위성 현재가 조회 중 ({', '.join(_sat_needed)})..."):
                for _t in _sat_needed:
                    try:
                        _h = yf.Ticker(_t).history(period="2d")
                        if not _h.empty:
                            prices[_t] = float(_h["Close"].iloc[-1])
                    except Exception:
                        pass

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
                    except (TypeError, ValueError): pass
                    return ""

                # ── 포트폴리오 테이블 ─────────────────
                if rows_port:
                    _calc_display(rows_port)
                    df_port = pd.DataFrame(rows_port)
                    styled_port = df_port.style.map(_color_diff_h, subset=["괴리율"])
                    st.dataframe(styled_port, width='stretch', hide_index=True)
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
                                 width='stretch', hide_index=True)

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
    # ②-2 (v2026.05.01 Phase 10-B) 함대 일별 시계열
    # portfolio_daily_state 기반 — 매일 09/15 KST 자동 누적
    # ══════════════════════════════════════════
    st.subheader("📊 함대 일별 시계열 (Phase 10-B)")

    try:
        from database import load_portfolio_daily_state, get_latest_portfolio_state
        import pandas as _pd
        import plotly.graph_objects as _go
        import plotly.express as _px

        # 최근 90일 데이터 조회
        from datetime import timedelta as _td
        end_d = date.today()
        start_d = end_d - _td(days=90)
        all_state = load_portfolio_daily_state(
            start_date=start_d.isoformat(),
            end_date=end_d.isoformat(),
        )

        if not all_state:
            st.info(
                "📊 portfolio_daily_state 누적 데이터 없음 — "
                "매일 09/15 KST collect_all 실행 후 자동 누적 시작 "
                "(현재 1일치만 있다면 차트 1점만 표시됨)"
            )
        else:
            df_state = _pd.DataFrame(all_state)
            df_state["date"] = _pd.to_datetime(df_state["date"])

            # ── 현재 시점 카드 ──
            latest = get_latest_portfolio_state()
            if latest:
                latest_date = latest[0]["date"]
                tot_mv = sum((r.get("market_value_usd") or 0) for r in latest)
                n_held = len(latest)
                n_sat = sum(1 for r in latest if r.get("is_satellite"))
                fleet_mdd = [r.get("mdd_from_peak") for r in latest
                             if r.get("mdd_from_peak") is not None
                             and not r.get("is_satellite")]
                avg_mdd = (sum(fleet_mdd) / len(fleet_mdd)) if fleet_mdd else None
                tot_pnl = sum((r.get("pnl_usd") or 0) for r in latest)

                c1, c2, c3, c4 = st.columns(4)
                with c1:
                    st.metric("총 평가금액", f"${tot_mv:,.0f}")
                with c2:
                    st.metric("미실현 손익", f"${tot_pnl:+,.0f}",
                              delta=(f"{tot_pnl/tot_mv*100:+.2f}%"
                                     if tot_mv > 0 else None))
                with c3:
                    st.metric("자산 수", f"{n_held}", delta=f"위성 {n_sat}")
                with c4:
                    if avg_mdd is not None:
                        st.metric("함대 평균 MDD", f"{avg_mdd:+.2f}%",
                                  delta_color="inverse")
                    else:
                        st.metric("함대 평균 MDD", "—")
                st.caption(f"기준 일자: {latest_date}")

            # ── ① 총 평가금액 시계열 ──
            if df_state["date"].nunique() >= 2:
                df_total = (df_state.groupby("date")["market_value_usd"]
                            .sum().reset_index())
                fig_tot = _go.Figure()
                fig_tot.add_trace(_go.Scatter(
                    x=df_total["date"], y=df_total["market_value_usd"],
                    mode="lines+markers",
                    line=dict(color="#1F77B4", width=2),
                    marker=dict(size=5),
                    name="총 평가금액 (USD)",
                ))
                fig_tot.update_layout(
                    title="📈 총 평가금액 시계열",
                    yaxis_title="USD",
                    height=280, margin=dict(l=40, r=20, t=50, b=40),
                    hovermode="x unified",
                )
                st.plotly_chart(fig_tot, width="stretch")
            else:
                st.caption(
                    "📈 총 평가금액 시계열: 1일치만 있어 차트 미표시 "
                    "(매일 누적 후 활성화)"
                )

            # ── ② 자산별 비중 stacked area ──
            if df_state["date"].nunique() >= 2:
                df_pivot = df_state.pivot_table(
                    index="date", columns="ticker", values="weight_pct",
                    aggfunc="last",
                ).fillna(0)
                # 비중 큰 순 정렬
                col_order = df_pivot.iloc[-1].sort_values(ascending=False).index
                df_pivot = df_pivot[col_order]

                fig_w = _go.Figure()
                for col in df_pivot.columns:
                    fig_w.add_trace(_go.Scatter(
                        x=df_pivot.index, y=df_pivot[col],
                        mode="lines", stackgroup="one",
                        name=col,
                    ))
                fig_w.update_layout(
                    title="🥧 자산별 비중 변동 (stacked %)",
                    yaxis=dict(title="비중 %", range=[0, 100]),
                    height=320, margin=dict(l=40, r=20, t=50, b=40),
                    hovermode="x unified",
                )
                st.plotly_chart(fig_w, width="stretch")

            # ── ③ 자산별 PnL bar (현재 시점) + ④ 자산별 MDD bar ──
            if latest:
                col_pnl, col_mdd = st.columns(2)
                with col_pnl:
                    df_pnl = _pd.DataFrame([
                        {"ticker": r["ticker"],
                         "pnl_pct": r.get("pnl_pct"),
                         "is_sat": r.get("is_satellite", 0)}
                        for r in latest if r.get("pnl_pct") is not None
                    ])
                    df_pnl = df_pnl.sort_values("pnl_pct", ascending=True)
                    if not df_pnl.empty:
                        df_pnl["color"] = df_pnl["pnl_pct"].apply(
                            lambda v: "#2E8B57" if v >= 0 else "#D85A30"
                        )
                        fig_pnl = _go.Figure(_go.Bar(
                            x=df_pnl["pnl_pct"], y=df_pnl["ticker"],
                            orientation="h",
                            marker=dict(color=df_pnl["color"]),
                            text=[f"{v:+.1f}%" for v in df_pnl["pnl_pct"]],
                            textposition="outside",
                        ))
                        fig_pnl.update_layout(
                            title="💰 자산별 손익률 (현재)",
                            xaxis_title="PnL %",
                            height=300, margin=dict(l=40, r=20, t=50, b=40),
                        )
                        st.plotly_chart(fig_pnl, width="stretch")

                with col_mdd:
                    df_mdd = _pd.DataFrame([
                        {"ticker": r["ticker"],
                         "mdd": r.get("mdd_from_peak"),
                         "is_sat": r.get("is_satellite", 0)}
                        for r in latest if r.get("mdd_from_peak") is not None
                    ])
                    df_mdd = df_mdd.sort_values("mdd", ascending=False)
                    if not df_mdd.empty:
                        fig_mdd = _go.Figure(_go.Bar(
                            x=df_mdd["mdd"], y=df_mdd["ticker"],
                            orientation="h",
                            marker=dict(color="#BA7517"),
                            text=[f"{v:+.1f}%" for v in df_mdd["mdd"]],
                            textposition="outside",
                        ))
                        fig_mdd.update_layout(
                            title="📉 자산별 252일 MDD",
                            xaxis_title="MDD %",
                            height=300, margin=dict(l=40, r=20, t=50, b=40),
                        )
                        st.plotly_chart(fig_mdd, width="stretch")

            # ── ⑤ 상세 테이블 (현재 시점) ──
            if latest:
                with st.expander("📋 현재 함대 상세 테이블", expanded=False):
                    df_tbl = _pd.DataFrame(latest)
                    show_cols = [
                        "ticker", "shares", "current_price", "avg_cost_usd",
                        "market_value_usd", "weight_pct", "target_weight_pct",
                        "drift_pct", "pnl_pct", "pnl_usd",
                        "daily_ret_pct", "mdd_from_peak", "is_satellite",
                    ]
                    df_tbl = df_tbl[[c for c in show_cols if c in df_tbl.columns]]
                    st.dataframe(df_tbl, hide_index=True, width="stretch")

            # ── 데이터 누적 안내 ──
            n_dates = df_state["date"].nunique()
            if n_dates < 30:
                st.caption(
                    f"💡 현재 누적 {n_dates}일 — 매일 09/15 KST 자동 추가. "
                    "1주 이상 누적 시 시계열 분석 의미 시작."
                )
    except Exception as _ts_e:
        st.error(f"함대 시계열 로드 실패: {_ts_e}")

    st.markdown("---")

    # ══════════════════════════════════════════
    # ③ 세금 계산 + TLH 게이지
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
                except (TypeError, ValueError): pass
                return ""

            df_r["실현손익_표시"] = df_r["실현손익"].map(lambda v: f"{v:+,.0f}원")
            df_show = df_r[["날짜","티커","수량","실현손익_표시"]].rename(
                columns={"실현손익_표시": "실현손익"}
            )
            styled = df_show.style.map(_color_gain, subset=["실현손익"])
            st.dataframe(styled, width='stretch', hide_index=True)
        else:
            st.info(f"{selected_year}년 실현 손익 내역이 없습니다.")

    except Exception as e:
        st.error(f"세금 계산 실패: {e}")

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Tab 2: 투자 일지 (v4.4 — 일간/주간 추가, 유형별 동적 폼)
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

elif is_tab2:
    st.subheader("📓 투자 일지")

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
            ("📺 PART 9. 외부 시각 아카이브 (방송·유튜브·뉴스)",
             "오늘 참고한 외부 전문가 시각을 어떻게 수용/거부/보완할지 기록. "
             "상단 '📺 오늘의 외부 시각' 프리뷰 참고.",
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

    def _render_broadcast_archive(target_date: str) -> None:
        """
        v4.7 Phase2⑤: 지정 날짜의 broadcast_log 기록을 읽기 전용 expander로 표시.
        일간 일지(daily) PART 9 '외부 시각 아카이브' 작성 시 참고용.
        """
        try:
            con = get_connection()
            df_bc = pd.read_sql_query("""
                SELECT date, title, core_claim, verify_date, verify_result, linked_indicator
                  FROM broadcast_log
                 WHERE date = ?
                 ORDER BY id ASC
            """, con, params=(target_date,))
            con.close()
        except Exception as e:
            st.caption(f"📺 외부 시각 조회 실패: {e}")
            return

        _cnt = len(df_bc)
        with st.expander(f"📺 오늘의 외부 시각 ({target_date}) — {_cnt}건", expanded=(_cnt > 0)):
            if _cnt == 0:
                st.caption("🗒️ 해당 날짜에 등록된 broadcast_log 기록이 없습니다. "
                           "방송/유튜브/뉴스 시청 후 broadcast_log 페이지에서 등록해주세요.")
                return
            for _, r in df_bc.iterrows():
                _t = (r.get("title") or "").strip() or "(제목 없음)"
                _c = (r.get("core_claim") or "").strip() or "—"
                _vr = (r.get("verify_result") or "").strip()
                _vd = (r.get("verify_date") or "").strip()
                _li = (r.get("linked_indicator") or "").strip()
                _vr_badge = {
                    "correct": "✅ 적중", "wrong": "❌ 틀림",
                    "partial": "🟡 부분", "pending": "⏳ 검증 대기",
                }.get(_vr, "⏳ 미검증")
                _meta = []
                if _li: _meta.append(f"🏷️ {_li}")
                if _vd: _meta.append(f"📅 검증일 {_vd}")
                _meta.append(_vr_badge)
                st.markdown(f"**{_t}**  \n— {_c}  \n<small>{'  |  '.join(_meta)}</small>",
                            unsafe_allow_html=True)
                st.divider()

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

        # v4.7 Phase2⑤: daily 일지 작성 시 당일 broadcast_log 프리뷰
        if j_type == "daily":
            _render_broadcast_archive(j_date.isoformat())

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

            submitted = st.form_submit_button("💾 일지 저장", width='stretch')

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
                    except Exception:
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
                    except Exception:
                        return "-"

                df_j["tags"]        = df_j["tags"].apply(_format_tags)
                df_j["review_type"] = df_j["review_type"].map(lambda x: TYPE_KR.get(x, x))
                df_j["ticker"]      = df_j["ticker"].fillna("")

                df_show = df_j[["id", "date", "review_type", "ticker", "tags", "미리보기", "created_at"]].copy()
                df_show.columns = ["ID", "날짜", "유형", "티커", "태그", "미리보기", "작성일"]
                # 작성일 짧게
                df_show["작성일"] = df_show["작성일"].str[:10]

                st.dataframe(df_show, width='stretch', hide_index=True)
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

                                # v4.7 Phase2⑤: daily 일지 편집 시 당일 broadcast_log 프리뷰
                                if e_type_current == "daily":
                                    _render_broadcast_archive(str(target_data['date'])[:10])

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
                                        if st.form_submit_button("💾 수정 내용 저장", width='stretch'):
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
                                        if st.form_submit_button("🗑️ 이 일지 영구 삭제", type="primary", width='stretch'):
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


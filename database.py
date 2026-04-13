# ══════════════════════════════════════════════
# 크로노스 함대 — SQLite 데이터베이스 v2
# ══════════════════════════════════════════════

import sqlite3
import os
from datetime import datetime
import pytz

import os

# 구글 드라이브 DB 경로 (동기화용)
# 드라이브 문자가 컴퓨터마다 다를 수 있으므로 자동 탐색
def _find_db_path():
    candidates = [
        # 구글 드라이브 가능한 경로들
        r"G:\내 드라이브\chronos-fleet-db\chronos.db",
        r"G:\My Drive\chronos-fleet-db\chronos.db",
        r"H:\내 드라이브\chronos-fleet-db\chronos.db",
        r"H:\My Drive\chronos-fleet-db\chronos.db",
        r"I:\내 드라이브\chronos-fleet-db\chronos.db",
        r"I:\My Drive\chronos-fleet-db\chronos.db",
    ]
    for path in candidates:
        if os.path.exists(os.path.dirname(path)):
            return path
    # 구글 드라이브 못 찾으면 로컬 fallback
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(BASE_DIR, "data", "chronos.db")

DB_PATH = _find_db_path()
KST = pytz.timezone("Asia/Seoul")


def get_connection():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    return sqlite3.connect(DB_PATH)


def init_db():
    conn = get_connection()
    c = conn.cursor()

    # 시장 지표 테이블
    c.execute("""
        CREATE TABLE IF NOT EXISTS market_indicators (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            date       TEXT NOT NULL,
            keyword    TEXT NOT NULL,
            value      REAL,
            created_at TEXT DEFAULT (datetime('now')),
            UNIQUE(date, keyword)
        )
    """)

    # QQQ SMA 판정 테이블
    c.execute("""
        CREATE TABLE IF NOT EXISTS qqq_sma (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            date        TEXT NOT NULL UNIQUE,
            current     REAL,
            sma20       REAL,
            diff_pct    REAL,
            consec_days INTEGER,
            status      TEXT,
            created_at  TEXT DEFAULT (datetime('now'))
        )
    """)

    # 포트폴리오 ETF 테이블
    c.execute("""
        CREATE TABLE IF NOT EXISTS portfolio_etf (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            date        TEXT NOT NULL,
            ticker      TEXT NOT NULL,
            price       REAL,
            ret_1m      REAL,
            ret_3m      REAL,
            ret_6m      REAL,
            sma20       REAL,
            sma20_st    TEXT,
            sma60       REAL,
            sma60_st    TEXT,
            sma120      REAL,
            sma120_st   TEXT,
            sma200      REAL,
            sma200_st   TEXT,
            corr_21d    REAL,
            corr_63d    REAL,
            corr_252d   REAL,
            created_at  TEXT DEFAULT (datetime('now')),
            UNIQUE(date, ticker)
        )
    """)

    # 풋콜 히스토리 테이블
    c.execute("""
        CREATE TABLE IF NOT EXISTS put_call_history (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            date       TEXT NOT NULL UNIQUE,
            pc_total   REAL,
            pc_equity  REAL,
            pc_index   REAL,
            skew       REAL,
            created_at TEXT DEFAULT (datetime('now'))
        )
    """)

    # 매매 기록 테이블
    c.execute("""
        CREATE TABLE IF NOT EXISTS trades (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            date       TEXT NOT NULL,
            ticker     TEXT NOT NULL,
            action     TEXT NOT NULL,
            quantity   REAL,
            price      REAL,
            amount_krw REAL,
            memo       TEXT,
            created_at TEXT DEFAULT (datetime('now'))
        )
    """)

    # 수동 입력 지표 테이블
    c.execute("""
        CREATE TABLE IF NOT EXISTS manual_indicators (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            date       TEXT NOT NULL,
            keyword    TEXT NOT NULL,
            value      REAL,
            memo       TEXT,
            created_at TEXT DEFAULT (datetime('now')),
            UNIQUE(date, keyword)
        )
    """)

    conn.commit()
    conn.close()
    print("✅ DB 초기화 완료")
    init_new_tables()


def save_indicators(date_str, fred_data, yahoo_data, fg_data):
    conn = get_connection()
    c = conn.cursor()
    rows = []

    # FRED
    for keyword, value in fred_data.items():
        if value is not None:
            rows.append((date_str, keyword, value))

    # Yahoo 시장 지표
    for keyword, val in yahoo_data.items():
        if isinstance(val, dict):
            if val.get("price") is not None:
                rows.append((date_str, keyword, val["price"]))
        elif val is not None:
            rows.append((date_str, keyword, val))

    # Fear & Greed
    if fg_data.get("GRID") is not None:
        rows.append((date_str, "GRID", fg_data["GRID"]))

    c.executemany("""
        INSERT OR REPLACE INTO market_indicators (date, keyword, value)
        VALUES (?, ?, ?)
    """, rows)

    conn.commit()
    conn.close()
    print(f"✅ 시장 지표 저장: {date_str} ({len(rows)}개)")


def save_portfolio(date_str, portfolio_data):
    conn = get_connection()
    c = conn.cursor()

    for ticker, d in portfolio_data.items():
        if not d:
            continue
        c.execute("""
            INSERT OR REPLACE INTO portfolio_etf
                (date, ticker, price, ret_1m, ret_3m, ret_6m,
                 sma20, sma20_st, sma60, sma60_st,
                 sma120, sma120_st, sma200, sma200_st,
                 corr_21d, corr_63d, corr_252d, mdd_52w)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (
            date_str, ticker,
            d.get("price"),
            d.get("ret_1M"), d.get("ret_3M"), d.get("ret_6M"),
            d.get("sma20"),  d.get("sma20_status"),
            d.get("sma60"),  d.get("sma60_status"),
            d.get("sma120"), d.get("sma120_status"),
            d.get("sma200"), d.get("sma200_status"),
            d.get("corr_21d"), d.get("corr_63d"), d.get("corr_252d"),
            d.get("mdd_52w"),
        ))

    conn.commit()
    conn.close()
    print(f"✅ 포트폴리오 저장: {date_str} ({len(portfolio_data)}개)")


def save_put_call(date_str, pc_data):
    if not pc_data:
        return
    conn = get_connection()
    c = conn.cursor()
    c.execute("""
        INSERT OR REPLACE INTO put_call_history
            (date, pc_total, pc_equity, pc_index, skew)
        VALUES (?, ?, ?, ?, ?)
    """, (
        date_str,
        pc_data.get("PC_TOTAL"),
        pc_data.get("PC_EQUITY"),
        pc_data.get("PC_INDEX"),
        pc_data.get("SKEW"),
    ))
    conn.commit()
    conn.close()
    print(f"✅ 풋콜 저장: {date_str}")


def save_qqq_sma(date_str, sma_data):
    if not sma_data:
        return
    conn = get_connection()
    c = conn.cursor()
    c.execute("""
        INSERT OR REPLACE INTO qqq_sma
            (date, current, sma20, diff_pct, consec_days, status)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (
        date_str,
        sma_data.get("current"),
        sma_data.get("sma20"),
        sma_data.get("diff_pct"),
        sma_data.get("consec"),
        sma_data.get("status"),
    ))
    conn.commit()
    conn.close()
    print(f"✅ QQQ SMA 저장: {date_str}")


def save_manual(date_str, keyword, value, memo=""):
    """수동 입력 지표 저장 (Bull-Bear, ISM, FMS)"""
    conn = get_connection()
    c = conn.cursor()
    c.execute("""
        INSERT OR REPLACE INTO manual_indicators (date, keyword, value, memo)
        VALUES (?, ?, ?, ?)
    """, (date_str, keyword, value, memo))
    conn.commit()
    conn.close()
    print(f"✅ 수동 입력 저장: {keyword} = {value} ({date_str})")


def load_latest(table="market_indicators"):
    conn = get_connection()
    c = conn.cursor()
    if table == "market_indicators":
        c.execute("""
            SELECT keyword, value, date FROM market_indicators
            WHERE date = (SELECT MAX(date) FROM market_indicators)
            ORDER BY keyword
        """)
    rows = c.fetchall()
    conn.close()
    return rows


def load_history(keyword, days=30):
    conn = get_connection()
    c = conn.cursor()
    c.execute("""
        SELECT date, value FROM market_indicators
        WHERE keyword = ?
        ORDER BY date DESC LIMIT ?
    """, (keyword, days))
    rows = c.fetchall()
    conn.close()
    return rows


if __name__ == "__main__":
    init_db()

    from collect_indicators import (
        fetch_fred_indicators,
        fetch_yahoo_indicators,
        fetch_portfolio_analysis,
        fetch_put_call_ratio,
        fetch_fear_greed,
        check_qqq_sma,
    )

    kst   = pytz.timezone("Asia/Seoul")
    today = datetime.now(kst).strftime("%Y-%m-%d")

    fred_data              = fetch_fred_indicators()
    yahoo_data             = fetch_yahoo_indicators()
    portfolio_data, closes = fetch_portfolio_analysis()
    pc_data                = fetch_put_call_ratio()
    fg_data                = fetch_fear_greed()
    sma_data               = check_qqq_sma()

    save_indicators(today, fred_data, yahoo_data, fg_data)
    save_portfolio(today, portfolio_data)
    save_put_call(today, pc_data)
    save_qqq_sma(today, sma_data)

    print("\n[최신 시장 지표]")
    for keyword, value, date in load_latest():
        print(f"  {keyword:25s}: {value}")


        # ══════════════════════════════════════════════════════════════════════
# 신규 테이블 4개 초기화 및 저장 함수 (Step 4)
# ══════════════════════════════════════════════════════════════════════

def init_new_tables():
    """
    regime_log, portfolio_holdings, action_log, hysteresis_state
    테이블을 생성한다. 이미 존재하면 무시.
    """
    con = get_connection()
    con.executescript("""
        CREATE TABLE IF NOT EXISTS regime_log (
            date               TEXT UNIQUE,
            priority           INTEGER,
            label              TEXT,
            active_rule        TEXT,
            qqq_mdd            REAL,
            vix                REAL,
            vix_ma5            REAL,
            move               REAL,
            hy_spread          REAL,
            ig_spread          REAL,
            sahm               REAL,
            real_rate          REAL,
            t10y2y             REAL,
            tnx                REAL,
            skew               REAL,
            pc_equity          REAL,
            fear_greed         REAL,
            usdkrw_zscore      REAL,
            qqq_sma20_status   TEXT,
            qqq_sma60_status   TEXT,
            macro_light        TEXT,
            action_items       TEXT,
            created_at         TEXT DEFAULT (datetime('now','localtime'))
        );

        CREATE TABLE IF NOT EXISTS portfolio_holdings (
            date        TEXT,
            ticker      TEXT,
            weight_pct  REAL,
            amount_krw  REAL,
            memo        TEXT,
            UNIQUE(date, ticker)
        );

        CREATE TABLE IF NOT EXISTS action_log (
            date             TEXT,
            suggested_action TEXT,
            executed         INTEGER DEFAULT 0,
            reason           TEXT,
            memo             TEXT
        );

        CREATE TABLE IF NOT EXISTS hysteresis_state (
            date         TEXT,
            indicator    TEXT,
            state        TEXT,
            triggered_at TEXT,
            UNIQUE(date, indicator)
        );
    """)
    con.commit()
    con.close()
    migrate_regime_log()


def save_hysteresis(date_str: str, hysteresis: dict) -> None:
    """
    히스테리시스 판정 결과를 hysteresis_state 테이블에 저장.

    Args:
        date_str   : 날짜 문자열 (YYYY-MM-DD)
        hysteresis : {"VIX": "ACTIVE", "MOVE": "INACTIVE", ...}
    """
    con = get_connection()
    for indicator, state in hysteresis.items():
        # ACTIVE로 새로 전환된 경우 triggered_at 기록
        cur = con.execute(
            "SELECT state FROM hysteresis_state WHERE indicator=? ORDER BY date DESC LIMIT 1",
            (indicator,)
        )
        prev = cur.fetchone()
        triggered_at = None
        if state == "ACTIVE" and (prev is None or prev[0] != "ACTIVE"):
            triggered_at = date_str

        con.execute("""
            INSERT INTO hysteresis_state (date, indicator, state, triggered_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(date, indicator) DO UPDATE SET
                state=excluded.state,
                triggered_at=COALESCE(excluded.triggered_at, hysteresis_state.triggered_at)
        """, (date_str, indicator, state, triggered_at))
    con.commit()
    con.close()


def save_action_log(date_str: str, suggested_action: str,
                    executed: int = 0, reason: str = "", memo: str = "") -> None:
    """
    매매 지시 이행 기록을 action_log 테이블에 저장.

    Args:
        date_str         : 날짜 문자열
        suggested_action : 시스템 권장 행동
        executed         : 이행 여부 (1=실행 / 0=미실행)
        reason           : 미실행 사유
        memo             : 메모
    """
    con = get_connection()
    con.execute("""
        INSERT INTO action_log (date, suggested_action, executed, reason, memo)
        VALUES (?, ?, ?, ?, ?)
    """, (date_str, suggested_action, executed, reason, memo))
    con.commit()
    con.close()


def save_portfolio_holdings(date_str: str, holdings: list) -> None:
    """
    현재 보유 비중을 portfolio_holdings 테이블에 저장.

    Args:
        date_str : 날짜 문자열
        holdings : [{"ticker": "QLD", "weight_pct": 20.0, "amount_krw": 0, "memo": ""}, ...]
    """
    con = get_connection()
    for h in holdings:
        con.execute("""
            INSERT INTO portfolio_holdings (date, ticker, weight_pct, amount_krw, memo)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(date, ticker) DO UPDATE SET
                weight_pct=excluded.weight_pct,
                amount_krw=excluded.amount_krw,
                memo=excluded.memo
        """, (date_str, h["ticker"], h["weight_pct"],
              h.get("amount_krw", 0), h.get("memo", "")))
    con.commit()
    con.close()
    

def migrate_portfolio_etf():
    """
    portfolio_etf 테이블에 mdd_52w 컬럼을 추가한다.
    이미 존재하면 무시.
    """
    con = get_connection()
    try:
        con.execute("ALTER TABLE portfolio_etf ADD COLUMN mdd_52w REAL")
        print("  컬럼 추가: mdd_52w REAL")
    except Exception:
        pass
    con.commit()
    con.close()

def get_anthropic_key() -> str | None:
    """secrets.json에서 Anthropic API 키를 읽어 반환."""
    try:
        secrets_path = os.path.join(os.path.dirname(DB_PATH), "secrets.json")
        if os.path.exists(secrets_path):
            import json
            with open(secrets_path, encoding="utf-8") as f:
                s = json.load(f)
            return s.get("ANTHROPIC_API_KEY") or None
    except Exception:
        return None 

def get_gemini_key() -> str | None:
    """secrets.json에서 Gemini API 키를 읽어 반환."""
    try:
        secrets_path = os.path.join(os.path.dirname(DB_PATH), "secrets.json")
        if os.path.exists(secrets_path):
            import json
            with open(secrets_path, encoding="utf-8") as f:
                s = json.load(f)
            return s.get("GEMINI_API_KEY") or None
    except Exception:
        return None       
    
def migrate_regime_log():
    """regime_log에 v4.0 신규 컬럼 추가"""
    con = get_connection()
    for col in ["gear_state TEXT", "vix_weather TEXT"]:
        try:
            con.execute(f"ALTER TABLE regime_log ADD COLUMN {col}")
        except Exception:
            pass
    con.commit()
    con.close()  

def get_active_tickers() -> list:
    """trades 기반으로 현재 순보유량 > 0인 티커 반환 (CASH 제외)."""
    try:
        con = get_connection()
        cur = con.execute("""
            SELECT ticker FROM trades
            WHERE ticker != 'CASH'
            GROUP BY ticker
            HAVING SUM(CASE WHEN action='BUY' THEN quantity ELSE -quantity END) > 0.0001
        """)
        tickers = [row[0] for row in cur.fetchall()]
        con.close()
        return tickers
    except Exception as e:
        print(f"❌ 보유 종목 조회 실패: {e}")
        return []    
    
def delete_trade(row_id: int):
    """v4.32: 매매 기록 삭제 (rowid 기반) + 연쇄 삭제(Smart Cascading)"""
    try:
        # (수정) 불필요한 from database import ... 줄 제거
        con = get_connection()
        
        # 1. 삭제할 본거래 정보 확인 (날짜, 티커, 금액)
        cur = con.execute("SELECT date, ticker, amount_krw FROM trades WHERE rowid = ?", (row_id,))
        target = cur.fetchone()
        
        if target:
            target_date, target_ticker, target_amount = target
            # 2. 본거래가 CASH가 아닐 때만 [자동현금동기화] 기록을 찾아 동반 삭제
            if target_ticker != 'CASH':
                con.execute("""
                    DELETE FROM trades 
                    WHERE date = ? 
                      AND amount_krw = ? 
                      AND ticker = 'CASH'
                      AND memo LIKE '%[자동현금동기화]%'
                """, (target_date, target_amount))
            
        # 3. 본거래 삭제
        con.execute("DELETE FROM trades WHERE rowid = ?", (row_id,))
        con.commit()
        con.close()
        return True
    except Exception as e:
        print(f"[database] 매매 기록 삭제 실패: {e}")
        return False    
    
def update_trade(row_id: int, date_str: str, action: str, ticker: str, quantity: float, price: float, amount_krw: float, memo: str):
    """v4.31: 매매 기록 수정 기능 (메모 포함)"""
    try:
        from database import get_connection
        con = get_connection()
        con.execute("""
            UPDATE trades 
            SET date = ?, action = ?, ticker = ?, quantity = ?, price = ?, amount_krw = ?, memo = ?
            WHERE rowid = ?
        """, (date_str, action, ticker, float(quantity), float(price), float(amount_krw), memo, row_id))
        con.commit()
        con.close()
        return True
    except Exception as e:
        print(f"[database] 매매 기록 수정 실패: {e}")
        return False    
    
import sqlite3
from database import DB_PATH

def upgrade_journal_table():
    """v4.31: 투자 일지 테이블에 매매 연동 컬럼 추가"""
    try:
        con = get_connection()
        # linked_trades 컬럼 추가 (JSON 형태의 문자열 저장용)
        con.execute("ALTER TABLE trade_journal ADD COLUMN linked_trades TEXT")
        con.commit()
        con.close()
    except Exception:
        pass # 이미 컬럼이 있으면 무시    

def delete_journal(row_id: int):
    """v4.31: 투자 일지 삭제"""
    try:
        from database import get_connection
        con = get_connection()
        con.execute("DELETE FROM trade_journal WHERE id = ?", (row_id,))
        con.commit()
        con.close()
        return True
    except Exception as e:
        print(f"[database] 일지 삭제 실패: {e}")
        return False

def update_journal(row_id: int, date_str: str, ticker: str, review_type: str, tags_json: str, intent: str, expected: str, actual_result: str, error_found: str, lesson: str, linked_trades_json: str, body_json: str = None):
    """v4.4: 투자 일지 수정 (body JSON 포함)"""
    try:
        from database import get_connection
        con = get_connection()
        con.execute("""
            UPDATE trade_journal
            SET date = ?, ticker = ?, review_type = ?, tags = ?, intent = ?, expected = ?,
                actual_result = ?, error_found = ?, lesson = ?, linked_trades = ?, body = ?,
                updated_at = datetime('now','localtime')
            WHERE id = ?
        """, (date_str, ticker, review_type, tags_json, intent, expected, actual_result, error_found, lesson, linked_trades_json, body_json, row_id))
        con.commit()
        con.close()
        return True
    except Exception as e:
        print(f"[database] 일지 수정 실패: {e}")
        return False
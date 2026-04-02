# ══════════════════════════════════════════════
# 크로노스 함대 — SQLite 데이터베이스
# 수집한 지표를 날짜별로 저장/조회
# ══════════════════════════════════════════════

import sqlite3
import os
from datetime import datetime
import pytz

DB_PATH = "D:/chronos-fleet/data/chronos.db"
KST = pytz.timezone("Asia/Seoul")


def get_connection():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    return sqlite3.connect(DB_PATH)


def init_db():
    """테이블 초기 생성 (없으면 만들고, 있으면 스킵)"""
    conn = get_connection()
    c = conn.cursor()

    # 시장 지표 테이블
    c.execute("""
        CREATE TABLE IF NOT EXISTS market_indicators (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            date        TEXT NOT NULL,
            keyword     TEXT NOT NULL,
            value       REAL,
            created_at  TEXT DEFAULT (datetime('now')),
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

    # 매매 기록 테이블 (달력용)
    c.execute("""
        CREATE TABLE IF NOT EXISTS trades (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            date        TEXT NOT NULL,
            ticker      TEXT NOT NULL,
            action      TEXT NOT NULL,  -- BUY / SELL
            quantity    REAL,
            price       REAL,
            amount_krw  REAL,
            memo        TEXT,
            created_at  TEXT DEFAULT (datetime('now'))
        )
    """)

    conn.commit()
    conn.close()
    print("✅ DB 초기화 완료:", DB_PATH)


def save_indicators(date_str, fred_data, yahoo_data):
    """FRED + Yahoo 지표를 market_indicators 테이블에 저장"""
    conn = get_connection()
    c = conn.cursor()

    rows = []

    # FRED 지표
    for keyword, value in fred_data.items():
        if value is not None:
            rows.append((date_str, keyword, value))

    # Yahoo 지표 (price만 저장)
    yahoo_map = {
        "WTI":   yahoo_data.get("WTI",  {}).get("price"),
        "CPER":  yahoo_data.get("CPER", {}).get("price"),
        "GLD":   yahoo_data.get("GLD",  {}).get("price"),
        "DXY":   yahoo_data.get("DXY",  {}).get("price"),
        "HYG":   yahoo_data.get("HYG",  {}).get("price"),
        "QQQ":   yahoo_data.get("QQQ",  {}).get("price"),
        "VIX":   yahoo_data.get("VIX",  {}).get("price"),
        "COPPER_GOLD_RATIO": yahoo_data.get("COPPER_GOLD_RATIO"),
        "GLD_1W":  yahoo_data.get("GLD_1W"),
        "GLD_1M":  yahoo_data.get("GLD_1M"),
        "DXY_1W":  yahoo_data.get("DXY_1W"),
        "DXY_1M":  yahoo_data.get("DXY_1M"),
        "WTI_1W":  yahoo_data.get("WTI_1W"),
        "WTI_1M":  yahoo_data.get("WTI_1M"),
        "HYG_1W":  yahoo_data.get("HYG_1W"),
        "HYG_1M":  yahoo_data.get("HYG_1M"),
    }

    for keyword, value in yahoo_map.items():
        if value is not None:
            rows.append((date_str, keyword, value))

    c.executemany("""
        INSERT OR REPLACE INTO market_indicators (date, keyword, value)
        VALUES (?, ?, ?)
    """, rows)

    conn.commit()
    conn.close()
    print(f"✅ 지표 저장 완료: {date_str} ({len(rows)}개)")


def save_qqq_sma(date_str, sma_data):
    """QQQ SMA 판정 결과 저장"""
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
    print(f"✅ QQQ SMA 저장 완료: {date_str}")


def load_latest_indicators():
    """가장 최근 날짜 지표 전체 조회"""
    conn = get_connection()
    c = conn.cursor()
    c.execute("""
        SELECT keyword, value, date
        FROM market_indicators
        WHERE date = (SELECT MAX(date) FROM market_indicators)
        ORDER BY keyword
    """)
    rows = c.fetchall()
    conn.close()
    return rows


def load_history(keyword, days=30):
    """특정 지표의 최근 N일 이력 조회"""
    conn = get_connection()
    c = conn.cursor()
    c.execute("""
        SELECT date, value
        FROM market_indicators
        WHERE keyword = ?
        ORDER BY date DESC
        LIMIT ?
    """, (keyword, days))
    rows = c.fetchall()
    conn.close()
    return rows


if __name__ == "__main__":
    init_db()

    # 테스트: 현재 데이터 저장
    from collect_indicators import (
        fetch_fred_indicators,
        fetch_yahoo_indicators,
        check_qqq_sma,
    )
    from datetime import datetime
    import pytz

    kst = pytz.timezone("Asia/Seoul")
    today = datetime.now(kst).strftime("%Y-%m-%d")

    fred_data  = fetch_fred_indicators()
    yahoo_data = fetch_yahoo_indicators()
    sma_data   = check_qqq_sma()

    save_indicators(today, fred_data, yahoo_data)
    save_qqq_sma(today, sma_data)

    print("\n[저장된 최신 지표]")
    rows = load_latest_indicators()
    for keyword, value, date in rows:
        print(f"  {keyword:25s}: {value}  ({date})")
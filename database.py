# ══════════════════════════════════════════════
# 크로노스 함대 — SQLite 데이터베이스 v2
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

    tickers = ["QLD","QQQ","RSSB","EDV","KMLM","CTA","GDE",
               "AVUV","RSP","SPY","QUAL","RSST","RSSY","SGOV"]

    for ticker in tickers:
        d = portfolio_data.get(ticker)
        if not d:
            continue
        c.execute("""
            INSERT OR REPLACE INTO portfolio_etf
                (date, ticker, price, ret_1m, ret_3m, ret_6m,
                 sma20, sma20_st, sma60, sma60_st,
                 sma120, sma120_st, sma200, sma200_st,
                 corr_21d, corr_63d, corr_252d)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (
            date_str, ticker,
            d.get("price"),
            d.get("ret_1M"), d.get("ret_3M"), d.get("ret_6M"),
            d.get("sma20"),  d.get("sma20_status"),
            d.get("sma60"),  d.get("sma60_status"),
            d.get("sma120"), d.get("sma120_status"),
            d.get("sma200"), d.get("sma200_status"),
            d.get("corr_21d"), d.get("corr_63d"), d.get("corr_252d"),
        ))

    conn.commit()
    conn.close()
    print(f"✅ 포트폴리오 저장: {date_str} ({len(tickers)}개)")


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
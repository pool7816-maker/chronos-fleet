from datetime import date, timedelta
from pathlib import Path

import pytest

import database as db
from analyzers import regime
from analyzers import portfolio_state
from analyzers.position_checkpoint import load_checkpoints, set_checkpoint


def _future() -> str:
    return (date.today() + timedelta(days=1)).isoformat()


def test_future_manual_and_market_inputs_are_rejected_without_rows(temp_db):
    future = _future()
    assert db.save_manual(future, "AAII_BULL_BEAR", 1.0, "future") is False
    with pytest.raises(ValueError, match="future"):
        db.save_market_indicator_rows([(future, "VIX", 20.0)])
    with temp_db.conn() as con:
        assert con.execute(
            "SELECT COUNT(*) FROM manual_indicators WHERE date=?", (future,)
        ).fetchone()[0] == 0
        assert con.execute(
            "SELECT COUNT(*) FROM market_indicators WHERE date=?", (future,)
        ).fetchone()[0] == 0


def test_future_indicator_observation_date_rolls_back_value_and_lineage(temp_db):
    today = db.kst_today().isoformat()
    future = (db.kst_today() + timedelta(days=1)).isoformat()
    with pytest.raises(ValueError, match="future"):
        db.save_market_indicator_rows(
            [(today, "VIX", 20.0)],
            lineage={
                "VIX": {
                    "source": "test",
                    "observation_date": future,
                    "fetch_status": "ok",
                }
            },
            run_id="future-observation",
        )
    with temp_db.conn() as con:
        assert con.execute(
            "SELECT COUNT(*) FROM market_indicators WHERE keyword='VIX'"
        ).fetchone()[0] == 0
        assert con.execute(
            "SELECT COUNT(*) FROM indicator_meta WHERE keyword='VIX'"
        ).fetchone()[0] == 0


def test_future_price_asof_is_rejected_at_etf_and_snapshot_write_boundaries(temp_db):
    today = db.kst_today().isoformat()
    future = (db.kst_today() + timedelta(days=1)).isoformat()
    with pytest.raises(ValueError, match="future"):
        db.save_portfolio(today, {"QQQ": {"price": 100.0, "price_asof": future}})
    result = db.publish_portfolio_snapshot(
        today, [], [], source_revision=db.get_trade_revision(), price_asof=future,
    )
    assert result["status"] == "failed"
    with temp_db.conn() as con:
        assert con.execute("SELECT COUNT(*) FROM portfolio_etf").fetchone()[0] == 0
        assert con.execute(
            "SELECT COUNT(*) FROM portfolio_snapshot_meta WHERE published_at IS NOT NULL"
        ).fetchone()[0] == 0


def test_future_trade_group_and_checkpoint_are_rejected(temp_db):
    future = _future()
    legs = [
        {"date": future, "ticker": "QLD", "action": "BUY",
         "quantity": 1, "price": 100.0, "amount_krw": 130_000,
         "memo": "future", "leg_type": "ASSET"},
        {"date": future, "ticker": "CASH", "action": "SELL",
         "quantity": 100.0, "price": 1.0, "amount_krw": 130_000,
         "memo": "future", "leg_type": "AUTO_CASH"},
    ]
    with temp_db.conn() as con:
        with pytest.raises(ValueError, match="future"):
            db.create_trade_group(con, legs)
    assert set_checkpoint("QLD", future, 1, cost_usd=100.0) is False
    with temp_db.conn() as con:
        assert con.execute("SELECT COUNT(*) FROM trades").fetchone()[0] == 0
        assert con.execute("SELECT COUNT(*) FROM position_checkpoint").fetchone()[0] == 0


def test_authority_loader_ignores_out_of_band_future_snapshot(temp_db):
    from tests.conftest import snap_rows

    today = date.today().isoformat()
    future = _future()
    rev = db.get_trade_revision()
    assert db.publish_portfolio_snapshot(
        today, *snap_rows({"QLD": 100.0}), source_revision=rev
    )["status"] == "complete"
    daily_rows, holding_rows = snap_rows({"RSSB": 100.0})
    with temp_db.conn() as con:
        con.execute(
            "INSERT INTO portfolio_snapshot_meta("
            "date,last_attempt_at,published_at,published_row_count,status,source_revision) "
            "VALUES(?,datetime('now'),datetime('now'),?,'complete',?)",
            (future, len(daily_rows), rev),
        )
        con.executemany(
            "INSERT INTO portfolio_holdings(date,ticker,weight_pct) VALUES(?,?,?)",
            [(future, row["ticker"], row["weight_pct"]) for row in holding_rows],
        )
        columns = db._PDS_COLS
        con.executemany(
            f"INSERT INTO portfolio_daily_state({','.join(columns)}) "
            f"VALUES({','.join('?' for _ in columns)})",
            [
                tuple(future if column == "date" else row.get(column)
                      for column in columns)
                for row in daily_rows
            ],
        )

    auth = db.load_authoritative_portfolio_snapshot()
    assert auth["date"] == today
    assert auth["holdings"] == {"QLD": 100.0}
    assert auth["source_revision"] == rev


def test_regime_and_checkpoint_readers_ignore_out_of_band_future_rows(temp_db):
    today = date.today().isoformat()
    future = _future()
    with temp_db.conn() as con:
        con.executemany(
            "INSERT INTO market_indicators(date,keyword,value) VALUES(?,?,?)",
            [(today, "VIX", 20.0), (future, "VIX", 99.0)],
        )
        con.executemany(
            "INSERT INTO manual_indicators(date,keyword,value,memo) VALUES(?,?,?,?)",
            [(today, "AAII_BULL_BEAR", 1.0, "today"),
             (future, "AAII_BULL_BEAR", 9.0, "future")],
        )
        con.executemany(
            "INSERT INTO position_checkpoint(ticker,as_of_date,quantity) VALUES(?,?,?)",
            [("QLD", today, 1.0), ("QLD", future, 999.0)],
        )

    assert regime._get("VIX") == 20.0
    assert regime._get_manual("AAII_BULL_BEAR") == 1.0
    assert load_checkpoints()["QLD"] == [{
        "as_of_date": today,
        "quantity": 1.0,
        "cost_krw": None,
        "cost_usd": None,
    }]


def test_regime_price_and_mdd_helpers_ignore_future_materializations(temp_db):
    today = date.today().isoformat()
    past = (date.today() - timedelta(days=1)).isoformat()
    future = _future()
    with temp_db.conn() as con:
        con.executemany(
            "INSERT INTO portfolio_etf"
            "(date,ticker,price,price_asof,ret_3m,ret_6m,mdd_52w,sma20_st,sma60_st) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            [
                (past, "QQQ", 100.0, past, 1.0, 2.0, -5.0,
                 "추세 유지", "추세 유지"),
                (future, "QQQ", 10.0, future, -90.0, -90.0, -90.0,
                 "붕괴", "붕괴"),
            ],
        )

        prices, asof = portfolio_state._get_current_prices(con, today)

    assert prices["QQQ"] == 100.0
    assert asof["QQQ"] == past
    assert regime._get_etf_returns("QQQ") == {
        "date": past, "ret_3m": 1.0, "ret_6m": 2.0,
    }
    assert regime._calc_qqq_mdd(allow_network_fallback=False) == -0.05


def test_tlt_month_return_ignores_future_row(temp_db):
    cursor = date.today()
    business_days = []
    while len(business_days) < 22:
        if cursor.weekday() < 5:
            business_days.append(cursor)
        cursor -= timedelta(days=1)
    business_days.reverse()
    rows = [
        (day.isoformat(), "TLT", float(100 + index))
        for index, day in enumerate(business_days)
    ]
    rows.append((_future(), "TLT", 1000.0))
    with temp_db.conn() as con:
        con.executemany(
            "INSERT INTO market_indicators(date,keyword,value) VALUES(?,?,?)", rows)

    assert regime._get_tlt_1m() == 21.0


@pytest.mark.parametrize(
    ("path", "key_tokens"),
    [
        ("pages/02_manual_input.py", (
            'key="bb_date"', 'key="ism_m_date"', 'key="ism_s_date"',
            'key="fms_date"')),
        ("pages/04_trades.py", (
            'key="trade_date_main"', 'key="sat_date"', 'key="cash_date"',
            'key="dividend_date"', 'key="cp_date_in"',
            'key=f"edit_trade_date_')),
    ],
)
def test_event_date_widgets_declare_kst_today_as_maximum(path, key_tokens):
    source = Path(path).read_text(encoding="utf-8")
    for key_token in key_tokens:
        position = source.index(key_token)
        window = source[max(0, position - 260):position + len(key_token)]
        assert "max_value=kst_today()" in window, key_token


def test_manual_latest_reads_ignore_future_rows_in_ui_source(temp_db):
    """Exercise the actual page helpers, including their real query delegate.

    Loading just these AST function nodes avoids running the Streamlit page.
    Moving SQL to a shared reader must retain the page's KST cutoff behavior.
    """
    import ast
    from contextlib import closing
    from indicator_display import read_market_indicator, empty_reading

    today = db.kst_today().isoformat()
    future = (db.kst_today() + timedelta(days=1)).isoformat()
    with temp_db.conn() as con:
        con.executemany(
            "INSERT INTO manual_indicators(date,keyword,value,memo) VALUES(?,?,?,?)",
            [(today,"DISPLAY_TEST",1.0,"today"),(future,"DISPLAY_TEST",99.0,"future")],
        )
        con.executemany(
            "INSERT INTO market_indicators(date,keyword,value) VALUES(?,?,?)",
            [(today,"DISPLAY_TEST",2.0),(future,"DISPLAY_TEST",99.0)],
        )
        con.execute(
            "INSERT INTO indicator_meta(date,keyword,source,observation_date,retrieved_at,run_id,fetch_status) "
            "VALUES(?,?,?,?,?,?,?)",
            (today,"DISPLAY_TEST","synthetic",today,f"{today}T00:00:00+09:00","future-ui-test","ok"),
        )
    source = ast.parse(Path("pages/02_manual_input.py").read_text(encoding="utf-8"))
    functions = [node for node in source.body if isinstance(node,ast.FunctionDef)
                 and node.name in {"_latest","_market_latest"}]
    assert len(functions)==2
    namespace = {"get_connection":db.get_connection,"kst_today":db.kst_today,
                 "closing":closing,"read_market_indicator":read_market_indicator,
                 "empty_reading":empty_reading}
    exec(compile(ast.Module(body=functions,type_ignores=[]),"manual_page_helpers","exec"),namespace)
    assert tuple(namespace["_latest"]("DISPLAY_TEST"))==(1.0,today)
    automatic=namespace["_market_latest"]("DISPLAY_TEST")
    assert automatic["value"]==2.0 and automatic["materialized_on"]==today
    assert automatic["observation_on"]==today


def test_current_portfolio_pages_bound_operational_reads_to_kst_today():
    trades = Path("pages/04_trades.py").read_text(encoding="utf-8")
    comparison = Path("pages/05_comparison.py").read_text(encoding="utf-8")
    history = Path("pages/03_history.py").read_text(encoding="utf-8")

    # The duplicate current-holdings tab was unreachable and is now removed.
    # Current holdings still come from the canonical, date-bounded publisher.
    assert "is_tab5" not in trades
    publisher = Path("analyzers/portfolio_state.py").read_text(encoding="utf-8")
    assert "build_positions(trades, as_of_date=as_of_date" in publisher
    assert "MAX(date) FROM portfolio_etf WHERE date <= ?" in publisher
    assert comparison.count("MAX(date) FROM portfolio_etf WHERE date<=?") >= 2
    assert "price_asof IS NULL OR price_asof<=?" in comparison
    assert "MAX(date) FROM portfolio_etf WHERE date<=?" in history


def test_dividend_summary_ignores_out_of_band_future_income(temp_db):
    today = db.kst_today().isoformat()
    future = (db.kst_today() + timedelta(days=1)).isoformat()
    with temp_db.conn() as con:
        con.executemany(
            "INSERT INTO trades(date,ticker,action,quantity,price,amount_krw,memo,leg_type) "
            "VALUES(?,'CASH','BUY',100,1.0,?,?,'DIVIDEND')",
            [
                (today, 130_000.0, "[배당] QLD"),
                (future, 999_999.0, "[배당] FUTURE"),
            ],
        )

    summary = db.get_dividend_summary(db.kst_today().year)
    assert summary["total_krw"] == 130_000
    assert summary["n"] == 1


def test_comparison_custom_period_applies_end_date_and_preserves_sync_warning():
    source = Path("pages/05_comparison.py").read_text(encoding="utf-8")
    assert "curve.index <= end_dt" in source
    assert "max_value=kst_today(), key=\"twr_custom_end\"" in source
    assert "_comparison_cash_sync_warning" in source
    assert "if _portfolio_guidance_ready else \"⛔ 권위 복구 대기\"" in source


def test_current_dashboard_sources_bound_latest_reads():
    paths = [
        "pages/01_dashboard.py",
        "pages/01_current_status.py",
    ]
    for path in paths:
        source = Path(path).read_text(encoding="utf-8")
        assert "kst_today" in source, path
    current = Path("pages/01_current_status.py").read_text(encoding="utf-8")
    assert "MAX(date) FROM portfolio_etf WHERE date<=?" in current


def test_shared_latest_helpers_ignore_out_of_band_future_rows(temp_db):
    from analyzers.bubble_zscore import _get_latest_value

    today = db.kst_today().isoformat()
    future = (db.kst_today() + timedelta(days=1)).isoformat()
    with temp_db.conn() as con:
        con.executemany(
            "INSERT INTO market_indicators(date,keyword,value) VALUES(?,?,?)",
            [(today, "BUBBLE_Z", 0.25), (future, "BUBBLE_Z", 9.99)],
        )
        con.executemany(
            "INSERT INTO factor_position(date,position,reason) VALUES(?,?,?)",
            [(today, "AVUV", "today"), (future, "QUAL", "future")],
        )

    assert _get_latest_value("BUBBLE_Z") == 0.25
    latest = {key: value for key, value, _date in db.load_latest()}
    assert latest["BUBBLE_Z"] == 0.25
    assert db.get_current_factor_position()["position"] == "AVUV"


def test_advisor_trade_context_ignores_out_of_band_future_trade(temp_db):
    from analyzers.ai_context import build_trades_context

    today = db.kst_today().isoformat()
    future = (db.kst_today() + timedelta(days=1)).isoformat()
    with temp_db.conn() as con:
        con.executemany(
            "INSERT INTO trades(date,ticker,action,quantity,price,memo,leg_type) "
            "VALUES(?,?,?,?,?,?,?)",
            [
                (today, "QLD", "BUY", 1.0, 100.0, "today", "ASSET"),
                (future, "QQQM", "BUY", 999.0, 1.0, "future", "ASSET"),
            ],
        )

    text, records = build_trades_context(10)
    assert [row["티커"] for row in records] == ["QLD"]
    assert "QQQM" not in text


def test_health_check_reports_out_of_band_future_authority_row(temp_db, capsys):
    import health_check as health

    future = (db.kst_today() + timedelta(days=1)).isoformat()
    with temp_db.conn() as con:
        con.execute(
            "INSERT INTO trades(date,ticker,action,quantity,price) "
            "VALUES(?,'QLD','BUY',1.0,100.0)", (future,),
        )
    before = dict(health._counts)
    health.check_db_integrity(temp_db.path)
    output = capsys.readouterr().out
    assert health._counts["FAIL"] > before["FAIL"]
    assert "미래 기준일 행 감지" in output
    assert "trades.date=" + future in output

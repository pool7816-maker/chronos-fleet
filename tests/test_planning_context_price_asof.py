from datetime import date, timedelta

from analyzers.execution_planner import _load_latest_tracked_price_rows


def test_unheld_price_preserves_real_observation_date(temp_db):
    materialized = date.today().isoformat()
    observed = (date.today() - timedelta(days=12)).isoformat()
    with temp_db.conn() as con:
        con.execute(
            "INSERT INTO portfolio_etf(date,ticker,price,price_asof) "
            "VALUES(?,?,?,?)",
            (materialized, "QQQM", 241.5, observed),
        )

    with temp_db.conn() as con:
        rows = _load_latest_tracked_price_rows(con, {"QQQM"})

    assert rows == [("QQQM", 241.5, observed)]


def test_legacy_price_without_observation_date_falls_back_to_row_date(temp_db):
    materialized = date.today().isoformat()
    with temp_db.conn() as con:
        con.execute(
            "INSERT INTO portfolio_etf(date,ticker,price,price_asof) "
            "VALUES(?,?,?,NULL)",
            (materialized, "QQQM", 241.5),
        )

    with temp_db.conn() as con:
        rows = _load_latest_tracked_price_rows(con, {"QQQM"})

    assert rows == [("QQQM", 241.5, materialized)]


def test_tracked_price_loader_ignores_future_materialization_and_observation(temp_db):
    today = date.today().isoformat()
    past = (date.today() - timedelta(days=1)).isoformat()
    future = (date.today() + timedelta(days=1)).isoformat()
    with temp_db.conn() as con:
        con.executemany(
            "INSERT INTO portfolio_etf(date,ticker,price,price_asof) VALUES(?,?,?,?)",
            [
                (past, "QQQM", 200.0, past),
                (today, "QQQM", 999.0, future),
                (future, "CTA", 999.0, future),
            ],
        )

    with temp_db.conn() as con:
        rows = _load_latest_tracked_price_rows(
            con, {"QQQM", "CTA"}, cutoff_date=today)

    assert rows == [("QQQM", 200.0, past)]

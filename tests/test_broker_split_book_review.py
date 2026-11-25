from platform_api_core import readonly_snapshot
from broker_split_book_review import with_split_book_context


PAIR = {"day": "2026-11-05", "ticker": "TEST", "out_quantity": "2", "in_quantity": "8"}


def _read():
    with readonly_snapshot() as scope:
        return with_split_book_context({"split_pairs": [PAIR]}, scope.connection)["split_pairs"][0]["book"]


def test_later_checkpoint_does_not_change_report_day_or_count_as_original_lot(temp_db):
    with temp_db.conn() as con:
        con.executemany("INSERT INTO trades(date,ticker,action,quantity,price,amount_krw) VALUES(?,?,?,?,?,?)", [
            ("2026-11-02", "TEST", "BUY", 1, 100, 125_000),
            ("2026-11-03", "TEST", "BUY", 1, 105, None),
        ])
        con.execute(
            "INSERT INTO position_checkpoint(ticker,as_of_date,quantity,cost_usd) VALUES(?,?,?,?)",
            ("TEST", "2026-11-06", 8, 25.50),
        )
    assert _read() == {"before": "OUT_SIDE", "report_day": "OUT_SIDE", "later_checkpoint": True,
                       "prior_recorded_lots": 2, "prior_lots_with_krw_basis": 1,
                       "prior_checkpoint": False, "same_day_trade_rows": 0}
    assert temp_db.count("trades") == 2


def test_report_day_can_match_receipt_after_same_day_record_but_earlier_checkpoint_is_not_a_lot(temp_db):
    with temp_db.conn() as con:
        con.execute(
            "INSERT INTO position_checkpoint(ticker,as_of_date,quantity,cost_usd) VALUES(?,?,?,?)",
            ("TEST", "2026-11-03", 2, 100),
        )
        con.execute(
            "INSERT INTO trades(date,ticker,action,quantity,price) VALUES(?,?,?,?,?)",
            (PAIR["day"], "TEST", "BUY", 6, 25),
        )
    value = _read()
    assert (value["before"], value["report_day"]) == ("OUT_SIDE", "IN_SIDE")
    assert value["prior_checkpoint"] is True and value["prior_recorded_lots"] == 0
    assert value["same_day_trade_rows"] == 1


def test_ledger_error_withholds_even_a_numerically_matching_position(temp_db):
    with temp_db.conn() as con:
        con.executemany("INSERT INTO trades(date,ticker,action,quantity,price) VALUES(?,?,?,?,?)", [
            ("2026-11-01", "TEST", "SELL", 1, 10),
            ("2026-11-02", "TEST", "BUY", 2, 10),
        ])
    value = _read()
    assert (value["before"], value["report_day"]) == ("UNAVAILABLE", "UNAVAILABLE")
    assert value["prior_recorded_lots"] is None and value["prior_lots_with_krw_basis"] is None

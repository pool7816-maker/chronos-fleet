# ══════════════════════════════════════════════════════════════════════
# tests/test_snapshot_status.py — S1 수집 상태 계약
#
# auto_snapshot 반환 status 가 complete(빈 포트 포함) / partial / failed /
# trade_revision_changed 로 빈 정상과 실패를 명확히 구별. collect_all 은 status≠
# complete 를 critical 실패로 다뤄 exit 1 (소스 배선은 test_collect_pipeline).
# ══════════════════════════════════════════════════════════════════════

from datetime import date, timedelta
import json

from analyzers import portfolio_state as ps
import database as db


def _seed_trade(temp_db, d, ticker, action, qty, price):
    with temp_db.conn() as c:
        c.execute("INSERT INTO trades(date,action,ticker,quantity,price) "
                  "VALUES(?,?,?,?,?)", (d, action, ticker, qty, price))


def test_status_complete_on_fresh(temp_db, monkeypatch):
    monkeypatch.setattr(ps, "get_connection", db.get_connection)
    today = date.today().isoformat()
    _seed_trade(temp_db, today, "QLD", "BUY", 100, 90.0)
    with temp_db.conn() as c:
        c.execute("INSERT INTO portfolio_etf(date,ticker,price,price_asof) "
                  "VALUES(?,?,?,?)", (today, "QLD", 95.0, today))
    res = ps.auto_snapshot_portfolio_state(today, verbose=False)
    assert res["status"] == "complete" and res["saved"] == 1


def test_status_complete_with_existing_adaptive_policy_snapshot(temp_db, monkeypatch):
    """운영 DB에 정책 밴드가 있어도 전역 finite 경계를 가리지 않고 발행한다."""
    monkeypatch.setattr(ps, "get_connection", db.get_connection)
    today = date.today().isoformat()
    _seed_trade(temp_db, today, "QLD", "BUY", 100, 90.0)
    with temp_db.conn() as c:
        c.execute(
            "INSERT INTO portfolio_etf(date,ticker,price,price_asof) VALUES(?,?,?,?)",
            (today, "QLD", 95.0, today),
        )
        c.execute(
            """
            INSERT INTO strategy_policy_snapshot(
                as_of_date, policy_version, live_policy_version, mode,
                migration_phase, market_state, data_quality_level, source_sha256,
                policy_json, readiness_json, created_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                today, "adaptive_growth_v2", "adaptive_growth_v2",
                "adaptive_transition_live", "M1_POLICY_TRANSITION_LIVE",
                "Green", "ok", "TEST",
                json.dumps({"bands": {"QLD": {"target": 0.29}}}),
                "{}", today + "T09:00:00+09:00",
            ),
        )
    res = ps.auto_snapshot_portfolio_state(today, verbose=False)
    assert res["status"] == "complete" and res["saved"] == 1
    with temp_db.conn() as c:
        row = c.execute(
            "SELECT target_weight_pct FROM portfolio_daily_state "
            "WHERE date=? AND ticker='QLD'",
            (today,),
        ).fetchone()
    assert row is not None and row[0] == 29.0


def test_snapshot_target_lookup_ignores_future_policy_row(temp_db, monkeypatch):
    monkeypatch.setattr(ps, "get_connection", db.get_connection)
    today = db.kst_today().isoformat()
    future = (db.kst_today() + timedelta(days=1)).isoformat()
    _seed_trade(temp_db, today, "QLD", "BUY", 1, 90.0)
    with temp_db.conn() as con:
        con.execute(
            "INSERT INTO portfolio_etf(date,ticker,price,price_asof) VALUES(?,?,?,?)",
            (today, "QLD", 95.0, today),
        )
        for as_of, target in ((today, 0.29), (future, 0.99)):
            con.execute(
                """
                INSERT INTO strategy_policy_snapshot(
                    as_of_date, policy_version, live_policy_version, mode,
                    migration_phase, market_state, data_quality_level, source_sha256,
                    policy_json, readiness_json, created_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    as_of, "adaptive_growth_v2", "adaptive_growth_v2",
                    "adaptive_transition_live", "M1_POLICY_TRANSITION_LIVE",
                    "Green", "ok", "TEST",
                    json.dumps({"bands": {"QLD": {"target": target}}}),
                    "{}", today + "T09:00:00+09:00",
                ),
            )

    result = ps.auto_snapshot_portfolio_state(today, verbose=False)
    assert result["status"] == "complete"
    with temp_db.conn() as con:
        target_weight = con.execute(
            "SELECT target_weight_pct FROM portfolio_daily_state "
            "WHERE date=? AND ticker='QLD'", (today,),
        ).fetchone()[0]
    assert target_weight == 29.0


def test_status_complete_on_empty(temp_db, monkeypatch):
    """거래 없음(빈 포트) → 정상 빈 complete(saved=0, status=complete)."""
    monkeypatch.setattr(ps, "get_connection", db.get_connection)
    today = date.today().isoformat()
    res = ps.auto_snapshot_portfolio_state(today, verbose=False)
    assert res["status"] == "complete" and res["saved"] == 0


def test_status_complete_on_cash_only_reports_cash_total(temp_db, monkeypatch):
    monkeypatch.setattr(ps, "get_connection", db.get_connection)
    today = date.today().isoformat()
    _seed_trade(temp_db, today, "CASH", "BUY", 1250.0, 1.0)

    res = ps.auto_snapshot_portfolio_state(today, verbose=False)

    assert res["status"] == "complete"
    assert res["saved"] == 0
    assert res["total_value_usd"] == 1250.0


def test_future_snapshot_target_is_rejected_before_publish(temp_db, monkeypatch):
    monkeypatch.setattr(ps, "get_connection", db.get_connection)
    future = (date.today() + timedelta(days=1)).isoformat()
    result = ps.auto_snapshot_portfolio_state(future, verbose=False)
    assert result["status"] == "failed"
    with temp_db.conn() as con:
        assert con.execute(
            "SELECT COUNT(*) FROM portfolio_snapshot_meta WHERE date=?", (future,)
        ).fetchone()[0] == 0


def test_status_partial_on_stale(temp_db, monkeypatch):
    monkeypatch.setattr(ps, "get_connection", db.get_connection)
    today = date.today().isoformat()
    old = (date.today() - timedelta(days=10)).isoformat()
    _seed_trade(temp_db, old, "QLD", "BUY", 100, 90.0)
    with temp_db.conn() as c:
        c.execute("INSERT INTO portfolio_etf(date,ticker,price,price_asof) "
                  "VALUES(?,?,?,?)", (old, "QLD", 90.0, old))      # stale
    res = ps.auto_snapshot_portfolio_state(today, verbose=False)
    assert res["status"] == "partial" and res["saved"] == 0


def test_status_failed_on_fatal(temp_db, monkeypatch):
    """치명 FIFO 오류(invalid_action) → status failed(발행 보류)."""
    monkeypatch.setattr(ps, "get_connection", db.get_connection)
    today = date.today().isoformat()
    with temp_db.conn() as c:
        c.execute("INSERT INTO trades(date,action,ticker,quantity,price) "
                  "VALUES(?,?,?,?,?)", (today, "DIVIDEND", "QLD", 10, 90.0))
    res = ps.auto_snapshot_portfolio_state(today, verbose=False)
    assert res["status"] == "failed" and res["saved"] == 0


def test_status_revision_changed(temp_db, monkeypatch):
    """계산 중 거래 변경(CAS 거부) → status trade_revision_changed."""
    monkeypatch.setattr(ps, "get_connection", db.get_connection)
    today = date.today().isoformat()
    _seed_trade(temp_db, today, "QLD", "BUY", 100, 90.0)
    with temp_db.conn() as c:
        c.execute("INSERT INTO portfolio_etf(date,ticker,price,price_asof) "
                  "VALUES(?,?,?,?)", (today, "QLD", 95.0, today))

    # publish 직전에 거래 revision 을 바꿔 CAS 거부 유발
    import analyzers.portfolio_state as _ps
    _orig = db.publish_portfolio_snapshot

    def _wrap(*a, **k):
        with temp_db.conn() as c:   # 계산 후 발행 직전 거래 추가 → rev 변경
            c.execute("INSERT INTO trades(date,action,ticker,quantity,price) "
                      "VALUES(?,?,?,?,?)", (today, "BUY", "RSSB", 1, 40.0))
        return _orig(*a, **k)
    monkeypatch.setattr(_ps, "publish_portfolio_snapshot", _wrap, raising=False)
    # portfolio_state imports publish_portfolio_snapshot locally inside fn → patch database
    monkeypatch.setattr(db, "publish_portfolio_snapshot", _wrap)

    res = ps.auto_snapshot_portfolio_state(today, verbose=False)
    assert res["status"] == "trade_revision_changed"


def test_ledger_change_immediately_republishes_holdings_without_double_apply(
    temp_db, monkeypatch
):
    """매도 저장 뒤 전체 원장을 재생해 즉시 발행하며 재호출해도 중복 차감하지 않는다."""
    monkeypatch.setattr(ps, "get_connection", db.get_connection)
    today = date.today().isoformat()
    _seed_trade(temp_db, today, "RSSB", "BUY", 100, 90.0)
    _seed_trade(temp_db, today, "RSSY", "BUY", 50, 25.0)
    with temp_db.conn() as c:
        c.executemany(
            "INSERT INTO portfolio_etf(date,ticker,price,price_asof) VALUES(?,?,?,?)",
            [
                (today, "RSSB", 100.0, today),
                (today, "RSSY", 25.0, today),
            ],
        )
    initial = ps.auto_snapshot_portfolio_state(today, verbose=False)
    assert initial["status"] == "complete"

    with temp_db.conn() as c:
        c.execute(
            "INSERT INTO trades(date,action,ticker,quantity,price) VALUES(?,?,?,?,?)",
            (today, "SELL", "RSSB", 30, 101.0),
        )
        db.mark_portfolio_snapshot_dirty(con=c)
    assert db.load_authoritative_portfolio_snapshot()["dirty"] is True

    first = ps.refresh_portfolio_after_ledger_change(
        today, executed_prices={"RSSB": (101.0, today)}
    )
    assert first["status"] == "complete"
    assert first["network_used"] is False
    authority = db.load_authoritative_portfolio_snapshot()
    rssb = next(row for row in authority["daily_rows"] if row["ticker"] == "RSSB")
    assert rssb["shares"] == 70
    assert rssb["current_price"] == 101.0
    assert authority["dirty"] is False

    second = ps.refresh_portfolio_after_ledger_change(today)
    assert second["status"] == "complete"
    authority_again = db.load_authoritative_portfolio_snapshot()
    rssb_again = next(
        row for row in authority_again["daily_rows"] if row["ticker"] == "RSSB"
    )
    assert rssb_again["shares"] == 70


def test_ledger_change_keeps_dirty_when_new_holding_has_no_price_evidence(
    temp_db, monkeypatch
):
    """새 위성의 체결가도 기존 가격도 없으면 추측하지 않고 다음 수집을 기다린다."""
    monkeypatch.setattr(ps, "get_connection", db.get_connection)
    today = date.today().isoformat()
    _seed_trade(temp_db, today, "QLD", "BUY", 10, 90.0)
    with temp_db.conn() as c:
        c.execute(
            "INSERT INTO portfolio_etf(date,ticker,price,price_asof) VALUES(?,?,?,?)",
            (today, "QLD", 95.0, today),
        )
    assert ps.auto_snapshot_portfolio_state(today, verbose=False)["status"] == "complete"

    with temp_db.conn() as c:
        c.execute(
            "INSERT INTO trades(date,action,ticker,quantity,price) VALUES(?,?,?,?,?)",
            (today, "BUY", "NEWX", 2, 50.0),
        )
        db.mark_portfolio_snapshot_dirty(con=c)

    result = ps.refresh_portfolio_after_ledger_change(today)
    assert result["status"] == "partial"
    assert result["network_used"] is False
    authority = db.load_authoritative_portfolio_snapshot()
    assert authority["dirty"] is True
    assert {row["ticker"] for row in authority["daily_rows"]} == {"QLD"}

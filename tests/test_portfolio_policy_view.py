import pytest

from config import ADAPTIVE_GROWTH_POLICY
from analyzers.policy_adapter import policy_bands
from analyzers.portfolio_policy_view import (
    apply_policy_fields_to_daily_state,
    build_portfolio_policy_evidence,
)


def _snapshot():
    return {
        "as_of_date": "2026-08-28",
        "policy_version": ADAPTIVE_GROWTH_POLICY["policy_version"],
        "market_state": "Green",
        "bands": policy_bands("Green"),
        "portfolio_accounting": {
            "valid": True,
            "total_value_usd": 100_000.0,
            "cash_equiv_value_usd": 10_000.0,
            "weights_pct": {"QLD": 29.0, "QQQM": 6.0, "NVDA": 2.0},
        },
        "structure_readiness": {
            "satellite_weight_pct": 2.0,
            "growth_bucket_weight_pct": 8.0,
            "cash_equiv_weight_pct": 10.0,
        },
    }


def test_policy_evidence_ignores_legacy_daily_targets(monkeypatch):
    import analyzers.cash_accounting as cash_accounting

    monkeypatch.setattr(
        cash_accounting, "overlay_cash_on_policy_snapshot", lambda snapshot: snapshot)
    daily = [
        {
            "ticker": "QLD", "target_weight_pct": 20.0, "drift_pct": 9.0,
            "pnl_pct": 5.0, "pnl_usd": 100.0, "mdd_from_peak": -3.0,
        },
        {
            "ticker": "NVDA", "target_weight_pct": 0.0, "drift_pct": 2.0,
            "pnl_pct": 4.0, "pnl_usd": 50.0, "mdd_from_peak": -2.0,
        },
    ]
    evidence = build_portfolio_policy_evidence(daily, policy_snapshot=_snapshot())
    assert evidence["status"] == "OK"
    holdings = {row["ticker"]: row for row in evidence["holdings"]}
    assert holdings["QLD"]["target_pct"] == pytest.approx(29.0)
    assert holdings["NVDA"]["target_pct"] is None
    assert holdings["NVDA"]["is_satellite"] is True
    qqqm_bucket = next(row for row in evidence["drift_rows"] if row["ticker"] == "QQQM + 위성")
    assert qqqm_bucket["current_pct"] == 8.0
    assert qqqm_bucket["target_pct"] == 11.0


def test_apply_policy_fields_uses_cash_denominator_and_bucket_residual(temp_db):
    with temp_db.conn() as con:
        for ticker in ("QLD", "QQQM", "NVDA"):
            con.execute(
                """
                INSERT INTO portfolio_daily_state
                    (date,ticker,weight_pct,target_weight_pct,drift_pct,current_price)
                VALUES (?,?,?,?,?,?)
                """,
                ("2026-08-28", ticker, 99.0, 20.0, 79.0, 100.0),
            )
    result = apply_policy_fields_to_daily_state(_snapshot())
    assert result == {"updated": 3, "status": "OK", "date": "2026-08-28"}
    with temp_db.conn() as con:
        rows = {
            row[0]: row[1:] for row in con.execute(
                """
                SELECT ticker,weight_pct,target_weight_pct,drift_pct
                FROM portfolio_daily_state WHERE date='2026-08-28'
                """
            ).fetchall()
        }
    assert rows["QLD"] == (29.0, 29.0, 0.0)
    assert rows["QQQM"] == (6.0, 9.0, -3.0)
    assert rows["NVDA"] == (2.0, None, None)

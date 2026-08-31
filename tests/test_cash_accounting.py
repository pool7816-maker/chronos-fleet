import pytest

from analyzers import cash_accounting as cash_accounting_module
from analyzers.cash_accounting import (
    build_live_cash_accounting_view,
    refresh_latest_strategy_cash_policy,
)
from analyzers.policy_adapter import build_shadow_policy_snapshot
from database import (
    get_trade_revision,
    load_latest_strategy_policy_snapshot,
    persist_strategy_shadow,
    publish_portfolio_snapshot,
    save_strategy_cash_reconciliation,
)


def _publish_asset_snapshot():
    daily = [{
        "ticker": "QLD", "shares": 9.0, "current_price": 100.0,
        "market_value_usd": 900.0, "weight_pct": 100.0,
    }]
    holdings = [{"ticker": "QLD", "weight_pct": 100.0}]
    publish_portfolio_snapshot(
        "2026-08-01", daily, holdings,
        source_revision=get_trade_revision(), price_asof="2026-08-01",
    )


def test_live_cash_view_and_policy_refresh_use_broker_authority(temp_db):
    _publish_asset_snapshot()
    initial = build_shadow_policy_snapshot(
        as_of_date="2026-08-01", market_state="Green",
        weights_pct={"QLD": 100.0}, data_quality_level="ok",
        holdings_reconciled=True, cash_reconciled=False,
        settlement_reconciled=False, total_value_usd=900.0,
        market_values_usd={"QLD": 900.0},
    )
    persist_strategy_shadow(initial)
    save_strategy_cash_reconciliation(
        "2026-08-01", cash_usd=100.0, cash_krw=0.0,
        settled_cash_available_usd=80.0)

    view = build_live_cash_accounting_view()
    assert view["status"]["status"] == "EXACT"
    assert view["cash_equiv"]["cash_equiv_value_usd"] == 100.0
    assert view["accounting"]["total_value_usd"] == 1000.0
    assert view["accounting"]["weights_pct"]["QLD"] == pytest.approx(90.0)

    refreshed = refresh_latest_strategy_cash_policy()
    stored = load_latest_strategy_policy_snapshot()
    assert refreshed["updated"] is True
    assert stored["portfolio_accounting"]["cash_equiv_value_usd"] == 100.0
    assert stored["portfolio_accounting"]["settled_cash_available_usd"] == 80.0
    assert stored["structure_readiness"]["checks"]["cash_reconciled"] is True
    assert stored["structure_readiness"]["checks"]["settlement_reconciled"] is True
    assert "cash_reconciled" not in stored["transition_plan"]["missing_inputs"]


def test_policy_refresh_rejects_cross_date_projection_without_overwriting_policy(temp_db):
    _publish_asset_snapshot()
    initial = build_shadow_policy_snapshot(
        as_of_date="2026-07-31", market_state="Green",
        weights_pct={"QLD": 100.0}, data_quality_level="ok",
        holdings_reconciled=True, cash_reconciled=False,
        settlement_reconciled=False, total_value_usd=900.0,
        market_values_usd={"QLD": 900.0},
    )
    persist_strategy_shadow(initial)
    before = load_latest_strategy_policy_snapshot()

    result = refresh_latest_strategy_cash_policy()
    after = load_latest_strategy_policy_snapshot()

    assert result["updated"] is False
    assert result["reason"] == "POLICY_PORTFOLIO_DATE_MISMATCH"
    assert after == before


def test_policy_refresh_cas_rejects_trade_change_between_read_and_write(
    temp_db, monkeypatch,
):
    _publish_asset_snapshot()
    initial = build_shadow_policy_snapshot(
        as_of_date="2026-08-01", market_state="Green",
        weights_pct={"QLD": 100.0}, data_quality_level="ok",
        holdings_reconciled=True, cash_reconciled=False,
        settlement_reconciled=False, total_value_usd=900.0,
        market_values_usd={"QLD": 900.0},
    )
    persist_strategy_shadow(initial)
    before = load_latest_strategy_policy_snapshot()
    original_overlay = cash_accounting_module.overlay_cash_on_policy_snapshot

    def _overlay_then_change_trade(snapshot):
        overlaid = original_overlay(snapshot)
        with temp_db.conn() as con:
            con.execute(
                "INSERT INTO trades(date,ticker,action,quantity,price,leg_type) "
                "VALUES('2026-08-01','CASH','BUY',1.0,1.0,'EXTERNAL_CASH')"
            )
        return overlaid

    monkeypatch.setattr(
        cash_accounting_module,
        "overlay_cash_on_policy_snapshot",
        _overlay_then_change_trade,
    )
    result = cash_accounting_module.refresh_latest_strategy_portfolio_policy()

    assert result["updated"] is False
    assert result["reason"] == "BLOCKED_PORTFOLIO_REVISION"
    assert load_latest_strategy_policy_snapshot() == before

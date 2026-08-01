"""Phase 38 adaptive_growth_v1 M0 정책 계약."""

from datetime import date

import pytest

from analyzers.policy_adapter import (
    adaptive_bubble_cap,
    assess_structure_readiness,
    build_shadow_policy_snapshot,
    cash_equiv_values,
    effective_qld_cap,
    legacy_qld_caps,
    market_state_from_regime,
    policy_bands,
    portfolio_weights_on_total,
    validate_adaptive_policy,
)
from database import (
    load_latest_strategy_cash_reconciliation,
    load_latest_strategy_policy_snapshot,
    load_strategy_migration_state,
    persist_strategy_shadow,
    save_strategy_cash_reconciliation,
)


def test_policy_totals_bands_and_shadow_lock_are_valid():
    assert validate_adaptive_policy() == []
    green = policy_bands("Green")
    assert green["RSSB"]["target"] == 0.15
    assert green["QLD"]["target"] == 0.25
    assert green["QQQM"]["target"] == 0.10
    assert green["CASH_EQUIV"]["target"] == 0.0


def test_cash_equiv_is_one_pool_without_double_targeting():
    out = cash_equiv_values(
        {"QLD": 6000.0, "SGOV": 900.0},
        cash_usd=400.0,
        cash_krw=260_000.0,
        usd_krw=1300.0,
        settled_cash_available_usd=250.0,
    )
    assert out["sgov_value_usd"] == 900.0
    assert out["cash_value_usd"] == 600.0
    assert out["cash_equiv_value_usd"] == 1500.0
    assert out["settled_cash_available_usd"] == 250.0
    assert "purpose" not in " ".join(out)


def test_cash_equiv_keeps_unsettled_as_strategy_value_but_not_execution_cash():
    out = cash_equiv_values(
        {"SGOV": 1000.0}, cash_usd=500.0,
        settled_cash_available_usd=100.0,
    )
    assert out["cash_equiv_value_usd"] == 1500.0
    assert out["settled_cash_available_usd"] == 100.0


def test_unknown_settlement_is_not_guessed_from_ledger_cash():
    out = cash_equiv_values({"SGOV": 1000.0}, cash_usd=500.0)
    assert out["cash_equiv_value_usd"] == 1500.0
    assert out["settled_cash_available_usd"] is None
    assert out["settlement_status"] == "UNVERIFIED"


def test_negative_cash_is_invalid_and_never_clamped_to_zero():
    out = cash_equiv_values({"SGOV": 1000.0}, cash_usd=-50.0)
    assert out["valid"] is False
    assert out["cash_equiv_value_usd"] is None
    assert "NEGATIVE_USD_CASH" in out["issues"]


def test_krw_cash_without_fx_invalidates_accounting():
    out = cash_equiv_values({"SGOV": 1000.0}, cash_krw=100_000.0)
    assert out["valid"] is False
    assert out["krw_conversion_status"] == "BLOCKED_FX"
    assert "MISSING_OR_INVALID_FX" in out["issues"]


def test_settled_cash_cannot_exceed_total_cash_balance():
    out = cash_equiv_values(
        {"SGOV": 1000.0}, cash_usd=100.0,
        settled_cash_available_usd=150.0)
    assert out["valid"] is False
    assert out["settlement_status"] == "INVALID"
    assert "SETTLED_EXCEEDS_CASH" in out["issues"]


def test_portfolio_weights_use_total_denominator_including_cash():
    out = portfolio_weights_on_total(
        {"RSSB": 8.0, "SGOV": 12.0, "QLD": 60.0}, cash_usd=20.0)
    assert out["valid"] is True
    assert out["total_value_usd"] == 100.0
    assert out["weights_pct"]["RSSB"] == 8.0
    assert out["weights_pct"]["QLD"] == 60.0


def test_qld_effective_cap_uses_strictest_active_cap():
    out = effective_qld_cap(
        "Green", bubble_cap=0.30, cutloss_cap=0.20,
        hourglass_cap=0.15, vix_move_cap=0.18,
    )
    assert out["cap"] == 0.15
    assert out["controlling_rule"] == "hourglass"
    assert out["candidates"]["state"] == 0.35


def test_legacy_bubble_tier_is_remapped_to_adaptive_cap():
    assert adaptive_bubble_cap({"tier": "주의", "qld_max": 0.38}) == 0.325
    assert adaptive_bubble_cap({"tier": "데이터 부족", "qld_max": 0.40}) is None


def test_legacy_qld_caps_carries_every_active_declared_cap():
    caps = legacy_qld_caps({
        "bubble_layer1": {"tier": "주의"},
        "cutloss": {"status": "cutloss_2", "tier2_target": 15.0},
        "hourglass": {"active": True, "target_qld_pct": 12.0},
        "vix_move_joint": {"active": True, "qld_reduce": 0.5},
        "priority": 1,
        "action_items": [
            {"action": "SELL", "ticker": "QLD", "target_pct": 10.0},
        ],
    }, {"QLD": 24.0})
    assert caps == {
        "bubble": 0.325,
        "cutloss": 0.15,
        "hourglass": 0.12,
        "vix_move": 0.12,
        "wartime": 0.10,
    }


def test_structure_ready_is_diagnostic_and_never_auto_promotes():
    weights = {
        "RSSB": 15, "EDV": 7.5, "KMLM": 7.5, "RSSY": 10,
        "GDE": 10, "AVUV": 10, "QLD": 20, "QQQM": 10,
        "CTA": 0, "QUAL": 0,
    }
    out = assess_structure_readiness(
        weights, "Amber", cash_equiv_weight_pct=5,
        holdings_reconciled=True, cash_reconciled=True,
        settlement_reconciled=True,
    )
    assert out["ready_now"] is True
    assert out["automatic_phase_advance"] is False


def test_invalid_accounting_denominator_blocks_structure_ready():
    out = assess_structure_readiness(
        {}, "Green", accounting_valid=False,
        holdings_reconciled=True, cash_reconciled=True,
        settlement_reconciled=True,
    )
    assert out["ready_now"] is False
    assert "accounting_denominator_valid" in out["failed_checks"]


def test_red_cash_target_is_preposition_not_order_or_hard_floor():
    snap = build_shadow_policy_snapshot(
        as_of_date="2026-08-01", market_state="Red",
        cash_equiv_weight_pct=3.0, data_quality_level="blocked",
    )
    assert snap["bands"]["CASH_EQUIV"]["preposition_only"] is True
    assert snap["orders_enabled"] is False
    assert snap["orders"] == []
    assert snap["mode"] == "adaptive_shadow"
    assert snap["live_policy_version"] == "legacy_v5"
    assert "cash_equiv_target_met" in snap["structure_readiness"]["failed_checks"]


def test_data_block_does_not_relabel_market_state():
    snap = build_shadow_policy_snapshot(
        as_of_date="2026-08-01", market_state="Green",
        data_quality_level="blocked",
    )
    assert snap["market_state"] == "Green"
    assert snap["data_quality_level"] == "blocked"
    assert snap["orders_enabled"] is False


def test_missing_market_state_fails_instead_of_guessing_green():
    with pytest.raises(ValueError, match="unknown adaptive market state"):
        build_shadow_policy_snapshot(market_state=None)


def test_market_state_uses_run_regime_annex_contract():
    assert market_state_from_regime({
        "annex_d_4tier": {"tier": "Orange"},
        "light_4tier": "Green",
    }) == "Orange"


def test_shadow_snapshot_and_m0_state_persist_atomically(temp_db):
    snap = build_shadow_policy_snapshot(
        as_of_date="2026-08-01", market_state="Amber",
        cash_equiv_weight_pct=5.0,
    )
    assert persist_strategy_shadow(snap) is True

    loaded = load_latest_strategy_policy_snapshot()
    state = load_strategy_migration_state()
    assert loaded["policy_version"] == "adaptive_growth_v1"
    assert loaded["orders_enabled"] is False
    assert state["phase"] == "M0_DESIGN_SHADOW"
    assert state["momentum_ready"] == 0
    assert state["execution_ready"] == 0
    assert state["fully_live"] == 0


def test_daily_shadow_write_preserves_separately_approved_migration_state(temp_db):
    snap = build_shadow_policy_snapshot(
        as_of_date="2026-08-01", market_state="Amber")
    persist_strategy_shadow(snap)
    with temp_db.conn() as con:
        con.execute("""
            UPDATE strategy_migration_state
            SET phase='M3_MOMENTUM_SHADOW', structure_ready_streak=2,
                structure_ready=1, momentum_ready=1, execution_ready=1,
                fully_live=1
            WHERE policy_version='adaptive_growth_v1'
        """)
    persist_strategy_shadow(snap)

    state = load_strategy_migration_state()
    loaded = load_latest_strategy_policy_snapshot()
    assert state["phase"] == "M3_MOMENTUM_SHADOW"
    assert loaded["migration_phase"] == "M3_MOMENTUM_SHADOW"
    assert state["structure_ready_streak"] == 2
    assert state["momentum_ready"] == 1
    assert state["execution_ready"] == 1
    assert state["fully_live"] == 1
    assert state["structure_ready"] == 1


def test_broker_cash_reconciliation_is_atomic_and_complete(temp_db):
    assert save_strategy_cash_reconciliation(
        "2026-08-01", cash_usd=100.0, cash_krw=260_000.0,
        settled_cash_available_usd=75.0, memo="broker check")
    out = load_latest_strategy_cash_reconciliation()
    assert out == {
        "found": True,
        "date": "2026-08-01",
        "cash_usd": 100.0,
        "cash_krw": 260_000.0,
        "settled_cash_available_usd": 75.0,
        "valid": True,
    }
    assert temp_db.count("manual_indicators") == 3


@pytest.mark.parametrize("bad", [-1.0, float("nan"), float("inf")])
def test_broker_cash_reconciliation_rejects_invalid_bundle(temp_db, bad):
    with pytest.raises(ValueError, match="finite and non-negative"):
        save_strategy_cash_reconciliation(
            "2026-08-01", cash_usd=bad, cash_krw=0.0,
            settled_cash_available_usd=0.0)
    assert temp_db.count("manual_indicators") == 0


def test_health_reports_shadow_lock_and_readiness_without_crashing(temp_db, capsys):
    import health_check as hc

    snap = build_shadow_policy_snapshot(
        as_of_date=date.today().isoformat(), market_state="Green")
    persist_strategy_shadow(snap)
    before = dict(hc._counts)
    hc.check_strategy_policy_health(temp_db.path)
    delta = {key: hc._counts[key] - before[key] for key in before}
    output = capsys.readouterr().out

    assert delta["FAIL"] == 0
    assert delta["OK"] >= 3
    assert delta["WARN"] == 1
    assert "adaptive_growth_v1 그림자 주문 OFF" in output
    assert "STRUCTURE_READY 미충족" in output

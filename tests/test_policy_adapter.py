"""adaptive_growth_v2 생산 판단·승인형 실행 계약."""

from datetime import date, timedelta
import json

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
from analyzers.strategy_transition import (
    assess_m0_evidence_readiness,
    build_structure_transition_plan,
    resolve_strategy_authority,
    strategy_authority_context,
)
from database import (
    activate_adaptive_production_transition,
    get_trade_revision,
    load_authoritative_portfolio_snapshot,
    load_cash_ledger_evidence,
    load_latest_strategy_cash_reconciliation,
    load_latest_strategy_policy_snapshot,
    load_strategy_migration_state,
    persist_strategy_shadow,
    publish_portfolio_snapshot,
    save_available_cash_balance,
    save_strategy_cash_reconciliation,
)


def test_policy_totals_bands_and_shadow_lock_are_valid():
    assert validate_adaptive_policy() == []
    green = policy_bands("Green")
    assert green["RSSB"]["target"] == 0.10
    assert green["QLD"]["target"] == 0.29
    assert green["QQQM"]["target"] == 0.11
    assert green["QQQM"]["includes_satellites"] is True
    assert green["CASH_EQUIV"]["target"] == 0.10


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
    assert out["candidates"]["state"] == 0.33


def test_legacy_bubble_tier_is_remapped_to_adaptive_cap():
    assert adaptive_bubble_cap({"tier": "주의", "qld_max": 0.38}) == 0.30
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
        "bubble": 0.30,
        "cutloss": 0.15,
        "hourglass": 0.10,
        "vix_move": 0.12,
        "wartime": 0.10,
    }


def test_structure_ready_is_diagnostic_and_never_auto_promotes():
    weights = {
        "RSSB": 10, "EDV": 7, "GDE": 8, "AVUV": 8,
        "KMLM": 6, "CTA": 5, "RSSY": 6,
        "QLD": 23, "QQQM": 11, "QUAL": 0,
    }
    out = assess_structure_readiness(
        weights, "Amber", cash_equiv_weight_pct=16,
        holdings_reconciled=True, cash_reconciled=True,
        settlement_reconciled=True,
    )
    assert out["ready_now"] is True
    assert out["automatic_phase_advance"] is False


@pytest.mark.parametrize(("market_state", "qqqm_pct", "floor_pct"), [
    ("Green", 8.0, 8.0),
    ("Amber", 8.0, 8.0),
    ("Orange", 7.0, 7.0),
    ("Red", 5.0, 5.0),
])
def test_structure_qqqm_floor_never_conflicts_with_state_target(
        market_state, qqqm_pct, floor_pct):
    weights = {
        "RSSB": 10, "EDV": 7, "GDE": 8, "AVUV": 8,
        "KMLM": 6, "CTA": 5, "RSSY": 6, "QLD": 10, "QQQM": qqqm_pct,
    }
    out = assess_structure_readiness(
        weights, market_state,
        cash_equiv_weight_pct={"Green": 10, "Amber": 16, "Orange": 28, "Red": 35}[market_state],
        holdings_reconciled=True, cash_reconciled=True,
        settlement_reconciled=True,
    )
    assert out["qqqm_transition_floor_pct"] == floor_pct
    assert out["checks"]["growth_bucket_at_or_above_state_transition_floor"] is True


def test_invalid_accounting_denominator_blocks_structure_ready():
    out = assess_structure_readiness(
        {}, "Green", accounting_valid=False,
        holdings_reconciled=True, cash_reconciled=True,
        settlement_reconciled=True,
    )
    assert out["ready_now"] is False
    assert "accounting_denominator_valid" in out["failed_checks"]


def test_structure_readiness_checks_every_permanent_core_hard_cap():
    weights = {
        "RSSB": 10, "EDV": 7, "GDE": 8, "AVUV": 8,
        "KMLM": 6, "CTA": 5, "RSSY": 10, "QLD": 29, "QQQM": 8,
    }
    out = assess_structure_readiness(
        weights, "Green", cash_equiv_weight_pct=10,
        holdings_reconciled=True, cash_reconciled=True,
        settlement_reconciled=True,
    )
    assert out["checks"]["rssy_within_hard_cap"] is False
    assert "rssy_within_hard_cap" in out["failed_checks"]
    assert out["ready_now"] is False


def test_red_cash_target_is_preposition_not_order_or_hard_floor():
    snap = build_shadow_policy_snapshot(
        as_of_date="2026-08-01", market_state="Red",
        cash_equiv_weight_pct=3.0, data_quality_level="blocked",
    )
    assert snap["bands"]["CASH_EQUIV"]["preposition_only"] is True
    assert snap["orders_enabled"] is False
    assert snap["orders"] == []
    assert snap["mode"] == "adaptive_transition_live"
    assert snap["live_policy_version"] == "adaptive_growth_v2"
    assert "cash_equiv_target_met" in snap["structure_readiness"]["failed_checks"]


def test_data_block_does_not_relabel_market_state():
    snap = build_shadow_policy_snapshot(
        as_of_date="2026-08-01", market_state="Green",
        data_quality_level="blocked",
    )
    assert snap["market_state"] == "Green"
    assert snap["data_quality_level"] == "blocked"
    assert snap["orders_enabled"] is False


def test_m0_evidence_is_separate_from_post_trade_structure_targets():
    snap = build_shadow_policy_snapshot(
        as_of_date="2026-08-01", market_state="Green",
        weights_pct={"CTA": 30, "QQQM": 0},
        data_quality_level="ok", holdings_reconciled=True,
        cash_reconciled=True, settlement_reconciled=True,
        accounting_valid=True, total_value_usd=100_000,
    )
    evidence = assess_m0_evidence_readiness(snap)
    assert evidence["ready_for_transition_plan"] is True
    assert "cta_within_destination_hard_cap" in evidence["structure_target_checks_deferred"]
    assert snap["structure_readiness"]["ready_now"] is False


def test_transition_plan_is_review_only_and_never_emits_orders():
    snap = build_shadow_policy_snapshot(
        as_of_date="2026-08-01", market_state="Green",
        weights_pct={
            "CTA": 20, "QUAL": 2, "QQQM": 0, "QLD": 40,
            "RSSB": 5, "EDV": 3, "KMLM": 3, "RSSY": 3,
            "GDE": 3, "AVUV": 3,
        },
        data_quality_level="ok", holdings_reconciled=True,
        cash_reconciled=True, settlement_reconciled=True,
        accounting_valid=True, total_value_usd=100_000,
    )
    plan = build_structure_transition_plan(snap)
    assert plan["state"] == "REVIEW_ONLY"
    assert plan["orders_enabled"] is False
    assert plan["orders"] == []
    assert {item["ticker"] for item in plan["actions"]} >= {
        "CTA", "QUAL", "QQQM", "QLD", "RSSB",
    }
    assert all(item["indicative_value_usd"] is not None for item in plan["actions"])
    assert plan["funding"]["state"] == "NEEDS_FUNDING_SOURCE"
    assert plan["funding"]["gross_buy_required_usd"] > 0
    assert plan["funding"]["review_sell_proceeds_usd"] > 0
    assert plan["funding"]["cash_shortfall_pre_cost_usd"] > 0
    assert plan["funding"]["costs_included"] is False


def test_transition_plan_reviews_every_permanent_core_hard_cap():
    snap = build_shadow_policy_snapshot(
        as_of_date="2026-08-01", market_state="Green",
        weights_pct={
            "RSSB": 15, "EDV": 7, "GDE": 8, "AVUV": 8,
            "KMLM": 6, "CTA": 8.5, "RSSY": 12,
            "QLD": 29, "QQQM": 8,
        },
        cash_equiv_weight_pct=10,
        data_quality_level="ok", holdings_reconciled=True,
        cash_reconciled=True, settlement_reconciled=True,
        accounting_valid=True, total_value_usd=100_000,
    )
    plan = build_structure_transition_plan(snap)
    trims = {
        item["ticker"]: item
        for item in plan["actions"]
        if item["action"] == "REVIEW_TRIM_CAP"
    }
    assert set(trims) == {"RSSB", "CTA", "RSSY"}
    assert trims["RSSB"]["review_target_weight_pct"] == 12
    assert trims["CTA"]["review_target_weight_pct"] == 7
    assert trims["RSSY"]["review_target_weight_pct"] == 7.5


def test_transition_plan_uses_confirmed_costs_but_never_enables_orders():
    snap = build_shadow_policy_snapshot(
        as_of_date="2026-08-01", market_state="Green",
        weights_pct={
            "CTA": 20, "QUAL": 2, "QQQM": 0, "QLD": 40,
            "RSSB": 5, "EDV": 3, "KMLM": 3, "RSSY": 3,
            "GDE": 3, "AVUV": 3,
        },
        data_quality_level="ok", holdings_reconciled=True,
        cash_reconciled=True, settlement_reconciled=True,
        accounting_valid=True, total_value_usd=100_000,
    )
    constraints = {
        "found": True,
        "as_of_date": "2026-08-01",
        "execution_costs": {
            "costs_configured": True, "commission_bps": 10,
            "minimum_commission_usd": 0.1, "fx_spread_bps": 20,
        },
        "risk_policy": {
            "max_equity_beta": 1.3, "max_gross_exposure": 2,
            "max_portfolio_mdd_pct": -30,
            "max_nasdaq_equivalent_pct": 70,
            "min_krw_emergency_months": 12,
            "annual_net_contribution_krw": 12_000_000,
            "annual_withdrawal_krw": 0,
        },
    }
    plan = build_structure_transition_plan(snap, user_constraints=constraints)
    assert plan["user_inputs"]["review_state"] == "READY_FOR_COMMANDER_REVIEW"
    assert plan["funding"]["costs_included"] is True
    assert plan["funding"]["estimated_total_commission_usd"] > 0
    assert plan["funding"]["cash_shortfall_after_cost_usd"] >= plan["funding"]["cash_shortfall_pre_cost_usd"]
    assert plan["orders_enabled"] is False
    assert plan["orders"] == []


def test_missing_cash_reconciliation_does_not_block_structure_draft():
    snap = build_shadow_policy_snapshot(
        as_of_date="2026-08-01", market_state="Amber",
        weights_pct={"RSSB": 15, "QLD": 20, "QQQM": 10},
        data_quality_level="ok", holdings_reconciled=True,
        cash_reconciled=False, settlement_reconciled=False,
        accounting_valid=True, total_value_usd=100_000,
    )
    plan = snap["transition_plan"]
    assert plan["state"] in {"REVIEW_ONLY", "REVIEW_NO_STRUCTURAL_ACTION"}
    assert plan["orders"] == []
    assert plan["missing_inputs"] == []
    assert plan["evidence_readiness"]["execution_deferred_checks"] == [
        "cash_reconciled", "settlement_reconciled"]
    assert plan["plan_kind"] == "STRUCTURE_GAP_DRAFT"


def test_structure_draft_does_not_spend_settled_cash_without_user_choice():
    snap = build_shadow_policy_snapshot(
        as_of_date="2026-08-01", market_state="Green",
        weights_pct={"CTA": 20, "QQQM": 0, "QLD": 29},
        data_quality_level="ok", holdings_reconciled=True,
        cash_reconciled=True, settlement_reconciled=True,
        accounting_valid=True, total_value_usd=100_000,
        settled_cash_available_usd=500.0,
    )
    funding = snap["transition_plan"]["funding"]
    assert funding["settled_cash_reference_usd"] == 500.0
    assert funding["settled_cash_selected_usd"] == 0.0
    assert "USE_SETTLED_CASH" in funding["options"]
    assert funding["available_pre_cost_usd"] == funding["review_sell_proceeds_usd"]


def test_strategy_authority_separates_production_transition_from_automatic_orders():
    snap = build_shadow_policy_snapshot(
        as_of_date="2026-08-01", market_state="Green")
    blocked = resolve_strategy_authority(
        snap, {"phase": "M0_DESIGN_SHADOW"})
    assert blocked["production_policy_version"] == "adaptive_growth_v2"
    assert blocked["adaptive_production"] is False
    assert blocked["policy_authority"] == "BLOCKED_POLICY_AUTHORITY"
    assert "phase_transition_activated" in blocked["failed_activation_checks"]

    authority = resolve_strategy_authority(
        snap, {"phase": "M1_POLICY_TRANSITION_LIVE"})
    assert authority["production_policy_version"] == "adaptive_growth_v2"
    assert authority["archived_policy_version"] == "legacy_v5"
    assert authority["adaptive_production"] is True
    assert authority["policy_authority"] == "PRODUCTION_TRANSITION"
    assert authority["adaptive_live"] is False
    assert authority["orders_enabled"] is False
    assert authority["manual_gated_execution_enabled"] is True
    assert authority["strategy_acceptance"]["m1_transition_blocked"] is False
    assert authority["strategy_acceptance"]["fully_live_blocked"] is True

    live_snap = dict(snap, mode="adaptive_live", orders_enabled=True)
    live = resolve_strategy_authority(live_snap, {
        "phase": "FULLY_LIVE", "structure_ready": 1, "momentum_ready": 1,
        "execution_ready": 1, "fully_live": 1,
    })
    assert live["production_policy_version"] == "adaptive_growth_v2"
    # 코드의 자동 주문 실행 잠금은 별도 증거 작업 전까지 닫혀 있다.
    assert live["adaptive_live"] is False
    assert "runtime_live_execution_enabled" in live["failed_fully_live_checks"]
    assert "acceptance_criteria_defined" in live["failed_fully_live_checks"]
    assert "생산=adaptive_growth_v2" in strategy_authority_context(
        snap, {"phase": "M1_POLICY_TRANSITION_LIVE"})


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
    assert loaded["policy_version"] == "adaptive_growth_v2"
    assert loaded["orders_enabled"] is False
    assert state["phase"] == "M1_POLICY_TRANSITION_LIVE"
    assert state["momentum_ready"] == 0
    assert state["execution_ready"] == 0
    assert state["fully_live"] == 0


def test_strategy_policy_writer_rejects_future_snapshot_atomically(temp_db):
    future = (date.today() + timedelta(days=1)).isoformat()
    snap = build_shadow_policy_snapshot(
        as_of_date=future, market_state="Green")

    with pytest.raises(ValueError, match="future"):
        persist_strategy_shadow(snap)

    with temp_db.conn() as con:
        assert con.execute(
            "SELECT COUNT(*) FROM strategy_policy_snapshot"
        ).fetchone()[0] == 0
        assert con.execute(
            "SELECT COUNT(*) FROM strategy_migration_state"
        ).fetchone()[0] == 0


def test_strategy_policy_loader_ignores_out_of_band_future_row(temp_db):
    today = date.today().isoformat()
    future = (date.today() + timedelta(days=1)).isoformat()
    current = build_shadow_policy_snapshot(
        as_of_date=today, market_state="Green")
    persist_strategy_shadow(current)
    poisoned = dict(current, as_of_date=future, market_state="Red")
    with temp_db.conn() as con:
        con.execute(
            """
            INSERT INTO strategy_policy_snapshot(
                as_of_date, policy_version, live_policy_version, mode,
                migration_phase, market_state, data_quality_level, source_sha256,
                policy_json, readiness_json, created_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                future, poisoned["policy_version"], poisoned["live_policy_version"],
                poisoned["mode"], poisoned["migration_phase"], "Red", "ok",
                poisoned["source_sha256"],
                json.dumps(poisoned, ensure_ascii=False, sort_keys=True),
                "{}", future + "T09:00:00+09:00",
            ),
        )

    loaded = load_latest_strategy_policy_snapshot()
    assert loaded is not None
    assert loaded["as_of_date"] == today
    assert loaded["market_state"] == "Green"


def test_strategy_policy_loader_rejects_payload_date_or_version_mismatch(temp_db):
    today = date.today().isoformat()
    snap = build_shadow_policy_snapshot(
        as_of_date=today, market_state="Green")
    persist_strategy_shadow(snap)
    with temp_db.conn() as con:
        poisoned = dict(snap, as_of_date="2026-08-01")
        con.execute(
            "UPDATE strategy_policy_snapshot SET policy_json=? "
            "WHERE as_of_date=? AND policy_version=?",
            (json.dumps(poisoned), today, snap["policy_version"]),
        )
    assert load_latest_strategy_policy_snapshot() is None


def test_future_snapshot_cannot_gain_injected_production_authority():
    future = (date.today() + timedelta(days=1)).isoformat()
    snap = build_shadow_policy_snapshot(
        as_of_date=future, market_state="Green")
    authority = resolve_strategy_authority(
        snap, {"phase": "M1_POLICY_TRANSITION_LIVE"})
    assert authority["adaptive_production"] is False
    assert authority["policy_authority"] == "BLOCKED_POLICY_AUTHORITY"
    assert "snapshot_date_valid_and_not_future" in authority[
        "failed_activation_checks"]


def test_activation_does_not_select_out_of_band_future_policy(temp_db):
    future = (date.today() + timedelta(days=1)).isoformat()
    snap = build_shadow_policy_snapshot(
        as_of_date=future, market_state="Green")
    with temp_db.conn() as con:
        con.execute(
            """
            INSERT INTO strategy_policy_snapshot(
                as_of_date, policy_version, live_policy_version, mode,
                migration_phase, market_state, data_quality_level, source_sha256,
                policy_json, readiness_json, created_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                future, snap["policy_version"], snap["live_policy_version"],
                snap["mode"], snap["migration_phase"], snap["market_state"],
                "ok", snap["source_sha256"], json.dumps(snap), "{}",
                future + "T09:00:00+09:00",
            ),
        )
    with pytest.raises(RuntimeError, match="스냅샷이 없어"):
        activate_adaptive_production_transition(approved_by="TEST")
    with temp_db.conn() as con:
        row = con.execute(
            "SELECT mode,migration_phase FROM strategy_policy_snapshot "
            "WHERE as_of_date=?", (future,),
        ).fetchone()
        assert row == (snap["mode"], snap["migration_phase"])
        assert con.execute(
            "SELECT COUNT(*) FROM strategy_migration_state"
        ).fetchone()[0] == 0


def test_activation_promotes_direction_without_faking_readiness_or_orders(temp_db):
    snap = build_shadow_policy_snapshot(
        as_of_date="2026-08-01", market_state="Green")
    persist_strategy_shadow(snap)
    with temp_db.conn() as con:
        stored = dict(snap)
        stored.update({
            "live_policy_version": "legacy_v5",
            "mode": "adaptive_shadow",
            "migration_phase": "M0_DESIGN_SHADOW",
            "orders_enabled": False,
        })
        con.execute(
            """
            UPDATE strategy_policy_snapshot
            SET live_policy_version='legacy_v5', mode='adaptive_shadow',
                migration_phase='M0_DESIGN_SHADOW', policy_json=?
            WHERE policy_version='adaptive_growth_v2'
            """,
            (json.dumps(stored, ensure_ascii=False, sort_keys=True),),
        )
        con.execute(
            """
            UPDATE strategy_migration_state
            SET phase='M0_DESIGN_SHADOW', structure_ready=0,
                momentum_ready=0, execution_ready=0, fully_live=0
            WHERE policy_version='adaptive_growth_v2'
            """
        )

    result = activate_adaptive_production_transition(approved_by="TEST_COMMANDER")
    assert result["activated"] is True
    assert result["phase"] == "M1_POLICY_TRANSITION_LIVE"
    assert result["orders_enabled"] is False

    loaded = load_latest_strategy_policy_snapshot()
    state = load_strategy_migration_state()
    assert loaded["live_policy_version"] == "adaptive_growth_v2"
    assert loaded["mode"] == "adaptive_transition_live"
    assert loaded["orders_enabled"] is False
    assert state["phase"] == "M1_POLICY_TRANSITION_LIVE"
    assert state["structure_ready"] == 0
    assert state["momentum_ready"] == 0
    assert state["execution_ready"] == 0
    assert state["fully_live"] == 0
    activation = state["evidence"]["promotion_evidence"][
        "production_transition_activation"]
    assert activation["approved_by"] == "TEST_COMMANDER"
    assert activation["readiness_flags_modified"] is False
    assert activation["last_verified_at"]
    assert state["evidence"]["transition_plan"] == loaded["transition_plan"]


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
            WHERE policy_version='adaptive_growth_v2'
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


def test_shadow_write_normalizes_legacy_evidence_without_losing_promotion(temp_db):
    snap = build_shadow_policy_snapshot(
        as_of_date="2026-08-01", market_state="Green",
        weights_pct={"RSSB": 15}, total_value_usd=100_000,
        data_quality_level="ok", holdings_reconciled=True,
        cash_reconciled=True, settlement_reconciled=True,
    )
    persist_strategy_shadow(snap)
    with temp_db.conn() as con:
        con.execute(
            "UPDATE strategy_migration_state SET evidence_json=? "
            "WHERE policy_version='adaptive_growth_v2'",
            ('{"ready_now": false, "failed_checks": ["stale"], '
             '"promotion_evidence": {"target_band_replay": true}}',),
        )

    persist_strategy_shadow(snap)
    evidence = load_strategy_migration_state()["evidence"]
    assert set(evidence) == {
        "promotion_evidence", "operational_readiness", "transition_plan"}
    assert evidence["promotion_evidence"] == {"target_band_replay": True}
    assert "failed_checks" not in evidence


def test_broker_cash_reconciliation_is_atomic_and_complete(temp_db):
    result = save_strategy_cash_reconciliation(
        "2026-08-01", cash_usd=100.0, cash_krw=260_000.0,
        settled_cash_available_usd=75.0, memo="broker check")
    assert result["saved"] is True
    assert result["ledger_adjustment_usd"] == 100.0
    out = load_latest_strategy_cash_reconciliation()
    assert out["found"] is True
    assert out["date"] == "2026-08-01"
    assert out["cash_usd"] == 100.0
    assert out["cash_krw"] == 260_000.0
    assert out["settled_cash_available_usd"] == 75.0
    assert out["memo"] == "broker check"
    assert out["confirmation_source"] == "USER_CONFIRMED"
    assert out["human_confirmed"] is True
    assert out["observed_at"]
    assert out["valid"] is True
    assert temp_db.count("manual_indicators") == 4
    with temp_db.conn() as con:
        adjustment = con.execute(
            "SELECT action,quantity,leg_type,amount_krw FROM trades").fetchone()
    assert adjustment == ("BUY", 100.0, "RECONCILIATION", None)
    evidence = load_cash_ledger_evidence()
    assert evidence["ledger_cash_usd"] == 100.0
    assert evidence["latest_cash_event"] is None
    assert evidence["latest_reconciliation_adjustment"]["quantity"] == 100.0


def test_available_cash_single_input_writes_same_portfolio_and_usable_usd(temp_db):
    save_strategy_cash_reconciliation(
        "2026-08-01", cash_usd=75.0, cash_krw=0.0,
        settled_cash_available_usd=50.0,
    )

    result = save_available_cash_balance(
        available_cash_usd=125.25,
        adjustment_type="RECONCILIATION_EXTERNAL",
    )

    assert result["saved"] is True
    assert result["as_of_date"] == load_latest_strategy_cash_reconciliation()["date"]
    assert result["ledger_after_usd"] == 125.25
    stored = load_latest_strategy_cash_reconciliation()
    assert stored["cash_usd"] == 125.25
    assert stored["settled_cash_available_usd"] == 125.25
    assert stored["cash_krw"] == 0.0
    assert stored["human_confirmed"] is True
    assert load_cash_ledger_evidence()["ledger_cash_usd"] == pytest.approx(125.25)
    with temp_db.conn() as con:
        latest_cash_date = con.execute(
            "SELECT date FROM trades WHERE ticker='CASH' ORDER BY rowid DESC LIMIT 1"
        ).fetchone()[0]
    assert latest_cash_date == result["as_of_date"]


def test_migration_memo_without_explicit_source_is_not_human_confirmation(temp_db):
    save_strategy_cash_reconciliation(
        "2026-08-01", cash_usd=100.0, cash_krw=0.0,
        settled_cash_available_usd=100.0,
        memo="Phase 46 stored broker balance migration",
    )
    out = load_latest_strategy_cash_reconciliation()
    assert out["confirmation_source"] == "MIGRATED_REFERENCE"
    assert out["human_confirmed"] is False


def test_repeated_broker_reconciliation_is_idempotent_and_correction_is_delta(temp_db):
    first = save_strategy_cash_reconciliation(
        "2026-08-01", cash_usd=100.0, cash_krw=0.0,
        settled_cash_available_usd=100.0)
    second = save_strategy_cash_reconciliation(
        "2026-08-01", cash_usd=100.0, cash_krw=0.0,
        settled_cash_available_usd=100.0)
    third = save_strategy_cash_reconciliation(
        "2026-08-01", cash_usd=99.7, cash_krw=0.0,
        settled_cash_available_usd=99.7)
    assert first["ledger_adjustment_usd"] == 100.0
    assert second["ledger_adjustment_usd"] == 0.0
    assert third["ledger_adjustment_usd"] == -0.3
    with temp_db.conn() as con:
        rows = con.execute(
            "SELECT action,quantity FROM trades ORDER BY rowid").fetchall()
    assert rows == [("BUY", 100.0), ("SELL", 0.3)]
    assert load_cash_ledger_evidence()["ledger_cash_usd"] == pytest.approx(99.7)


def test_cash_reconciliation_uses_its_as_of_date_not_later_cash_events(temp_db):
    with temp_db.conn() as con:
        con.executemany(
            "INSERT INTO trades(date,ticker,action,quantity,price,leg_type) "
            "VALUES(?,'CASH','BUY',?,1.0,'EXTERNAL_CASH')",
            [("2026-08-01", 100.0), ("2026-08-02", 50.0)],
        )

    result = save_strategy_cash_reconciliation(
        "2026-08-01", cash_usd=100.0, cash_krw=0.0,
        settled_cash_available_usd=100.0,
    )

    assert result["ledger_before_usd"] == 100.0
    assert result["ledger_adjustment_usd"] == 0.0
    with temp_db.conn() as con:
        assert con.execute(
            "SELECT COUNT(*) FROM trades "
            "WHERE leg_type IN ('RECONCILIATION','RECONCILIATION_EXTERNAL')"
        ).fetchone()[0] == 0
    assert load_cash_ledger_evidence()["ledger_cash_usd"] == 150.0


def test_cash_reconciliation_reweights_clean_snapshot_without_collection(temp_db):
    daily = [{
        "ticker": "QLD", "shares": 9.0, "current_price": 100.0,
        "market_value_usd": 900.0, "weight_pct": 100.0,
    }]
    holdings = [{"ticker": "QLD", "weight_pct": 100.0}]
    assert publish_portfolio_snapshot(
        "2026-08-01", daily, holdings,
        source_revision=get_trade_revision(), price_asof="2026-08-01",
    )["status"] == "complete"

    result = save_strategy_cash_reconciliation(
        "2026-08-01", cash_usd=100.0, cash_krw=0.0,
        settled_cash_available_usd=100.0)
    auth = load_authoritative_portfolio_snapshot()
    assert result["portfolio_reweighted"] is True
    assert result["portfolio_refresh_reason"] == "CASH_DENOMINATOR_REWEIGHTED"
    assert auth["dirty"] is False
    assert auth["source_revision"] == get_trade_revision()
    assert auth["holdings"]["QLD"] == pytest.approx(90.0)
    assert auth["daily_rows"][0]["weight_pct"] == pytest.approx(90.0)


def test_cash_reconciliation_does_not_reweight_prior_day_snapshot(temp_db):
    daily = [{
        "ticker": "QLD", "shares": 9.0, "current_price": 100.0,
        "market_value_usd": 900.0, "weight_pct": 100.0,
    }]
    holdings = [{"ticker": "QLD", "weight_pct": 100.0}]
    assert publish_portfolio_snapshot(
        "2026-08-01", daily, holdings,
        source_revision=get_trade_revision(), price_asof="2026-08-01",
    )["status"] == "complete"

    result = save_strategy_cash_reconciliation(
        "2026-08-02", cash_usd=100.0, cash_krw=0.0,
        settled_cash_available_usd=100.0,
    )

    assert result["saved"] is True
    assert result["portfolio_reweighted"] is False
    assert result["portfolio_refresh_reason"] == "NO_SAME_DAY_PUBLISHED_SNAPSHOT"
    auth = load_authoritative_portfolio_snapshot()
    assert auth["dirty"] is True
    assert auth["holdings"]["QLD"] == pytest.approx(100.0)
    assert auth["daily_rows"][0]["weight_pct"] == pytest.approx(100.0)


def test_cash_reweight_rejects_revision_race_between_transactions(temp_db):
    from database import _reweight_latest_snapshot_for_cash

    daily = [{
        "ticker": "QLD", "shares": 9.0, "current_price": 100.0,
        "market_value_usd": 900.0, "weight_pct": 100.0,
    }]
    holdings = [{"ticker": "QLD", "weight_pct": 100.0}]
    revision_before = get_trade_revision()
    assert publish_portfolio_snapshot(
        "2026-08-01", daily, holdings,
        source_revision=revision_before, price_asof="2026-08-01",
    )["status"] == "complete"
    with temp_db.conn() as con:
        con.executemany(
            "INSERT INTO trades(date,ticker,action,quantity,price) "
            "VALUES('2026-08-01','CASH','BUY',?,1.0)",
            [(50.0,), (25.0,)],
        )

    with temp_db.conn() as con:
        result = _reweight_latest_snapshot_for_cash(
            con,
            as_of_date="2026-08-01",
            cash_usd=75.0,
            cash_krw=0.0,
            revision_before=revision_before,
            expected_revision_after=revision_before + 1,
        )

    assert result == {"updated": False, "reason": "TRADE_REVISION_CHANGED"}
    auth = load_authoritative_portfolio_snapshot()
    assert auth["dirty"] is True
    assert auth["holdings"]["QLD"] == pytest.approx(100.0)


def test_cash_reweight_accepts_snapshot_already_published_at_current_revision(temp_db):
    from database import _reweight_latest_snapshot_for_cash

    with temp_db.conn() as con:
        con.execute(
            "INSERT INTO trades(date,ticker,action,quantity,price) "
            "VALUES('2026-08-01','CASH','BUY',100.0,1.0)"
        )
    current_revision = get_trade_revision()
    daily = [{
        "ticker": "QLD", "shares": 9.0, "current_price": 100.0,
        "market_value_usd": 900.0, "weight_pct": 90.0,
    }]
    holdings = [{"ticker": "QLD", "weight_pct": 90.0}]
    assert publish_portfolio_snapshot(
        "2026-08-01", daily, holdings,
        source_revision=current_revision, price_asof="2026-08-01",
    )["status"] == "complete"

    with temp_db.conn() as con:
        result = _reweight_latest_snapshot_for_cash(
            con,
            as_of_date="2026-08-01",
            cash_usd=100.0,
            cash_krw=0.0,
            revision_before=current_revision - 1,
            expected_revision_after=current_revision,
        )

    assert result == {"updated": True, "reason": "PORTFOLIO_ALREADY_CURRENT"}
    auth = load_authoritative_portfolio_snapshot()
    assert auth["dirty"] is False
    assert auth["holdings"]["QLD"] == pytest.approx(90.0)


def test_cash_reweight_rejects_unverified_snapshot_revision(temp_db):
    from database import _reweight_latest_snapshot_for_cash

    daily = [{
        "ticker": "QLD", "shares": 9.0, "current_price": 100.0,
        "market_value_usd": 900.0, "weight_pct": 100.0,
    }]
    holdings = [{"ticker": "QLD", "weight_pct": 100.0}]
    current_revision = get_trade_revision()
    assert publish_portfolio_snapshot(
        "2026-08-01", daily, holdings,
        source_revision=current_revision, price_asof="2026-08-01",
    )["status"] == "complete"
    with temp_db.conn() as con:
        con.execute(
            "UPDATE portfolio_snapshot_meta SET source_revision=NULL "
            "WHERE date='2026-08-01'"
        )

    with temp_db.conn() as con:
        result = _reweight_latest_snapshot_for_cash(
            con,
            as_of_date="2026-08-01",
            cash_usd=100.0,
            cash_krw=0.0,
            revision_before=current_revision,
            expected_revision_after=current_revision,
        )

    assert result == {"updated": False, "reason": "SNAPSHOT_REVISION_UNVERIFIED"}
    auth = load_authoritative_portfolio_snapshot()
    assert auth["dirty"] is True
    assert auth["holdings"]["QLD"] == pytest.approx(100.0)


def test_cash_reconciliation_uses_committed_ledger_for_subcent_noise(
    temp_db,
    monkeypatch,
):
    import database

    with temp_db.conn() as con:
        con.execute(
            "INSERT INTO trades(date,ticker,action,quantity,price) "
            "VALUES('2026-08-01','CASH','BUY',100.0,1.0)"
        )
    captured = {}

    def _capture_reweight(_con, **kwargs):
        captured.update(kwargs)
        return {"updated": False, "reason": "NO_SAME_DAY_PUBLISHED_SNAPSHOT"}

    monkeypatch.setattr(database, "_reweight_latest_snapshot_for_cash", _capture_reweight)

    result = save_strategy_cash_reconciliation(
        "2026-08-01", cash_usd=100.004, cash_krw=0.0,
        settled_cash_available_usd=100.004,
    )

    assert result["saved"] is True
    assert result["ledger_adjustment_usd"] == 0.0
    assert result["ledger_after_usd"] == 100.0
    assert captured["cash_usd"] == 100.0
    assert temp_db.count("trades") == 1


def test_cash_reconciliation_rolls_back_source_bundle_on_manual_write_failure(temp_db):
    import sqlite3

    with temp_db.conn() as con:
        con.execute("""
            CREATE TRIGGER abort_cash_manual_write
            BEFORE INSERT ON manual_indicators
            BEGIN
                SELECT RAISE(ABORT, 'manual blocked');
            END
        """)

    with pytest.raises(sqlite3.IntegrityError, match="manual blocked"):
        save_strategy_cash_reconciliation(
            "2026-08-01", cash_usd=100.0, cash_krw=0.0,
            settled_cash_available_usd=100.0,
        )

    assert temp_db.count("manual_indicators") == 0
    assert temp_db.count("trades") == 0


def test_cash_reconciliation_preserves_source_on_equal_count_ticker_mismatch(temp_db):
    daily = [{
        "ticker": "QLD", "shares": 9.0, "current_price": 100.0,
        "market_value_usd": 900.0, "weight_pct": 100.0,
    }]
    holdings = [{"ticker": "QLD", "weight_pct": 100.0}]
    assert publish_portfolio_snapshot(
        "2026-08-01", daily, holdings,
        source_revision=get_trade_revision(), price_asof="2026-08-01",
    )["status"] == "complete"
    with temp_db.conn() as con:
        con.execute(
            "UPDATE portfolio_holdings SET ticker='RSSB' "
            "WHERE date='2026-08-01' AND ticker='QLD'"
        )

    result = save_strategy_cash_reconciliation(
        "2026-08-01", cash_usd=100.0, cash_krw=0.0,
        settled_cash_available_usd=100.0,
    )

    assert result["saved"] is True
    assert result["portfolio_reweighted"] is False
    assert result["portfolio_refresh_reason"] == "CASH_DENOMINATOR_REWEIGHT_FAILED"
    assert "ticker rowset mismatch" in result["portfolio_refresh_error"]
    assert temp_db.count("manual_indicators") == 4
    assert temp_db.count("trades") == 1
    with temp_db.conn() as con:
        assert con.execute(
            "SELECT ticker,weight_pct FROM portfolio_daily_state "
            "WHERE date='2026-08-01'"
        ).fetchall() == [("QLD", 100.0)]
        assert con.execute(
            "SELECT ticker,weight_pct FROM portfolio_holdings "
            "WHERE date='2026-08-01'"
        ).fetchall() == [("RSSB", 100.0)]


def test_cash_reconciliation_preserves_source_if_reweight_update_hits_no_row(temp_db):
    daily = [{
        "ticker": "QLD", "shares": 9.0, "current_price": 100.0,
        "market_value_usd": 900.0, "weight_pct": 100.0,
    }]
    holdings = [{"ticker": "QLD", "weight_pct": 100.0}]
    assert publish_portfolio_snapshot(
        "2026-08-01", daily, holdings,
        source_revision=get_trade_revision(), price_asof="2026-08-01",
    )["status"] == "complete"
    with temp_db.conn() as con:
        con.execute("""
            CREATE TRIGGER ignore_holdings_reweight
            BEFORE UPDATE OF weight_pct ON portfolio_holdings
            BEGIN
                SELECT RAISE(IGNORE);
            END
        """)

    result = save_strategy_cash_reconciliation(
        "2026-08-01", cash_usd=100.0, cash_krw=0.0,
        settled_cash_available_usd=100.0,
    )

    assert result["saved"] is True
    assert result["portfolio_reweighted"] is False
    assert result["portfolio_refresh_reason"] == "CASH_DENOMINATOR_REWEIGHT_FAILED"
    assert "did not update exactly one row" in result["portfolio_refresh_error"]
    assert temp_db.count("manual_indicators") == 4
    assert temp_db.count("trades") == 1
    with temp_db.conn() as con:
        assert con.execute(
            "SELECT weight_pct FROM portfolio_daily_state "
            "WHERE date='2026-08-01'"
        ).fetchone()[0] == 100.0
        assert con.execute(
            "SELECT weight_pct FROM portfolio_holdings "
            "WHERE date='2026-08-01'"
        ).fetchone()[0] == 100.0


def test_settled_cash_above_broker_cash_is_rejected_atomically(temp_db):
    with pytest.raises(ValueError, match="settled cash"):
        save_strategy_cash_reconciliation(
            "2026-08-01", cash_usd=100.0, cash_krw=0.0,
            settled_cash_available_usd=101.0)
    assert temp_db.count("manual_indicators") == 0
    assert temp_db.count("trades") == 0


def test_external_broker_difference_is_classified_without_second_cash_entry(temp_db):
    result = save_strategy_cash_reconciliation(
        "2026-08-01", cash_usd=300.0, cash_krw=0.0,
        settled_cash_available_usd=300.0,
        adjustment_type="RECONCILIATION_EXTERNAL",
    )
    assert result["ledger_adjustment_usd"] == 300.0
    with temp_db.conn() as con:
        leg_type, memo = con.execute(
            "SELECT leg_type,memo FROM trades").fetchone()
    assert leg_type == "RECONCILIATION_EXTERNAL"
    assert "외부입출금" in memo
    assert load_cash_ledger_evidence()["latest_cash_event"] is None


def test_out_of_order_or_future_reconciliation_cannot_rewrite_current_cash(temp_db):
    save_strategy_cash_reconciliation(
        "2026-08-01", cash_usd=100.0, cash_krw=0.0,
        settled_cash_available_usd=100.0)
    with pytest.raises(ValueError, match="precede latest bundle"):
        save_strategy_cash_reconciliation(
            "2026-07-31", cash_usd=50.0, cash_krw=0.0,
            settled_cash_available_usd=50.0)
    with pytest.raises(ValueError, match="future"):
        save_strategy_cash_reconciliation(
            "2999-01-01", cash_usd=50.0, cash_krw=0.0,
            settled_cash_available_usd=50.0)
    assert load_cash_ledger_evidence()["ledger_cash_usd"] == 100.0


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
    assert delta["WARN"] == 2
    assert "생산 판단 adaptive_growth_v2 / 승인형 전환 실운용 / 자동 주문 OFF" in output
    assert "STRUCTURE_READY 미충족" in output
    assert "구조 전환 방향 입력 미충족" in output

from copy import deepcopy

from analyzers.operations_console import (
    band_position,
    build_operations_snapshot,
    describe_vix_weather,
)
from config import ADAPTIVE_GROWTH_POLICY


def _policy_snapshot():
    bands = deepcopy(ADAPTIVE_GROWTH_POLICY["permanent_core"])
    bands.update(deepcopy(ADAPTIVE_GROWTH_POLICY["growth_by_state"]["Green"]))
    weights = {
        "RSSB": 15.0, "EDV": 7.5, "KMLM": 7.5, "RSSY": 10.0,
        "GDE": 10.0, "AVUV": 10.0, "QLD": 25.0, "QQQM": 2.0,
        "SGOV": 4.0, "CTA": 1.0, "NVDA": 4.0,
    }
    return {
        "as_of_date": "2026-08-01",
        "policy_version": "adaptive_growth_v2",
        "live_policy_version": "adaptive_growth_v2",
        "mode": "adaptive_transition_live",
        "migration_phase": "M1_POLICY_TRANSITION_LIVE",
        "market_state": "Green",
        "data_quality_level": "ok",
        "bands": bands,
        "qld_effective_cap": {
            "cap": 0.33, "controlling_rule": "state", "candidates": {"state": 0.33}
        },
        "structure_readiness": {
            "cash_equiv_weight_pct": 8.0,
            "satellite_weight_pct": 4.0,
            "failed_checks": ["growth_bucket_at_or_above_state_transition_floor"],
        },
        "portfolio_accounting": {
            "valid": True, "total_value_usd": 100_000.0,
            "weights_pct": weights,
            "market_values_usd": {
                ticker: weight * 1_000.0 for ticker, weight in weights.items()
            },
            "cash_equiv_value_usd": 8_000.0,
            "settled_cash_available_usd": 100.0,
        },
        "transition_plan": {
            "state": "REVIEW_ONLY", "actions": [], "action_count": 0,
            "funding": {"state": "NEEDS_FUNDING_SOURCE"},
        },
        "orders_enabled": False,
        "orders": [],
    }


def test_band_position_uses_per_asset_thresholds():
    band = {"hard_floor": 0.10, "soft_min": 0.11, "target": 0.15,
            "soft_max": 0.19, "hard_cap": 0.20}
    assert band_position(9.9, band)["code"] == "BELOW_HARD"
    assert band_position(10.5, band)["code"] == "BELOW_SOFT"
    assert band_position(15.2, band)["code"] == "IN_BAND"
    assert band_position(19.5, band)["code"] == "ABOVE_SOFT"
    assert band_position(20.1, band)["code"] == "ABOVE_HARD"


def test_effective_cap_can_tighten_qld_band():
    band = {"hard_floor": 0.15, "soft_min": 0.20, "target": 0.25,
            "soft_max": 0.30, "hard_cap": 0.35}
    assert band_position(28.0, band, effective_hard_cap_pct=27.5)["code"] == "ABOVE_HARD"
    assert band_position(18.0, band, effective_hard_cap_pct=15.0)["code"] == "ABOVE_HARD"


def test_target_only_cash_is_not_falsely_classified_as_green_band():
    result = band_position(0.37, {"target": 0.0})
    assert result == {
        "code": "TARGET_ONLY", "label": "상태 목표 추적", "severity": "INFO"
    }


def test_vix_weather_explains_layer0_conditional_watch_zone():
    quiet = describe_vix_weather(22.0, "cruise", layer0_active=False)
    warned = describe_vix_weather(22.0, "caution", layer0_active=True)
    assert quiet["label"] == "🟢 순항"
    assert "Layer 0 조기경보가 없어" in quiet["reason"]
    assert warned["label"] == "🟡 경계"
    assert "Layer 0 조기경보가 있어" in warned["reason"]


def test_structure_does_not_double_count_sgov_cash_equiv():
    console = build_operations_snapshot(
        regime={
            "date": "2026-08-01", "actions_usable": True,
            "data_quality": {"level": "ok"}, "annex_d_4tier": {"tier": "Green"},
            "gear_state": "standby", "vix_weather": "cruise",
        },
        policy_snapshot=_policy_snapshot(),
        migration_state={"phase": "M1_POLICY_TRANSITION_LIVE"},
        portfolio_snapshot={"found": True, "date": "2026-08-01"},
        portfolio_status={"usable_for_actions": True, "status": "complete", "date": "2026-08-01"},
        satellite_theme_by_ticker={"NVDA": "AI_PLATFORM_INFRA"},
        include_collection_health=False,
    )
    blocks = {item["id"]: item["current_pct"] for item in console["portfolio"]["structure_blocks"]}
    assert blocks == {"core": 61.0, "growth": 31.0, "cash": 8.0, "legacy": 0.0}
    # NVDA 4%는 QQQM 2%와 합쳐 성장 버킷 6%로 한 번만 계산된다.
    assert sum(blocks.values()) == 100.0
    cash_row = next(
        row for row in console["portfolio"]["asset_bands"]
        if row["ticker"] == "CASH_EQUIV"
    )
    assert cash_row["current_value_usd"] == 8_000.0
    assert console["execution"]["state"] == "READY"
    assert console["strategy_horizons"]["destination"]["authority"] == "PRODUCTION"
    shadow = console["strategy_horizons"]["destination"]["shadow_decision"]
    assert shadow["accounting"]["total_value_usd"] == 100_000.0
    assert shadow["satellite"]["theme_evidence"] == "AVAILABLE"


def test_data_blocked_is_not_red_market_state():
    console = build_operations_snapshot(
        regime={
            "date": "2026-08-01", "actions_usable": True,
            "data_quality": {"level": "blocked", "label": "VIX stale"},
            "annex_d_4tier": {"tier": "Green"},
            "gear_state": "standby", "vix_weather": "cruise",
        },
        policy_snapshot=_policy_snapshot(),
        migration_state={"phase": "M1_POLICY_TRANSITION_LIVE"},
        portfolio_snapshot={"found": True, "date": "2026-08-01"},
        portfolio_status={"usable_for_actions": True, "status": "complete", "date": "2026-08-01"},
        include_collection_health=False,
    )
    assert console["market_context"]["market_state"] == "Green"
    assert console["execution"]["state"] == "BLOCKED_DATA"


def test_absent_strategic_asset_is_zero_when_accounting_is_valid():
    snapshot = _policy_snapshot()
    snapshot["portfolio_accounting"]["weights_pct"].pop("QQQM")
    console = build_operations_snapshot(
        regime={
            "date": "2026-08-01", "actions_usable": True,
            "data_quality": {"level": "ok"}, "annex_d_4tier": {"tier": "Green"},
            "gear_state": "standby", "vix_weather": "cruise",
        },
        policy_snapshot=snapshot,
        migration_state={"phase": "M1_POLICY_TRANSITION_LIVE"},
        portfolio_snapshot={"found": True, "date": "2026-08-01"},
        portfolio_status={"usable_for_actions": True, "status": "complete", "date": "2026-08-01"},
        include_collection_health=False,
    )
    qqqm = next(row for row in console["portfolio"]["asset_bands"] if row["ticker"] == "QQQM")
    assert qqqm["current_pct"] == 4.0
    assert qqqm["status"]["code"] == "BELOW_HARD"


def test_actual_action_uses_adaptive_and_keeps_legacy_only_as_archived_reference():
    snapshot = _policy_snapshot()
    args = dict(
        regime={
            "date": "2026-08-01", "actions_usable": True,
            "data_quality": {"level": "ok"}, "annex_d_4tier": {"tier": "Green"},
            "gear_state": "standby", "vix_weather": "cruise",
            "action_items": [{
                "action": "BUY", "ticker": "RSSB", "target_pct": 20.0,
                "reason": "legacy minimum restore",
                "execution": {"state": "NEEDS_FUNDING_SOURCE", "required_usd": 1000,
                              "cash_available_usd": 100, "cash_shortfall_usd": 900,
                              "funding_options": ["NEW_CONTRIBUTION"]},
            }],
        },
        policy_snapshot=snapshot,
        migration_state={"phase": "M1_POLICY_TRANSITION_LIVE"},
        portfolio_snapshot={"found": True, "date": "2026-08-01"},
        portfolio_status={"usable_for_actions": True, "status": "complete", "date": "2026-08-01"},
        include_collection_health=False,
    )
    console = build_operations_snapshot(**args)
    actual = console["strategy_horizons"]["actual"]
    assert actual["policy_version"] == "adaptive_growth_v2"
    assert actual["authority"] == "PRODUCTION_TRANSITION"
    assert "legacy_reference" not in console["strategy_horizons"]
    console = build_operations_snapshot(**args, include_archived_reference=True)
    archived = console["strategy_horizons"]["legacy_reference"]
    assert archived["policy_version"] == "legacy_v5"
    assert archived["authority"] == "ARCHIVED_REFERENCE"
    assert archived["actions"][0]["execution_state"] == "NEEDS_FUNDING_SOURCE"
    assert archived["actions"][0]["transition_alignment"]["code"] == "DIVERGENT"
    assert console["strategy_horizons"]["legacy_conflict_count"] == 1


def test_live_policy_accounting_overlay_failure_blocks_actions(monkeypatch):
    import database
    from analyzers import cash_accounting

    monkeypatch.setattr(
        database, "load_latest_strategy_policy_snapshot", lambda: _policy_snapshot())
    monkeypatch.setattr(
        cash_accounting, "overlay_cash_on_policy_snapshot",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("cash link down")),
    )
    console = build_operations_snapshot(
        regime={
            "date": "2026-08-25", "actions_usable": True,
            "data_quality": {"level": "ok"}, "annex_d_4tier": {"tier": "Green"},
            "gear_state": "standby", "vix_weather": "cruise",
        },
        quadrant_snapshot={},
        policy_snapshot=None,
        migration_state={"phase": "M1_POLICY_TRANSITION_LIVE"},
        portfolio_snapshot={"found": True, "date": "2026-08-25"},
        portfolio_status={
            "usable_for_actions": True, "status": "complete", "date": "2026-08-25",
        },
        user_constraints={},
        risk_budget={"available": False},
        hard_cap_streaks={},
        bond_defense_overlay={"state": "AVAILABLE", "as_of_date": "2026-08-25"},
        satellite_theme_by_ticker={},
        include_collection_health=False,
    )

    assert console["execution"]["state"] == "BLOCKED_POLICY_ACCOUNTING"
    assert console["execution"]["actions_usable"] is False
    assert console["execution"]["policy_accounting_overlay"]["status"] == "failed"
    assert any(
        row["finding_id"] == "policy_accounting_overlay_failed"
        for row in console["health"]["findings"]
    )

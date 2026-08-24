from __future__ import annotations

from copy import deepcopy
from pathlib import Path

import strategy_registry as registry
from analyzers.adaptive_engine import effective_bands
from analyzers.policy_adapter import validate_adaptive_policy
from analyzers.strategy_transition import PHASE_SEQUENCE
from config import (
    ADAPTIVE_GROWTH_POLICY,
    STRATEGY_MIGRATION_POLICY,
)


ROOT = Path(__file__).resolve().parents[1]


def test_policy_and_phase_labels_come_from_registry(monkeypatch):
    policies = deepcopy(registry.ADAPTIVE_GROWTH_POLICY)
    policies["display_name_kr"] = "다음 목적지 전략"
    monkeypatch.setattr(registry, "ADAPTIVE_GROWTH_POLICY", policies)
    assert registry.policy_display_name(policies["policy_version"]) == "다음 목적지 전략"

    migration = deepcopy(registry.STRATEGY_MIGRATION_POLICY)
    migration["phases"] = (*migration["phases"], {
        "code": "M5_CANARY", "label_kr": "M5 · 소규모 검증",
    })
    monkeypatch.setattr(registry, "STRATEGY_MIGRATION_POLICY", migration)
    assert registry.migration_phase_label("M5_CANARY") == "M5 · 소규모 검증"


def test_ticker_sets_and_weights_follow_policy_changes(monkeypatch):
    production = deepcopy(registry.ADAPTIVE_GROWTH_POLICY)
    production["permanent_core"]["NEWCORE"] = {
        "target": 0.03, "soft_min": 0.01, "soft_max": 0.04,
        "hard_floor": 0.0, "hard_cap": 0.05,
    }
    monkeypatch.setattr(registry, "ADAPTIVE_GROWTH_POLICY", production)
    assert registry.production_weight_map_pct()["NEWCORE"] == 3
    assert "NEWCORE" in registry.decision_context_tickers()

    destination = deepcopy(registry.ADAPTIVE_GROWTH_POLICY)
    destination["permanent_core"]["ALTCORE"] = {
        "target": 0.01, "soft_min": 0.0, "soft_max": 0.02,
        "hard_floor": 0.0, "hard_cap": 0.03,
    }
    destination["legacy_sleeve"]["OLDALT"] = {
        "production_target": 0.0, "new_buys": False,
    }
    monkeypatch.setattr(registry, "ADAPTIVE_GROWTH_POLICY", destination)
    assert "ALTCORE" in registry.destination_asset_tickers()
    assert {"ALTCORE", "OLDALT"} <= registry.destination_strategic_tickers()


def test_benchmark_selector_follows_central_benchmark_registry(monkeypatch):
    benchmarks = [dict(item) for item in registry.BENCHMARKS]
    benchmarks.append({
        "name": "ALT_BM", "tickers": {"ALT": 1.0},
        "label_kr": "대안 벤치마크", "color": "#123456",
    })
    monkeypatch.setattr(registry, "BENCHMARKS", benchmarks)
    assert registry.benchmark_primary_tickers()[-1] == "ALT"
    assert registry.benchmark_specs()[-1]["label_kr"] == "대안 벤치마크"


def test_band_calculation_reads_current_policy_value(monkeypatch):
    band = ADAPTIVE_GROWTH_POLICY["growth_by_state"]["Green"]["QLD"]
    monkeypatch.setitem(band, "target", 0.271)
    assert effective_bands("Green")["QLD"]["target"] == 0.271


def test_migration_taxonomy_and_policy_are_consistent():
    phase_codes = tuple(item["code"] for item in STRATEGY_MIGRATION_POLICY["phases"])
    assert PHASE_SEQUENCE == phase_codes
    assert ADAPTIVE_GROWTH_POLICY["migration_phase"] in phase_codes
    assert validate_adaptive_policy() == []


def test_new_market_state_requires_explicit_execution_semantics():
    policy = deepcopy(ADAPTIVE_GROWTH_POLICY)
    policy["growth_by_state"]["Purple"] = deepcopy(
        policy["growth_by_state"]["Green"]
    )
    policy["satellite"]["new_buys_by_state"]["Purple"] = True

    issues = validate_adaptive_policy(policy)
    assert "missing or invalid accumulation mode for Purple" in issues

    policy["accumulation"]["Purple"] = {
        "mode": "NORMAL",
        "restore": 0.70,
        "momentum": 0.30,
        "cash_equiv": 0.00,
        "hard_cap_restore_fraction": 1.00,
        "hard_cap_restore_stages": ("hard_floor", "soft_min", "target"),
        "crisis_override": False,
        "criteria_kr": "새 상태의 명시적 판정 기준",
    }
    assert validate_adaptive_policy(policy) == []


def test_active_consumers_do_not_duplicate_current_registry_values():
    forbidden_by_file = {
        "advisor/native_context.py": ('"gpt-5.6-sol"',),
        "pages/07_ai_analysis.py": (
            'model: str = "claude-opus-5"',
            'for ticker in ["QLD", "RSSB"',
        ),
        "pages/05_performance.py": ('options=["SPY", "QQQ", "NTSX", "RPAR"]',),
        "pages/06_backtest.py": ('DEFAULT_WEIGHTS = {', '"SPY 100%"'),
        "collect_indicators.py": (
            'corr_targets = ["RSSB"',
            '"RSST": "RSST"',
        ),
        "analyzers/strategy_transition.py": (
            'PHASE_SEQUENCE = (',
            'or "M0_DESIGN_SHADOW"',
        ),
        "ui/console_components.py": (
            '"legacy_v5": "기존 전략 v5"',
            '"M1_REVIEW": "M1 · 재원·수량 전환안 검토"',
        ),
    }
    for relative, forbidden in forbidden_by_file.items():
        source = (ROOT / relative).read_text(encoding="utf-8")
        for literal in forbidden:
            assert literal not in source, f"duplicated registry value in {relative}: {literal}"

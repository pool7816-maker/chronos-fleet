import numpy as np
import pandas as pd
import pytest

from analyzers.bond_stock_comovement import (
    METRIC_KEYS,
    classify_bond_regime,
    load_current_bond_defense_overlay,
    metrics_to_indicator_rows,
    rolling_bond_stock_beta,
    structural_beta,
)
from config import ADAPTIVE_GROWTH_POLICY, BOND_COMOVEMENT_POLICY


def _prices_and_yields(beta: float, periods: int = 180):
    idx = pd.bdate_range("2025-01-02", periods=periods)
    stock_return_pct = np.linspace(-1.2, 1.3, periods - 1)
    prices = np.r_[100.0, 100.0 * np.cumprod(1.0 + stock_return_pct / 100.0)]
    bond_return_pct = beta * stock_return_pct
    yield_change = -bond_return_pct / BOND_COMOVEMENT_POLICY["duration_years"]
    yields = np.r_[4.0, 4.0 + np.cumsum(yield_change)]
    return pd.Series(prices, index=idx), pd.Series(yields, index=idx)


def _metrics(**overrides):
    values = {
        "ready": 1.0,
        "nominal_now": -0.20,
        "inflation_now": -0.08,
        "real_now": -0.12,
        "real_direct_now": -0.10,
        "nominal_structural": -0.20,
        "inflation_structural": -0.08,
        "real_structural": -0.12,
        "real_direct_structural": -0.10,
        "real_yield_change_63d": 0.0,
        "tlt_1m_pct": 1.0,
        "common_observations": 800.0,
        "completed_quarters": 12.0,
        "reconciliation_gap": 0.02,
    }
    values.update(overrides)
    return values


def test_official_approximation_recovers_signed_beta():
    stock, yields = _prices_and_yields(-0.75)
    result = rolling_bond_stock_beta(stock, yields)
    assert len(result) > 0
    assert result.iloc[-1]["beta"] == pytest.approx(-0.75, abs=1e-10)
    assert result.iloc[-1]["n"] == 90


def test_no_forward_fill_means_missing_dates_reduce_common_window():
    stock, yields = _prices_and_yields(-0.5, periods=100)
    sparse = yields.drop(yields.index[10:20])
    result = rolling_bond_stock_beta(stock, sparse)
    # 90 observations need 91 common levels; only 90 remain after removing 10.
    assert result.empty


def test_structural_beta_excludes_current_incomplete_quarter():
    dates = pd.to_datetime([
        "2024-03-29", "2024-06-28", "2024-09-30", "2024-12-31",
        "2025-03-31", "2025-06-30", "2025-09-30", "2025-12-31",
        "2026-02-15",
    ])
    frame = pd.DataFrame({"beta": list(range(1, 10)), "robust_se": 0.1, "n": 90}, index=dates)
    result = structural_beta(frame, as_of="2026-02-15", quarters=12, minimum_quarters=6)
    assert result["quarter_count"] == 8
    assert result["value"] == pytest.approx(4.5)
    assert "2026Q1" not in result["quarter_values"]


def test_regime_separates_comovement_from_duration_stress():
    defensive = classify_bond_regime(_metrics(), move=70.0, tlt_1m_pct=1.0)
    assert defensive["state"] == "DEFENSE_AVAILABLE"

    price_stress = classify_bond_regime(
        _metrics(real_yield_change_63d=0.60), move=70.0, tlt_1m_pct=-4.0)
    assert price_stress["comovement_state"] == "DEFENSIVE_CONFIRMED"
    assert price_stress["state"] == "DURATION_STRESS"

    impaired = classify_bond_regime(_metrics(
        nominal_now=0.20,
        nominal_structural=0.20,
        real_structural=0.10,
        inflation_structural=0.10,
    ))
    assert impaired["comovement_state"] == "FULLY_IMPAIRED"
    assert impaired["state"] == "DEFENSE_IMPAIRED"


def test_nowcast_conflict_never_increases_bond_defense_target():
    result = classify_bond_regime(_metrics(nominal_now=0.20))
    assert result["structural_nowcast_conflict"] is True
    assert result["state"] == "BASE_MIXED"
    assert result["research_targets"]["EDV"] == 0.07


def test_research_target_grids_preserve_core_and_existing_hard_bands():
    fixed = sum(
        ADAPTIVE_GROWTH_POLICY["permanent_core"][ticker]["target"]
        for ticker in ("AVUV", "CTA", "RSSY")
    )
    for targets in BOND_COMOVEMENT_POLICY["research_targets"].values():
        assert sum(targets.values()) == pytest.approx(0.31)
        assert sum(targets.values()) + fixed == pytest.approx(0.50)
        for ticker, target in targets.items():
            band = ADAPTIVE_GROWTH_POLICY["permanent_core"][ticker]
            assert band["hard_floor"] <= target <= band["hard_cap"]
        assert targets["GDE"] + targets["KMLM"] <= ADAPTIVE_GROWTH_POLICY["dynamic_caps"]["inflation_group_cap"]


def test_failed_collection_writes_only_current_ready_zero_marker():
    rows = metrics_to_indicator_rows("2026-08-22", {"ready": 0.0, "error": "network"})
    assert rows == [("2026-08-22", "BOND_REGIME_DATA_READY", 0.0)]


def test_db_loader_uses_latest_ready_bundle_and_never_old_success(temp_db):
    old = _metrics()
    with temp_db.conn() as con:
        con.executemany(
            "INSERT OR REPLACE INTO market_indicators(date,keyword,value) VALUES(?,?,?)",
            metrics_to_indicator_rows("2026-08-21", old),
        )
        con.execute(
            "INSERT OR REPLACE INTO market_indicators(date,keyword,value) VALUES(?,?,?)",
            ("2026-08-22", METRIC_KEYS["ready"], 0.0),
        )
    result = load_current_bond_defense_overlay()
    assert result["as_of_date"] == "2026-08-22"
    assert result["state"] == "BLOCKED_DATA"

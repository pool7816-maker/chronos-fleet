from copy import deepcopy
from decimal import Decimal

import pytest

from analyzers.core_transition_plan import build_core_transition_stage
from analyzers.core_transition_scenario import compare_core_funding, simulate_core_transition_contributions
from config import ADAPTIVE_GROWTH_POLICY


def _scenario(periods, *, assets=None, cash=1000, buy_tickers=None, qld_cap=None):
    base = ADAPTIVE_GROWTH_POLICY["permanent_core"]
    core = deepcopy(base)
    core["GDE"] = dict.fromkeys(("hard_floor", "soft_min", "target", "soft_max", "hard_cap"), 0)
    core["CTA"] = dict(core["GDE"])
    core["KMLM"].update(hard_floor=.06, soft_min=.07, target=.09, soft_max=.11, hard_cap=.13)
    core["SCHD"] = dict(core["RSSB"])
    if assets is None:
        assets = {ticker: band["target"] * 10000 for ticker, band in core.items()}
        assets.update(QLD=2900, QQQM=1100)
    return simulate_core_transition_contributions(
        market_values_usd=assets, cash_equiv_value_usd=cash, periods=periods,
        core_bands=core, retiring_tickers=("CTA", "GDE"), new_buy_tickers=buy_tickers,
        qld_effective_cap_pct=qld_cap,
    )


def _month(state, amount, **kwargs):
    return {"market_state": state, "contribution_usd": amount, **kwargs}


def _cash(row):
    return sum(item["amount_usd"] for item in row["allocations"] if item["ticker"] == "CASH_EQUIV")


def test_six_deposits_conserve_cents_and_keep_stage_fixed():
    periods = [_month(s, amount) for s, amount in zip(
        ("Green", "Amber", "Orange", "Red", "Amber", "Green"),
        (100, 300.01, 50, 71.04, 200, 0),
    )]
    result = _scenario(periods)
    assert result["review_only"] and not result["orders_enabled"]
    assert not result["automatic_phase_advance"]
    total = Decimal(str(result["initial_total_usd"]))
    for row, input_row in zip(result["periods"], periods):
        deposit = Decimal(str(input_row["contribution_usd"]))
        total += deposit
        assert sum(Decimal(str(i["amount_usd"])) for i in row["allocations"]) == deposit
        assert sum(Decimal(str(x)) for x in row["balances_after_usd"].values()) == total
        assert Decimal(str(row["total_after_usd"])) == total
        assert not ({"CTA", "GDE"} & {i["ticker"] for i in row["allocations"]})
    assert result["total_contributions_usd"] == 721.05
    assert result["periods"][1]["momentum_shadow_cash_usd"] == 45


def test_state_cash_gates_apply_even_when_core_is_missing():
    result = _scenario([_month("Red", 100), _month("Orange", 100), _month("Amber", 100)],
                       assets={"GDE": 7900, "CTA": 2000}, cash=100)
    red, orange, amber = result["periods"]
    assert _cash(red) == 100
    assert _cash(orange) >= 70
    assert _cash(amber) >= 15
    assert any(i["ticker"] == "SCHD" for i in orange["allocations"])
    assert not any(i["stage"] in ("soft_min", "target") for i in orange["allocations"])
    assert red["growth_bucket_after_pct"] == 0
    assert red["balances_after_usd"]["CTA"] == 2000


def test_retiring_legacy_and_cash_never_fill_growth_bucket():
    result = _scenario([_month("Green", 500)], assets={"SCHD": 700, "GDE": 3000,
                       "CTA": 1000, "QUAL": 1000, "SCENARIO_SATELLITE": 2000}, cash=2300)
    row, = result["periods"]
    assert row["growth_bucket_after_pct"] == round(2000 / 10500 * 100, 4)
    assert "QQQM" not in {item["ticker"] for item in row["allocations"]}


def test_entering_ticker_changes_growth_classification_only_at_positive_stage():
    assets = {"SCHD": 200, "CTA": 600, "GDE": 500, "QUAL": 400, "QQQM": 100}
    for progress, expected in ((0, 15), (25, 5), (100, 5)):
        stage = build_core_transition_stage(progress)
        result = simulate_core_transition_contributions(
            market_values_usd=assets, cash_equiv_value_usd=200, periods=[_month("Red", 0)],
            core_bands=stage["bands"], retiring_tickers=stage["retiring_tickers"],
            new_buy_tickers=stage["new_buy_tickers"],
        )
        assert result["periods"][0]["growth_bucket_after_pct"] == expected


def test_path_comparison_keeps_residuals_and_uses_same_qld_cap():
    assets = {"GDE": 800, "CTA": 500, "QLD": 2800}
    result = compare_core_funding(
        market_values_usd=assets, cash_equiv_value_usd=5900, market_state="Green",
        selected_stage=build_core_transition_stage(25), destination_stage=build_core_transition_stage(100),
        after_contributions_usd={**assets, "CASH_EQUIV": 6900}, qld_effective_cap_pct=25,
    )
    dca, staged, immediate = result
    assert dca["total_usd"] == 11000
    assert staged["total_usd"] == immediate["total_usd"] == 10000
    assert staged["qld_cap_excess_usd"] == immediate["qld_cap_excess_usd"] == 300
    assert all(row["retiring_value_usd"] == 1300 for row in result)
    assert immediate["core_cap_excess_usd"] == 1300


def test_data_hold_and_park_fraction_constrain_spending_with_no_credit():
    periods = [_month("Green", 111, data_ready=False),
               _month("Green", 100, contribution_park_fraction=.5,
                      blocked_buy_tickers=["SCHD"])]
    result = _scenario(periods, assets={"GDE": 9500}, cash=500)
    held, restricted = result["periods"]
    assert held["allocations"] == [{"ticker": "CASH_EQUIV", "stage": "DATA_HOLD", "amount_usd": 111}]
    assert _cash(restricted) >= 50
    assert "SCHD" not in {item["ticker"] for item in restricted["allocations"]}


def test_qld_dynamic_cap_and_stage_eligibility_are_respected():
    row, = _scenario([_month("Green", 900)], assets={"GDE": 8200, "QLD": 1200},
                     cash=600, buy_tickers=["RSSB", "EDV"], qld_cap=10)["periods"]
    assert not {"QLD", "SCHD", "KMLM", "CTA", "GDE"} & {item["ticker"] for item in row["allocations"]}


@pytest.mark.parametrize("assets,periods", [
    ({"SGOV": 10}, [_month("Green", 10)]),
    ({"BUYING_POWER": 100}, [_month("Red", 10)]),
    ({"SCHD": -1}, [_month("Green", 10)]),
    ({"SCHD": float("nan")}, [_month("Green", 10)]),
    ({"SCHD": 10, "schd": 2}, [_month("Green", 10)]),
    ({}, [_month("Green", -2)]),
    ({}, [_month("UNKNOWN", 10)]),
])
def test_invalid_scenario_fails_closed(assets, periods):
    with pytest.raises(ValueError):
        _scenario(periods, assets=assets)

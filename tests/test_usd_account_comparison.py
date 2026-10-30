from copy import deepcopy
import pytest
from analyzers import usd_account_comparison as comparison
from research_observations import ResearchError, digest
from tests.test_usd_account_replay import spec as book, event


def spec():
    return {"contract": comparison.CONTRACT, "account": book(), "qqq": book(),
            "benchmark_policy": "DECLARED_QQQ_AND_CASH_PATH",
            "assumptions": {**comparison.ASSUMPTIONS, "qqq_units": "FRACTIONAL"}}


def run(value):
    before = deepcopy(value)
    result = comparison.compare(value)
    assert before == value and result["sha256"] == digest(result["payload"])
    return result["payload"]


def test_paired_same_capital_flows_and_grid_without_cost_or_buy_hold_certification():
    value = spec()
    for b in (value["account"], value["qqq"]):
        b["sessions"][0]["events"] = [event("DEPOSIT", amount_usd=20.)]
    value["account"]["sessions"][1]["prices"]["QQQ"] = 110.
    p = run(value)
    assert p["return_difference_pp"] > 0 and p["ending_nav_difference_usd"] == 10
    assert p["rows"][0]["external_flow_usd"] == 20
    assert not p["equal_cost_policy_certified"] and not p["benchmark_buy_hold_certified"]
    assert not p["account_return_certified"] and not p["execution_authority"]


def test_same_net_flow_is_not_same_flow_sequence():
    value = spec()
    value["account"]["sessions"][0]["events"] = [event("DEPOSIT", amount_usd=100.)]
    value["qqq"]["sessions"][0]["events"] = [event("DEPOSIT", amount_usd=50.), event("DEPOSIT", ident="e2", amount_usd=50.)]
    with pytest.raises(ResearchError, match="FLOW_MISMATCH"):
        run(value)


def test_per_book_costs_are_in_returns_and_are_not_silently_made_equal():
    value = spec()
    for label, fee in (("account", 2.), ("qqq", 1.)):
        value[label]["sessions"][0]["events"] = [event("BUY", ticker="QQQ", quantity=.5, price_usd=100., fee_usd=fee, settlement_date="2026-10-02")]
    p = run(value)
    assert p["return_difference_pp"] == pytest.approx(-.5)
    assert p["account_costs_and_distributions"]["trade_fees_usd"] == 2
    assert p["qqq_costs_and_distributions"]["trade_fees_usd"] == 1


@pytest.mark.parametrize("change,code", [
    (lambda v: v["qqq"]["initial"].update(cash_usd=101.), "CAPITAL_MISMATCH"),
    (lambda v: v["qqq"].update(sessions=v["qqq"]["sessions"][:1]), "GRID_MISMATCH"),
    (lambda v: v.update(benchmark_policy="QQQ_100_PERCENT_BUY_HOLD"), "CONTRACT"),
    (lambda v: v["assumptions"].update(costs="FREE_TRADES"), "ASSUMPTIONS"),
    (lambda v: v["qqq"]["sessions"][0].update(events=[event("BUY", ticker="QQQ", quantity=.1, price_usd=99., fee_usd=0., settlement_date="2026-10-02")]), "CLOSE_FILL"),
])
def test_unverified_or_different_conditions_are_rejected(change, code):
    value = spec()
    change(value)
    with pytest.raises(ResearchError, match=code):
        run(value)


def test_whole_units_and_reference_asset_scope_are_enforced():
    value = spec()
    value["assumptions"]["qqq_units"] = "WHOLE"
    value["qqq"]["initial"]["positions"]["QQQ"] = 1.5
    value["qqq"]["initial"]["cash_usd"] = 50.
    with pytest.raises(ResearchError, match="WHOLE_UNIT"):
        run(value)
    value = spec()
    value["qqq"]["initial"]["positions"] = {"SPY": 1.}
    value["qqq"]["initial"]["prices"] = {"SPY": 100.}
    for frame in value["qqq"]["sessions"]:
        frame["prices"] = {"SPY": 100.}
    with pytest.raises(ResearchError, match="REFERENCE_OPENING"):
        run(value)

"""Economic dollar P&L identities, using synthetic books only."""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from analyzers.usd_period_attribution import calculate
from research_observations import ResearchError, digest
from tests.test_usd_account_replay import spec, event


def test_sale_dividend_split_example_reconciles_after_fees_and_tax():
    value = json.loads((Path(__file__).resolve().parents[1] / "examples/usd_account_synthetic.json").read_text(encoding="utf-8"))
    original = deepcopy(value)
    result = calculate(value)
    body = result["payload"]
    assert result["sha256"] == digest(body) and value == original
    assert body["account_net_pnl_usd"] == pytest.approx(23.8)
    assert body["attributed_net_pnl_usd"] == pytest.approx(23.8)
    assert body["securities"][0]["net_period_pnl_usd"] == pytest.approx(23.8)
    assert body["securities"][0]["trade_fees_usd"] == 1
    assert body["reconciliation_residual_usd"] == pytest.approx(0)
    assert not body["fifo_or_tax_basis_certified"] and not body["security_return_pct_calculated"]


def test_multi_security_pending_settlement_and_unallocated_cost_are_not_double_counted():
    value = spec(cash=500, positions={"QQQ": 1., "SPY": 2.}, count=3)
    value["initial"]["prices"]["SPY"] = 50.
    value["initial"]["pending"] = [{"id": "prior-income", "kind": "RECEIVABLE", "amount_usd": 30.,
                                    "settlement_date": "2026-10-01", "source_sha256": "a" * 64}]
    for frame in value["sessions"]:
        frame["prices"] = {"QQQ": 110., "SPY": 55.}
    value["sessions"][0]["events"] = [
        event("SELL", "sale", ticker="SPY", quantity=1., price_usd=55., fee_usd=1., settlement_date="2026-10-05"),
        event("BUY", "buy", ticker="QQQ", quantity=1., price_usd=110., fee_usd=2., settlement_date="2026-10-02"),
        event("DEPOSIT", "flow", amount_usd=100.)]
    value["sessions"][1]["events"] = [event("FEE", "custody", amount_usd=3.), event("TAX", "tax", amount_usd=2.),
        event("DIVIDEND", "income", ticker="SPY", gross_usd=10., withholding_usd=1., pay_date="2026-10-05")]
    body = calculate(value)["payload"]
    rows = {row["ticker"]: row for row in body["securities"]}
    assert rows["QQQ"]["net_period_pnl_usd"] == 8.
    assert rows["SPY"]["net_period_pnl_usd"] == 18.
    assert body["unallocated_account_cost_pnl_usd"] == -5.
    assert body["account_net_pnl_usd"] == body["attributed_net_pnl_usd"] == 21.


def test_full_exit_without_final_price_keeps_sale_and_late_dividend_profit():
    value = spec(count=2)
    value["sessions"][0]["events"] = [event("SELL", ticker="QQQ", quantity=1., price_usd=110.,
                                              fee_usd=1., settlement_date="2026-10-02")]
    value["sessions"][1]["prices"] = {}
    value["sessions"][1]["events"] = [event("DIVIDEND", "late-div", ticker="QQQ", gross_usd=5.,
                                             withholding_usd=1., pay_date="2026-10-05")]
    body = calculate(value)["payload"]
    assert body["securities"][0]["ending_market_value_usd"] == 0.
    assert body["attributed_net_pnl_usd"] == body["account_net_pnl_usd"] == 13.


def test_initial_receivable_and_payable_settlement_never_become_income():
    value = spec(cash=100, count=1)
    value["initial"]["pending"] = [{"id": "old-"+kind, "kind": kind, "amount_usd": amount,
                                    "settlement_date": "2026-10-01", "source_sha256": "a" * 64}
                                   for kind, amount in (("PAYABLE", 40.), ("RECEIVABLE", 30.))]
    body = calculate(value)["payload"]
    assert body["attributed_net_pnl_usd"] == body["account_net_pnl_usd"] == 0.


@pytest.mark.parametrize("problem", ["fee", "price", "auto-leg", "gap"])
def test_invalid_book_never_receives_attribution(problem):
    value = spec(count=1)
    if problem == "fee":
        value["sessions"][0]["events"] = [event("SELL", ticker="QQQ", quantity=1., price_usd=100.,
                                                  fee_usd=None, settlement_date="2026-10-01")]
    elif problem == "price": value["sessions"][0]["prices"] = {}
    elif problem == "auto-leg": value["sessions"][0]["events"] = [event("AUTO_CASH", amount_usd=100.)]
    else: value["sessions"][0]["date"] = "2026-10-02"
    with pytest.raises(ResearchError): calculate(value)

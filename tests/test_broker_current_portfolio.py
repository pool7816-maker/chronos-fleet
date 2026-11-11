from decimal import Decimal

from broker_current_portfolio import build_current_portfolio, observed_usd_allocation
from tests.test_broker_sync_snapshot import _NOW, _resource, _review


def _holding(**overrides):
    return {
        "symbol": "QQQ", "market": "US", "currency": "USD", "quantity": "2.125",
        "market_value": "21.25", "price": "10", "cost": "20",
        "average_price": "9", "profit_loss": "1.25", **overrides,
    }


def test_current_portfolio_combines_values_and_signed_quantities_from_both_brokers():
    review = _review()
    review["resources"]["meritz.holdings"] = _resource([_holding()])
    review["resources"]["toss.holdings"] = _resource([
        _holding(quantity="-0.125", market_value="-1.125", price="9",
                 cost="-1", profit_loss="-0.125"),
        _holding(symbol="QQQ", currency="KRW", market="KR", quantity="1", market_value="100"),
    ], account="e", evidence="e")
    portfolio = build_current_portfolio(review, now=_NOW)
    assert portfolio["status"] == "CURRENT" and portfolio["cohort_at"]
    usd = next(row for row in portfolio["positions"] if row["currency"] == "USD")
    assert Decimal(usd["quantity"]) == 2
    assert Decimal(usd["market_value"]) == Decimal("20.125")
    assert usd["price"] is None and usd["average_price"] == "9"
    assert Decimal(usd["cost"]) == 19 and Decimal(usd["profit_loss"]) == Decimal("1.125")
    assert usd["providers"] == ["meritz", "toss"]
    assert portfolio["valuation_by_currency"] == {"KRW": "100", "USD": "20.125"}
    assert portfolio["reported_cash_by_currency"] == {"USD": "-2.5", "KRW": "0"}
    assert portfolio["reported_value_by_currency"] == {"KRW": "100", "USD": "17.625"}
    allocation = observed_usd_allocation(portfolio)
    assert allocation["total_value_usd"] == 17.625
    assert set(allocation["weights_pct"]) == {"QQQ"}
    assert abs(allocation["weights_pct"]["QQQ"] + allocation["cash_pct"] - 100) < 1e-9
    assert portfolio["accounts"]["meritz"]["holdings"]["rows"][0]["price"] == "10"
    assert {(r["basis"], r["currency"], r["amount"]) for r in portfolio["cash"]} == {
        ("MERITZ_BALANCE", "USD", "-3"), ("MERITZ_ESTIMATED_BALANCE", "USD", "10"),
        ("TOSS_BUYING_POWER", "KRW", "0"), ("TOSS_BUYING_POWER", "USD", "0.5"),
    }
    assert not portfolio["settled_cash_certified"] and not portfolio["financial_import_allowed"]


def test_no_combined_positions_or_total_if_accounts_come_from_different_runs():
    review = _review()
    review["resources"]["toss.holdings"] = _resource([], run="e", account="e", evidence="e")
    review["resources"]["toss.cash"] = _resource([
        {"currency": "KRW", "buying_power": "0"}, {"currency": "USD", "buying_power": "10"},
    ], run="e", account="e", evidence="f")
    portfolio = build_current_portfolio(review, now=_NOW)
    assert portfolio["status"] == "PARTIAL" and portfolio["reason"] == "DIFFERENT_COLLECTION_ROUNDS"
    assert portfolio["positions"] is None and portfolio["valuation_by_currency"] == {}
    assert observed_usd_allocation(portfolio) is None
    assert all(account["status"] == "CURRENT" for account in portfolio["accounts"].values())


def test_missing_quote_and_market_value_keeps_quantity_and_withholds_currency_total():
    review = _review()
    review["resources"]["meritz.holdings"] = _resource([
        _holding(quantity="0.00001", price="0", market_value="0"),
    ])
    portfolio = build_current_portfolio(review, now=_NOW)
    assert portfolio["status"] == "CURRENT"
    assert portfolio["valuation_by_currency"] == {"KRW": "0", "USD": None}
    position, = portfolio["positions"]
    assert position["quantity"] == "0.00001"
    assert position["price"] is None and position["market_value"] is None
    assert portfolio["reported_value_by_currency"]["USD"] is None
    assert observed_usd_allocation(portfolio) is None


def test_failed_holdings_do_not_turn_the_other_account_into_a_total():
    review = _review()
    review["resources"]["meritz.holdings"]["attempt"] = {"status": "FAILED"}
    portfolio = build_current_portfolio(review, now=_NOW)
    assert portfolio["status"] == "PARTIAL"
    assert portfolio["accounts"]["meritz"]["holdings"]["rows"] is None
    assert portfolio["positions"] is None and portfolio["valuation_by_currency"] == {}
    assert {row["provider"] for row in portfolio["cash"]} == {"toss"}

from copy import deepcopy
import pytest
from research_observations import ResearchError, digest
from analyzers import usd_account_replay as replay

REF = "a" * 64


def spec(cash=100., positions=None, count=2):
    return {"contract": replay.CONTRACT, "currency": "USD",
            "price_basis": "UNADJUSTED_CLOSE_WITH_EXPLICIT_ACTIONS", "flow_timing": "END_OF_DAY_AFTER_INTERNAL_EVENTS",
            "initial": {"date": "2026-09-30", "cash_usd": cash,
                        "positions": {"QQQ": 1.} if positions is None else positions,
                        "prices": {"QQQ": 100.}, "pending": [], "source_sha256": REF},
            "sessions": [{"date": d, "prices": {"QQQ": 100.}, "price_source_sha256": REF, "events": []}
                         for d in ["2026-10-01", "2026-10-02", "2026-10-05"][:count]]}


def event(kind, ident="e1", **facts):
    return {"id": ident, "kind": kind, "source_sha256": REF, **facts}


def run(v):
    original = deepcopy(v)
    result = replay.replay(v)
    assert original == v and result["sha256"] == digest(result["payload"])
    return result["payload"]


@pytest.mark.parametrize("kind,amount", [("DEPOSIT", 90.), ("WITHDRAWAL", 50.)])
def test_eod_flow_neutrality_includes_idle_cash_and_is_not_a_certificate(kind, amount):
    v = spec(count=1)
    v["sessions"][0]["prices"]["QQQ"] = 110.
    baseline = run(v)
    v["sessions"][0]["events"] = [event(kind, amount_usd=amount)]
    p = run(v)
    assert p["linked_return_pct"] == pytest.approx(5.) == baseline["linked_return_pct"]
    assert p["net_investment_pnl_usd"] == pytest.approx(10.)
    assert p["rows"][0]["nav_before_external_flow_usd"] == 210.
    assert p["rows"][0]["nav_usd"] == 210 + (amount if kind == "DEPOSIT" else -amount)
    assert not p["account_return_certified"] and not p["execution_authority"]


def test_buy_fee_reserved_payable_and_settlement_are_counted_once():
    v = spec(cash=201., positions={})
    v["sessions"][0]["events"] = [event("BUY", ticker="QQQ", quantity=2., price_usd=100., fee_usd=1., settlement_date="2026-10-02")]
    p = run(v)
    first, second = p["rows"]
    assert first["cash_usd"] == 201 and first["payable_usd"] == 201
    assert first["nav_usd"] == 200 and first["available_cash_usd"] == 0
    assert second["cash_usd"] == second["payable_usd"] == 0
    assert second["nav_usd"] == 200 and second["daily_return_decimal"] == 0
    assert p["costs_and_distributions"]["trade_fees_usd"] == 1
    assert p["net_investment_pnl_usd"] == -1 and not p["ending_pending"]


def test_sale_receivable_in_nav_not_available_until_explicit_settlement():
    v = spec(cash=0.)
    sale = event("SELL", ticker="QQQ", quantity=1., price_usd=100., fee_usd=1., settlement_date="2026-10-02")
    v["sessions"][0]["events"] = [sale]
    p = run(v)
    assert p["rows"][0]["receivable_usd"] == p["rows"][0]["nav_usd"] == 99
    assert p["rows"][0]["available_cash_usd"] == 0
    assert p["rows"][1]["cash_usd"] == 99 and p["rows"][1]["receivable_usd"] == 0
    v["sessions"][0]["events"].append(event("BUY", ident="buy", ticker="QQQ", quantity=.5, price_usd=100., fee_usd=0., settlement_date="2026-10-02"))
    with pytest.raises(ResearchError, match="SHORTFALL"):
        run(v)


def test_dividend_accrual_net_of_tax_is_not_double_counted_at_payment():
    v = spec(cash=0.)
    for frame in v["sessions"]:
        frame["prices"]["QQQ"] = 99.
    v["sessions"][0]["events"] = [event("DIVIDEND", ticker="QQQ", gross_usd=1., withholding_usd=.15, pay_date="2026-10-02")]
    p = run(v)
    assert p["rows"][0]["receivable_usd"] == .85
    assert p["rows"][0]["nav_usd"] == pytest.approx(99.85)
    assert p["rows"][1]["cash_usd"] == .85 and p["rows"][1]["receivable_usd"] == 0
    assert p["rows"][1]["daily_return_decimal"] == 0
    assert p["net_investment_pnl_usd"] == pytest.approx(-.15)


def test_split_and_reverse_split_preserve_nav_with_unadjusted_prices():
    v = spec(cash=0.)
    v["sessions"][0]["events"] = [event("SPLIT", ticker="QQQ", ratio=2.)]
    v["sessions"][0]["prices"]["QQQ"] = 50.
    v["sessions"][1]["events"] = [event("SPLIT", ident="reverse", ticker="QQQ", ratio=.5)]
    p = run(v)
    assert p["rows"][0]["positions"]["QQQ"] == 2
    assert p["rows"][1]["positions"]["QQQ"] == 1
    assert p["linked_return_pct"] == p["net_investment_pnl_usd"] == 0


def test_opening_pending_is_explicit_and_fees_taxes_are_in_net_return():
    v = spec(cash=100., positions={})
    v["initial"]["pending"] = [
        {"id": "old-sale", "kind": "RECEIVABLE", "amount_usd": 50., "settlement_date": "2026-10-01", "source_sha256": REF},
        {"id": "old-buy", "kind": "PAYABLE", "amount_usd": 20., "settlement_date": "2026-10-01", "source_sha256": REF}]
    v["sessions"][0]["events"] = [event("FEE", amount_usd=1.), event("TAX", ident="tax", amount_usd=1.)]
    p = run(v)
    assert p["opening"]["nav_usd"] == 130
    assert p["rows"][0]["cash_usd"] == 128 and p["net_investment_pnl_usd"] == -2


def test_eod_deposit_cannot_fund_same_day_trade_and_adjusted_prices_are_rejected():
    v = spec(cash=0.)
    v["sessions"][0]["events"] = [event("DEPOSIT", amount_usd=100.), event("BUY", ident="buy", ticker="QQQ", quantity=1., price_usd=100., fee_usd=0., settlement_date="2026-10-01")]
    with pytest.raises(ResearchError, match="SHORTFALL"):
        run(v)
    v = spec()
    v["price_basis"] = "ADJUSTED_TOTAL_RETURN"
    with pytest.raises(ResearchError, match="ASSUMPTIONS"):
        run(v)


@pytest.mark.parametrize("mutate,code", [
    (lambda v: v["sessions"][0].update(date="2026-10-02"), "SESSION_GAP"),
    (lambda v: v["sessions"][0].update(prices={}), "HELD_PRICE"),
    (lambda v: v["initial"].update(source_sha256="unknown"), "SOURCE_HASH"),
    (lambda v: v["initial"].update(cash_usd=True), "NUMBER"),
    (lambda v: v["initial"].update(cash_usd=float("inf")), "NONFINITE"),
    (lambda v: v["sessions"][0].update(events=[event("AUTO_CASH", amount_usd=100)]), "UNSUPPORTED"),
    (lambda v: v["sessions"][0].update(events=[event("RECONCILIATION", amount_usd=100)]), "UNSUPPORTED"),
    (lambda v: v["sessions"][0].update(events=[event("DIVIDEND", ticker="QQQ", gross_usd=1., withholding_usd=2., pay_date="2026-10-02")]), "WITHHOLDING"),
    (lambda v: v["sessions"][0].update(events=[event("SELL", ticker="QQQ", quantity=1.000000001, price_usd=100., fee_usd=0., settlement_date="2026-10-02")]), "SELL_HOLDINGS"),
    (lambda v: v["sessions"][0].update(events=[event("BUY", ticker="QQQ", quantity=1., price_usd=1., fee_usd=0., settlement_date="2026-10-03")]), "SETTLEMENT_DATE"),
    (lambda v: v["sessions"][0].update(events=[event("FEE", amount_usd=1.), event("FEE", amount_usd=2.)]), "EVENT_ID"),
])
def test_unsupported_missing_or_inconsistent_inputs_fail_closed(mutate, code):
    v = spec()
    mutate(v)
    with pytest.raises(ResearchError, match=code):
        run(v)


def test_zero_nav_cannot_silently_restart_and_fractional_positions_are_not_dropped():
    v = spec(cash=100., positions={})
    v["sessions"][0]["events"] = [event("WITHDRAWAL", amount_usd=100.)]
    with pytest.raises(ResearchError, match="ZERO_NAV_RESTART"):
        run(v)
    v = spec(cash=0., positions={"QQQ": 1e-9})
    v["initial"]["prices"]["QQQ"] = 1e12
    for f in v["sessions"]:
        f["prices"]["QQQ"] = 1e12
    assert run(v)["opening"]["nav_usd"] == pytest.approx(1000.)


def test_weekend_gap_and_mdd_are_on_linked_returns_not_external_flows():
    v = spec(cash=0., count=3)
    for frame, price in zip(v["sessions"], [120., 90., 108.]):
        frame["prices"]["QQQ"] = price
    p = run(v)
    assert p["linked_return_pct"] == pytest.approx(8.) and p["mdd_pct"] == pytest.approx(-25.)


def test_limits_and_unknown_fields_do_not_create_partial_success(monkeypatch):
    v = spec()
    monkeypatch.setattr(replay, "MAX_SESSIONS", 1)
    with pytest.raises(ResearchError, match="SESSION_LIMIT"):
        run(v)
    monkeypatch.setattr(replay, "MAX_SESSIONS", 10)
    monkeypatch.setattr(replay, "MAX_BYTES", 1)
    with pytest.raises(ResearchError, match="SIZE"):
        run(v)


def test_missing_actual_fee_unknown_tax_and_authority_override_are_rejected():
    v = spec()
    v["sessions"][0]["events"] = [event("BUY", ticker="QQQ", quantity=.1, price_usd=100., settlement_date="2026-10-02")]
    with pytest.raises(ResearchError, match="AMBIGUOUS_EVENT"):
        run(v)
    v["sessions"][0]["events"] = [event("DIVIDEND", ticker="QQQ", gross_usd=1., withholding_usd=None, pay_date="2026-10-02")]
    with pytest.raises(ResearchError, match="NUMBER"):
        run(v)
    v = spec(); v["account_return_certified"] = True
    with pytest.raises(ResearchError, match="FIELDS"):
        run(v)


def test_final_redemption_is_allowed_but_reserved_payable_cannot_be_withdrawn():
    v = spec(cash=100., positions={}, count=1)
    v["sessions"][0]["events"] = [event("WITHDRAWAL", amount_usd=100.)]
    p = run(v)
    assert p["rows"][-1]["nav_usd"] == 0 and p["linked_return_pct"] == 0
    v = spec(cash=100., positions={}, count=1)
    v["initial"]["pending"] = [{"id": "payable", "kind": "PAYABLE", "amount_usd": 50., "settlement_date": "2026-10-02", "source_sha256": REF}]
    v["sessions"][0]["events"] = [event("WITHDRAWAL", amount_usd=51.)]
    with pytest.raises(ResearchError, match="SHORTFALL"):
        run(v)

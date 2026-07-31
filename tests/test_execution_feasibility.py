from analyzers.execution_feasibility import assess_action, evaluate_action_items


def _status():
    return {"usable_for_actions": True}


def test_buy_blocked_by_data_before_funding_judgment():
    out = assess_action(
        {"action": "BUY", "ticker": "RSSB", "target_pct": 20.0},
        total_value_usd=60_000,
        market_values={"RSSB": 9_000},
        cash_usd=200,
        data_quality={"level": "blocked", "label": "MOVE stale"},
        portfolio_status=_status(),
    )
    assert out["state"] == "BLOCKED_DATA"
    assert out["executable"] is False


def test_buy_needs_explicit_funding_source_when_cash_is_short():
    out = assess_action(
        {"action": "BUY", "ticker": "RSSB", "target_pct": 20.0},
        total_value_usd=60_000,
        market_values={"RSSB": 9_000},
        cash_usd=200,
        data_quality={"level": "ok"},
        portfolio_status=_status(),
    )
    assert out["state"] == "NEEDS_FUNDING_SOURCE"
    assert out["required_usd"] == 3000.0
    assert out["cash_shortfall_usd"] == 2800.0
    assert out["new_cash_to_target_usd"] == 3750.0
    assert "PAIRED_SELL" in out["funding_options"]


def test_buy_ready_only_when_existing_cash_covers_trade():
    out = assess_action(
        {"action": "BUY", "ticker": "RSSB", "target_pct": 20.0},
        total_value_usd=60_000,
        market_values={"RSSB": 11_500},
        cash_usd=1_000,
        data_quality={"level": "ok"},
        portfolio_status=_status(),
    )
    assert out["state"] == "READY_CASH"
    assert out["executable"] is True
    assert out["required_usd"] == 500.0


def test_hold_new_buys_does_not_block_sell():
    buy = assess_action(
        {"action": "BUY", "ticker": "RSSB", "target_pct": 20.0},
        total_value_usd=60_000, market_values={"RSSB": 9_000}, cash_usd=4_000,
        data_quality={"level": "hold_new_buys"}, portfolio_status=_status())
    sell = assess_action(
        {"action": "SELL", "ticker": "QLD", "target_pct": 20.0},
        total_value_usd=60_000, market_values={"QLD": 16_000}, cash_usd=0,
        data_quality={"level": "hold_new_buys"}, portfolio_status=_status())
    assert buy["state"] == "BLOCKED_NEW_BUY"
    assert sell["state"] == "READY_SELL"


def test_evaluate_action_items_attaches_metadata_without_trade_link():
    items = [{"action": "WATCH", "ticker": "QLD"}]
    out = evaluate_action_items(
        items,
        data_quality={"level": "ok"},
        portfolio_status=_status(),
        context={"total_value_usd": 100, "market_values": {"QLD": 100},
                 "cash_usd": 0},
    )
    assert items[0]["execution"]["state"] == "INFO"
    assert out["trade_linked"] is False


def test_golden_signal_uses_half_of_cash_and_sgov_pool():
    out = assess_action(
        {"action": "BUY", "ticker": "QLD", "funding_fraction": 0.5,
         "funding_pool": "SGOV"},
        total_value_usd=60_000,
        market_values={"QLD": 10_000, "SGOV": 20_000},
        cash_usd=2_000,
        data_quality={"level": "ok"},
        portfolio_status=_status(),
    )
    assert out["state"] == "NEEDS_FUNDING_SOURCE"
    assert out["required_usd"] == 11_000.0
    assert out["cash_shortfall_usd"] == 9_000.0
    assert out["paired_trade_usd"] == 9_000.0

from datetime import datetime, timedelta, timezone

import pytest

from analyzers.portfolio_trim_alerts import portfolio_trim_judgment, portfolio_trim_observation


NOW = datetime(2026, 11, 18, 10, tzinfo=timezone.utc)


def _sale(ticker, current, cap, action="REVIEW_TRIM_TO_SOFT_MAX"):
    return {"ticker": ticker, "current_pct": current, "hard_cap_pct": cap, "action": action}


def _console():
    return {
        "authority": {"adaptive_production": True},
        "execution": {"state": "READY"},
        "portfolio": {"accounting": {"valid": True}},
        "policy_snapshot": {"qld_effective_cap": {"cap": .15, "candidates": {"cutloss": .15}}},
        "source_as_of": {"policy": "2026-11-18", "portfolio": "2026-11-18"},
        "regime": {
            "data_quality": {"price_freshness": {"QQQ_PRICE": {
                "observation_date": "2026-11-17", "latest_completed_session_date": "2026-11-17",
                "age_sessions": 0,
            }}},
            "adaptive_cutloss": {"evidence_status": "CONFIRMED", "status": "cutloss_2",
                                 "price_asof": "2026-11-17"},
        },
        "strategy_horizons": {"destination": {"shadow_decision": {
            "policy_authority": "PRODUCTION",
            "hard_cap_plan": {"state": "REVIEW_ONLY", "sales": [
                _sale("QLD", 26.34, 15),
                _sale("RSSY", 11.2, 9),
                _sale("CTA", 8.2, 8, "WATCH_NATURAL_DILUTION"),
            ]},
        }}},
    }


def test_weight_warnings_follow_adopted_immediate_review_for_multiple_tickers():
    console = _console()
    judgment = portfolio_trim_judgment(console, now=NOW)
    observation = portfolio_trim_observation(console, now=NOW)
    assert judgment["state"] == "READY" and observation["observed_at"] == judgment["observed_at"]
    assert observation["breached_tickers"] == ["CTA", "QLD", "RSSY"]
    assert [(row["ticker"], row["current_pct"], row["limit_pct"]) for row in observation["alerts"]] == [
        ("QLD", 26.34, 15.0), ("RSSY", 11.2, 9.0),
    ]
    for row, alert in zip(judgment["rows"][:2], observation["alerts"]):
        assert alert["evidence"] == {
            "reason": row["reason"], "price_as_of": judgment["price_as_of"],
            "judgment_sha256": judgment["judgment_sha256"],
        }
    later = portfolio_trim_judgment(console, now=NOW + timedelta(seconds=30))
    assert later["judgment_sha256"] == judgment["judgment_sha256"]


@pytest.mark.parametrize("change", (
    {"authority": {"adaptive_production": False}},
    {"execution": {"state": "BLOCKED_PORTFOLIO"}},
    {"portfolio": {"accounting": {"valid": False}}},
    {"source_as_of": {"policy": "2026-11-18", "portfolio": "2026-11-17"}},
    {"regime": {}},
))
def test_missing_or_mismatched_evidence_cannot_close_alerts(change):
    invalid = {**_console(), **change}
    result = portfolio_trim_judgment(invalid, now=NOW)
    assert result["state"] == "UNAVAILABLE" and result["reason"] and result["rows"] == []
    assert portfolio_trim_observation(invalid, now=NOW) is None


def test_only_completed_qqq_session_and_confirmed_cutloss_are_usable():
    console = _console()
    regime = console["regime"]
    regime["adaptive_cutloss"]["evidence_status"] = "RETAINED"
    assert portfolio_trim_observation(console, now=NOW) is None
    regime["adaptive_cutloss"]["evidence_status"] = "CONFIRMED"
    regime["data_quality"]["price_freshness"]["QQQ_PRICE"]["age_sessions"] = 1
    assert portfolio_trim_observation(console, now=NOW) is None


def test_clean_plan_can_close_breaches_but_invalid_plan_cannot():
    console = _console()
    decision = console["strategy_horizons"]["destination"]["shadow_decision"]
    decision["hard_cap_plan"] = {"state": "BLOCKED_INPUT", "sales": []}
    assert portfolio_trim_observation(console, now=NOW) is None
    decision["hard_cap_plan"]["state"] = "NO_HARD_CAP_ACTION"
    assert portfolio_trim_observation(console, now=NOW)["breached_tickers"] == []


def test_new_trend_and_saved_policy_must_agree_before_delivery_or_recovery():
    console = _console()
    console["regime"]["adaptive_cutloss"]["status"] = "cutloss_1"
    assert portfolio_trim_observation(console, now=NOW) is None

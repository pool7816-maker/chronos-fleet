from analyzers.policy_adapter import build_shadow_policy_snapshot, legacy_qld_caps
from analyzers.regime import _judge_adaptive_qld_cutloss, _judge_qld_cutloss
from analyzers.strategy_controls import build_strategy_controls


DAY = "2026-11-18"
SESSION = "2026-11-17"


def _quality(*, age=0, completed=SESSION):
    return {"price_freshness": {"QQQ_PRICE": {"observation_date": SESSION,
            "latest_completed_session_date": completed, "age_sessions": age}}}


def _trend(temp_db, fast, slow):
    with temp_db.conn() as connection:
        connection.execute("""
            INSERT OR REPLACE INTO portfolio_etf(date,ticker,price,price_asof,sma60_st,sma120_st)
            VALUES (?, 'QQQ', 100, ?, ?, ?)
        """, (DAY, SESSION, fast, slow))


def test_cutloss_caps_use_market_recovery_independent_of_position(temp_db):
    _trend(temp_db, "60선 붕괴", "120선 붕괴")
    legacy = _judge_qld_cutloss({"QLD": 15.0})
    adaptive = _judge_adaptive_qld_cutloss(_quality(), today=DAY)
    assert legacy["status"] == "skip"
    assert adaptive["status"] == "cutloss_2"
    regime = {"cutloss": legacy, "adaptive_cutloss": adaptive}
    assert legacy_qld_caps(regime, {"QLD": 15.0})["cutloss"] == .15
    assert build_strategy_controls(regime)["blocked_buy_tickers"] == ["QLD"]
    assert build_shadow_policy_snapshot(
        market_state="Green", adaptive_cutloss=adaptive,
    )["adaptive_cutloss"] == adaptive

    _trend(temp_db, "60선 붕괴", "추세 유지")
    assert _judge_adaptive_qld_cutloss(_quality(), today=DAY)["status"] == "cutloss_1"
    _trend(temp_db, "추세 유지", "추세 유지")
    recovered = _judge_adaptive_qld_cutloss(_quality(), today=DAY)
    assert recovered["status"] == "ok" and recovered["evidence_status"] == "CONFIRMED"


def test_stale_price_does_not_release_saved_cutloss(temp_db, monkeypatch):
    monkeypatch.setattr("database.load_latest_strategy_policy_snapshot", lambda: {
        "qld_effective_cap": {"candidates": {"cutloss": .15}},
        "adaptive_cutloss": {"price_asof": SESSION},
    })
    _trend(temp_db, "추세 유지", "추세 유지")
    signal = _judge_adaptive_qld_cutloss(_quality(age=1, completed=DAY), today=DAY)
    assert signal["status"] == "cutloss_2" and signal["evidence_status"] == "RETAINED"
    assert build_strategy_controls({"adaptive_cutloss": signal})["blocked_buy_tickers"] == ["QLD"]


def test_missing_price_without_prior_signal_blocks_buy_without_guessing_cap(temp_db, monkeypatch):
    monkeypatch.setattr("database.load_latest_strategy_policy_snapshot", lambda: None)
    signal = _judge_adaptive_qld_cutloss({}, today=DAY)
    assert signal["status"] == "unknown"
    regime = {"adaptive_cutloss": signal}
    assert legacy_qld_caps(regime, {"QLD": 29.0})["cutloss"] is None
    assert build_strategy_controls(regime)["blocked_buy_tickers"] == ["QLD"]

# ══════════════════════════════════════════════════════════════════════
# tests/test_holdings_gate.py — Phase A 보유 권위/신선도 게이트 (run_regime)
#
# dirty(거래 변경 후 미재수집)·stale·blocked 면 실행 지시(적립·비중)는 보류하되
# 시장 신호(레짐·VIX 경보 등)는 유지 — 신호는 보여주되 실행만 보류.
# (temp_db — 외부 API 무관)
# ══════════════════════════════════════════════════════════════════════

from datetime import date

import database as db
from analyzers import regime


def _seed(temp_db):
    """calm 시장 + 권위 스냅샷(QLD/RSSB) 발행. today 반환."""
    temp_db.add_series("VIX", [15.0, 15.1, 14.9, 15.2, 15.0, 15.1, 14.8, 15.0, 15.2, 15.1])
    temp_db.add_series("MOVE", [90.0, 90.2, 89.8, 90.3, 90.1, 89.9, 90.4, 90.0, 89.7, 90.2])
    temp_db.add_series("VIX3M", [16.5, 16.6, 16.4, 16.7, 16.5, 16.6, 16.3, 16.5, 16.7, 16.4])
    temp_db.add_series("SKEW", [125.0, 125.2, 124.8, 125.3, 125.1, 124.9, 125.4, 125.0, 124.7, 125.2])
    temp_db.add_series("HY_SPREAD", [3.0] * 5)
    temp_db.add_series("FEAR_GREED", [55] * 5)
    temp_db.add_series("PC_EQUITY", [0.60, 0.61, 0.59, 0.62, 0.60])
    temp_db.add_indicator("SAHM_RULE", 0.1)
    temp_db.add_indicator("ICSA", 220_000)
    temp_db.set_qqq_mdd(0.0)
    today = date.today().isoformat()
    from tests.conftest import snap_rows
    db.publish_portfolio_snapshot(today, *snap_rows({"QLD": 20.0, "RSSB": 18.0}))
    return today


def test_gate_inactive_when_fresh(temp_db):
    _seed(temp_db)
    r = regime.run_regime(save=False)
    assert r["portfolio_status"]["usable_for_actions"] is True
    acc = r["accumulation_split"]
    assert not (isinstance(acc, dict) and acc.get("gated"))   # 정상(게이트 아님)


def test_gate_blocks_accumulation_when_dirty(temp_db):
    """거래 변경(dirty) → 70/30 적립 보류."""
    today = _seed(temp_db)
    db.mark_portfolio_snapshot_dirty(today + " 16:00:00")
    r = regime.run_regime(save=False)
    assert r["portfolio_status"]["usable_for_actions"] is False
    assert r["accumulation_split"].get("gated") is True
    assert r["accumulation_split"].get("blocked_by") == "portfolio_snapshot"


def test_gate_keeps_market_signals_when_dirty(temp_db):
    """dirty 여도 시장 신호·레짐 판정은 유지(보류 대상 아님) + 보류 경고 노출."""
    today = _seed(temp_db)
    db.mark_portfolio_snapshot_dirty(today + " 16:00:00")
    r = regime.run_regime(save=False)
    assert r["vix_weather"] == "cruise"      # 시장 신호 유지
    assert r["vix"] == 15.0
    assert r["label"]                        # 레짐 라벨 유지
    # 보류 경고가 action_items 에 존재
    assert any(isinstance(a, dict) and a.get("blocked_by") == "portfolio_snapshot"
               for a in r["action_items"])


def test_gate_blocked_when_no_snapshot(temp_db):
    """권위 스냅샷 발행 이력 없으면 blocked → 실행 지시 보류."""
    temp_db.add_series("VIX", [15] * 10)
    temp_db.set_qqq_mdd(0.0)
    r = regime.run_regime(save=False)
    assert r["portfolio_status"]["status"] == "blocked"
    assert r["accumulation_split"].get("gated") is True


def test_data_quality_blocks_accumulation_but_preserves_conditional_signal(temp_db):
    _seed(temp_db)
    with temp_db.conn() as c:
        c.execute("DELETE FROM market_indicators WHERE keyword='MOVE'")
    r = regime.run_regime(save=False)
    acc = r["accumulation_split"]
    assert acc.get("gated") is True
    assert acc.get("blocked_by") == "data_quality"
    assert acc.get("conditional_split") is not None

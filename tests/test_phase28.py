# ══════════════════════════════════════════════════════════════════════
# tests/test_phase28.py — P28 M1(전환 알림)·M2(대사)·M4(순유동성) hermetic
# ══════════════════════════════════════════════════════════════════════

import pytest

from notify import build_transition_alerts, get_telegram_creds
from reconcile_trades import reconcile


# ── M1: 전환 알림 순수 함수 ─────────────────────────────────────────

def test_alerts_on_transitions():
    prev = {"light_4tier": "green", "gear_state": "standby",
            "scenario_type": None, "cutloss_mode": "peacetime",
            "priority": 4, "golden_signal": 0, "panic_release": 0,
            "skew_divergence": 0, "vix_move_joint": 0}
    cur = dict(prev, light_4tier="amber", vix_move_joint=1, priority=2)
    alerts = build_transition_alerts(prev, cur)
    joined = " | ".join(alerts)
    assert len(alerts) == 3
    assert "green → amber" in joined
    assert "발동" in joined and "§4-3" in joined


def test_no_transition_silent():
    row = {"light_4tier": "green", "gear_state": "standby",
           "priority": 4, "golden_signal": 0}
    assert build_transition_alerts(row, dict(row)) == []


def test_first_record_silent():
    assert build_transition_alerts(None, {"light_4tier": "green"}) == []


def test_flag_release_also_alerts():
    prev = {"vix_move_joint": 1}
    cur = {"vix_move_joint": 0}
    alerts = build_transition_alerts(prev, cur)
    assert len(alerts) == 1 and "해제" in alerts[0]


def test_none_field_not_alerted():
    """직전 값 None(구버전 행) → 필드 전환으로 오탐하지 않음."""
    assert build_transition_alerts({"scenario_type": None},
                                   {"scenario_type": "Type1_Systemic"}) == []


def test_creds_missing_returns_none(temp_db, tmp_path, monkeypatch):
    import notify
    monkeypatch.setattr(notify, "DB_PATH", str(tmp_path / "x.db"))
    assert get_telegram_creds() is None       # secrets 없음 → 기능 비활성


# ── M2: 체결 대사 순수 함수 ─────────────────────────────────────────

def _r(d, t, a, q):
    return {"date": d, "ticker": t, "action": a, "quantity": q}


def test_reconcile_clean():
    rows = [_r("2026-07-01", "QLD", "BUY", 3.0)]
    assert reconcile(rows, list(rows))["clean"] is True


def test_reconcile_split_fills_aggregate():
    """증권사 분할 체결(1.5+1.5) vs DB 단일 3.0 → 합산 일치."""
    broker = [_r("2026-07-01", "QLD", "BUY", 1.5),
              _r("2026-07-01", "QLD", "BUY", 1.5)]
    db = [_r("2026-07-01", "QLD", "BUY", 3.0)]
    assert reconcile(broker, db)["clean"] is True


def test_reconcile_detects_all_diff_kinds():
    broker = [_r("2026-07-01", "QLD", "BUY", 3.0),
              _r("2026-07-02", "EDV", "SELL", 5.0)]
    db = [_r("2026-07-01", "QLD", "BUY", 2.0),          # 수량 불일치
          _r("2026-07-03", "GDE", "BUY", 1.0)]          # CSV 에 없음
    rep = reconcile(broker, db)
    assert rep["clean"] is False
    assert ("2026-07-02", "EDV", "SELL") in rep["missing_in_db"]
    assert ("2026-07-03", "GDE", "BUY") in rep["missing_in_csv"]
    assert rep["qty_mismatch"][0][0] == ("2026-07-01", "QLD", "BUY")


# ── M4: 순유동성 단위 정합 핀 ───────────────────────────────────────

def test_net_liquidity_units():
    """WALCL(백만$)/1000 − TGA(백만$)/1000 − RRP(십억$) — 실측 정정 핀.

    2026-07-08 첫 실행이 TGA 단위 오가정(십억$)을 -873,517 오류값으로 적발 —
    FRED WTREGEN 은 백만$ (실측 880,237 = $880.2B)."""
    walcl_musd, tga_musd, rrp_busd = 6_724_564.0, 880_237.0, 4.484
    net = round(walcl_musd / 1000.0 - tga_musd / 1000.0 - rrp_busd, 1)
    assert net == pytest.approx(5839.8, abs=0.1)   # ≈ $5.84T (실측일 재현)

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


# ── 2026-07-08 일괄 정비: FOMC 리마인더 / R7 휴장일 / cadence / orphan ──

def test_fomc_verdict_states():
    from datetime import date as d
    import health_check as hc
    dates = ["2026-07-29", "2026-09-16", "2026-10-28", "2026-12-09"]
    lv, msg = hc._fomc_calendar_verdict(dates, d(2026, 7, 8))
    assert lv == "ok" and "2026-07-29" in msg              # 잔여 충분
    lv, _ = hc._fomc_calendar_verdict(dates, d(2026, 11, 1))
    assert lv == "warn"                                    # 마지막까지 <60일
    lv, _ = hc._fomc_calendar_verdict(dates, d(2027, 1, 5))
    assert lv == "warn"                                    # 소진
    assert hc._fomc_calendar_verdict([], d(2026, 7, 8))[0] == "warn"


def test_bdays_skip_market_holiday():
    """R7: 2026-07-03(금, 독립기념일 대체휴장) 은 영업일 아님."""
    from analyzers.portfolio_state import _bdays_between
    # 목(7/2) → 월(7/6): 금요일이 휴장이라 영업일 1 (월요일만)
    assert _bdays_between("2026-07-02", "2026-07-06") == 1
    # 평상시 목→월 = 2 (금+월) — 휴장 없는 주로 대조
    assert _bdays_between("2026-07-09", "2026-07-13") == 2


def test_cadence_overrides():
    import health_check as hc
    assert hc._cadence_limit("M2_YOY") == 75               # 발표랙 실측 반영
    assert hc._cadence_limit("CAPEX_INFO_EQUIP_SW_YOY") == 200
    assert hc._cadence_limit("VIX") == hc._CADENCE_DAILY   # 기존 무영향


def test_orphan_cleanup_dry_and_apply(temp_db, monkeypatch):
    import cleanup_orphan_keywords as co
    with temp_db.conn() as c:
        c.execute("INSERT INTO market_indicators (date,keyword,value) "
                  "VALUES ('2026-01-01','TEDRATE',0.09)")
        c.execute("INSERT INTO market_indicators (date,keyword,value) "
                  "VALUES ('2026-01-01','USSLIND',1.5)")
        c.execute("INSERT INTO market_indicators (date,keyword,value) "
                  "VALUES ('2026-07-08','VIX',16.1)")      # 비대상 보존 확인
    rows = dict(co.preview())
    assert rows["TEDRATE"] == 1 and rows["USSLIND"] == 1
    monkeypatch.setattr("backup_db.backup_db", lambda keep=60: "(test-skip)")
    assert co.apply_cleanup() == 2
    assert dict(co.preview())["TEDRATE"] == 0
    with temp_db.conn() as c:
        assert c.execute("SELECT COUNT(*) FROM market_indicators "
                         "WHERE keyword='VIX'").fetchone()[0] == 1

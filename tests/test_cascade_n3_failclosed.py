# ══════════════════════════════════════════════════════════════════════
# tests/test_cascade_n3_failclosed.py — Cascade 내성 N3 (judge fail-closed)
#
# action_affecting judge 1개 크래시가 run_regime 전체(→ 전황판)를 죽이던 cascade 차단.
# 계약: 실패 시 (1) run_regime 미사망 + 핵심 레짐 생존, (2) 위험회피 기본값(미발동),
#       (3) 모든 BUY/SELL 제거 + actions_usable=False, (4) 권위 저장 거부(불완전 박제 금지),
#       (5) factor_rotation 실패 시 추측 포지션 미영속화.
# ══════════════════════════════════════════════════════════════════════

from analyzers import regime


def _seed_calm(db):
    """calm 시장 (test_regime_golden 와 동일 — run_regime 전 구간 도달 보장)."""
    _n = lambda b, k: [round(b + 0.001 * i, 4) for i in range(k)]
    db.add_series("VIX", _n(15, 10))
    db.add_series("MOVE", _n(90, 10))
    db.add_series("SKEW", _n(125, 10))
    db.add_series("VIX3M", _n(16, 10))     # v2026.06.25 critical 게이트 편입
    db.add_series("HY_SPREAD", [3.0] * 5)
    db.add_series("FEAR_GREED", [55] * 5)
    db.add_series("PC_EQUITY", _n(0.6, 5))
    db.set_qqq_mdd(0.0)
    import database as _dbm
    from datetime import date as _date
    _dbm.publish_portfolio_snapshot(_date.today().isoformat(), [], [])


# ── 기본값 팩토리 스키마(미발동·KeyError 차단) ──────────────────
def test_failclosed_default_schemas():
    assert regime._fc_hourglass()["active"] is False
    assert regime._fc_whipsaw()["active"] is False
    assert regime._fc_move_band()["band"] == "stable"
    assert regime._fc_inflation_special()["stage"] == "off"
    assert regime._fc_bubble()["qld_max"] == 0.40
    fr = regime._fc_factor_rotation()
    assert fr["switch_needed"] is False and "current_position" in fr


# ── 정상: actions_usable True + 권위 저장 (골든 동치) ──────────
def test_normal_actions_usable_and_saves(temp_db):
    _seed_calm(temp_db)
    r = regime.run_regime(save=True)
    assert r["actions_usable"] is True
    assert r["degraded_judges"] == []
    assert r.get("save_ok") is True
    assert temp_db.count("regime_log") == 1


# ── judge 예외 주입 → fail-closed ──────────────────────────────
def test_judge_failure_fails_closed(temp_db, monkeypatch):
    _seed_calm(temp_db)

    def _boom(*a, **k):
        raise RuntimeError("강제 판정 실패")

    monkeypatch.setattr(regime, "_judge_hourglass", _boom)
    r = regime.run_regime(save=True)

    # run_regime 미사망 + 핵심 레짐 생존(전황판 다운 아님)
    assert r["priority"] is not None and r["label"]
    # degraded 노출 + 매매 보류
    assert r["actions_usable"] is False
    assert "hourglass" in r["degraded_judges"]
    # 권위 저장 거부(불완전 판정 박제 금지)
    assert r.get("save_ok") is False
    assert "save_refused" in r
    assert temp_db.count("regime_log") == 0
    # 모든 BUY/SELL 제거
    assert not any(isinstance(a, dict) and a.get("action") in ("BUY", "SELL")
                   for a in r["action_items"])
    # 보류 통지 HOLD 삽입
    assert any(isinstance(a, dict) and a.get("blocked_by") == "judge_degraded"
               for a in r["action_items"])


# ── factor_rotation 실패 → 추측 포지션 미영속화 ────────────────
def test_factor_rotation_failure_skips_position_save(temp_db, monkeypatch):
    _seed_calm(temp_db)

    def _boom(*a, **k):
        raise RuntimeError("팩터 판정 실패")

    before = temp_db.count("factor_position")
    monkeypatch.setattr(regime, "_judge_factor_rotation", _boom)
    r = regime.run_regime(save=True)

    assert "factor_rotation" in r["degraded_judges"]
    assert r["actions_usable"] is False
    assert temp_db.count("factor_position") == before   # 추측 포지션 영속화 안 함

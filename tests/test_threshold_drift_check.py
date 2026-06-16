# ══════════════════════════════════════════════════════════════════════
# tests/test_threshold_drift_check.py — health_check.check_threshold_drift
#
# 고정 임계 표류 자동 감지: 고착률 ≥40% 면 WARN, 정상이면 OK.
# adaptive/물리적 지표는 스킵. (temp_db — 외부 API 무관)
# ══════════════════════════════════════════════════════════════════════

import health_check as hc


def _reset():
    hc._counts.update(OK=0, WARN=0, FAIL=0)


def test_drift_warns_on_stuck_fixed(temp_db):
    """PC_EQUITY(고정·비물리, enter 0.9/0.75 above) 전부 0.95 → 100% 고착 → WARN."""
    temp_db.add_series("PC_EQUITY", [0.95] * 300)
    _reset()
    hc.check_threshold_drift(temp_db.path)
    assert hc._counts["WARN"] >= 1


def test_drift_ok_when_healthy(temp_db):
    """PC_EQUITY 전부 0.5 (임계 한참 아래) → 0% 고착 → WARN 없음."""
    temp_db.add_series("PC_EQUITY", [0.5] * 300)
    _reset()
    hc.check_threshold_drift(temp_db.path)
    assert hc._counts["WARN"] == 0
    assert hc._counts["OK"] >= 1


def test_drift_skips_when_insufficient_data(temp_db):
    """데이터 <252 → 조용히 보류 (WARN/FAIL 없음)."""
    temp_db.add_series("PC_EQUITY", [0.95] * 100)
    _reset()
    hc.check_threshold_drift(temp_db.path)
    assert hc._counts["WARN"] == 0 and hc._counts["FAIL"] == 0


def test_drift_skew_brake_release_reachability(temp_db):
    """해제선 도달 0% 면 SKEW_BRAKE 경고 (원래 해제 130 문제를 잡던 신호).
    SKEW 전부 200(>현 해제 144) → <144 도달 0% → WARN.
    동시에 §4-2 트리거(150) 발동율 100%(전부 200≥150)도 WARN."""
    temp_db.add_series("SKEW", [200.0] * 300)
    _reset()
    hc.check_threshold_drift(temp_db.path)
    # SKEW 는 adaptive(스킵)지만 SKEW_BRAKE 해제선 + §4-2 트리거 점검은 별도로 돈다
    assert hc._counts["WARN"] >= 1


def test_drift_skew_rules_ok_at_median(temp_db):
    """SKEW 가 해제선(144)·트리거(150) 사이 정상 분포면 두 SKEW 점검 OK.
    절반 <144(해제 도달), 발동율 0%(전부 <150)."""
    temp_db.add_series("SKEW", [140.0, 142.0] * 150)   # 전부 <144 and <150
    _reset()
    hc.check_threshold_drift(temp_db.path)
    assert hc._counts["WARN"] == 0 and hc._counts["OK"] >= 2

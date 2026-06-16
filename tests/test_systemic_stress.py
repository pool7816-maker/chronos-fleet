# ══════════════════════════════════════════════════════════════════════
# tests/test_systemic_stress.py — Phase 22-A-① (정보성)
# STLFSI4 로 가격 Crisis Type 1 을 시스템 리스크 측면에서 확증/반증.
# 분류·행동 무변경 — 보조 표시 필드만. (외부 API 무관)
# ══════════════════════════════════════════════════════════════════════

from analyzers import regime


# ── 헬퍼 직접 (순수, DB 무관) ─────────────────────────────────────────

def test_type1_confirmed_when_stress_high():
    r = regime._systemic_stress("Type1_Systemic", 1.5)
    assert r["state"] == "confirmed" and "확증" in r["label"]


def test_type1_partial_mid():
    assert regime._systemic_stress("Type1_Systemic", 0.7)["state"] == "partial"


def test_type1_unconfirmed_low_stress():
    """가격은 시스템급(Type1)인데 STLFSI4 낮음 → 밸류 조정 의심."""
    r = regime._systemic_stress("Type1_Systemic", 0.2)
    assert r["state"] == "unconfirmed" and "밸류" in r["label"]


def test_calm_price_high_stress_is_lead_warning():
    """가격 평온(미격발) + 금융스트레스 상승 → 선행 경보."""
    r = regime._systemic_stress(None, 1.5)
    assert r["state"] == "lead_warning" and "선행" in r["label"]


def test_calm_price_low_stress_is_calm():
    assert regime._systemic_stress(None, -0.87)["state"] == "calm"


def test_type2_type3_elevated_and_calm():
    assert regime._systemic_stress("Type2_TechSolo", 1.2)["state"] == "elevated"
    assert regime._systemic_stress("Type3_Mixed", 0.0)["state"] == "calm"


def test_unknown_when_stlfsi_missing():
    assert regime._systemic_stress("Type1_Systemic", None)["state"] == "unknown"


def test_threshold_edges():
    # 정확히 confirm(1.0) → confirmed / 정확히 low(0.5) → partial
    assert regime._systemic_stress("Type1_Systemic", 1.0)["state"] == "confirmed"
    assert regime._systemic_stress("Type1_Systemic", 0.5)["state"] == "partial"
    assert regime._systemic_stress("Type1_Systemic", 0.49)["state"] == "unconfirmed"


# ── 분류기 통합 (systemic_stress 키 부착 — 분류 무변경) ─────────────────

def test_classifier_attaches_lead_warning(temp_db):
    temp_db.add_indicator("STLFSI4", 1.5)
    res = regime._classify_crisis_type(None)        # 미격발 → early return
    assert res["type"] is None                       # 분류 자체 무변경
    assert res["systemic_stress"]["state"] == "lead_warning"


def test_classifier_attaches_calm(temp_db):
    temp_db.add_indicator("STLFSI4", -0.87)
    res = regime._classify_crisis_type(None)
    assert res["systemic_stress"]["state"] == "calm"

# ══════════════════════════════════════════════════════════════════════
# tests/test_phase21_inflation_axis_v2.py — Phase 21-④b (룰화)
#
# 인플레 축 재설계가 **생산 INDICATOR_SCORE_RULES 에 승격**된 뒤의 회귀:
#   ① 레벨 고착 결함 제거: PPIACO 레벨만으론 더 이상 인플레 점수 안 움직임.
#   ② 생산 compute_inflation_score 가 실현 CPI/PCE YoY 를 직접 반영.
#   ③ backtest_inflation_axis 순수 함수 + OLD(레거시 동결)/NEW(=생산) 스펙.
#   ④ drift-guard: 생산 축이 v2 형태(CPI_YOY 편입·PPIACO/WTI 레벨 제거) +
#      NEW_INFLATION_SPEC == 생산본 + OLD_INFLATION_SPEC 는 레거시 레벨 동결.
#   ⑤ graceful: 실현 지표 미수집 시 None / 가용 부분집합 산출.
# 모두 외부 API 무관 (temp_db + 순수 계산). pytest -m "not live_api" 대상.
# ══════════════════════════════════════════════════════════════════════

from analyzers import period_analytics as pa
import backtest_inflation_axis as bt


def _production_inflation_spec() -> dict:
    """생산 INDICATOR_SCORE_RULES 의 인플레 기여분을 score_axis 형식으로 환산."""
    out = {}
    for kw, r in pa.INDICATOR_SCORE_RULES.items():
        axis = r.get("axis")
        if axis == "inflation":
            out[kw] = {"weight": r["weight"], "thresholds": r["thresholds"],
                       "scores": r["scores"]}
        elif axis == "both":
            out[kw] = {"weight": r["weight_inflation"],
                       "thresholds": r["thresholds"],
                       "scores": r["scores_inflation"]}
    return out


# ── ① 레벨 고착 결함 제거 (생산 축에서 PPIACO/WTI 레벨 퇴출) ───────────

def test_ppiaco_level_no_longer_moves_inflation(temp_db):
    """PPIACO 레벨(292)만 심으면 더 이상 인플레 점수 산출 안 됨 — 레벨 지표가
    축에서 빠졌으므로 n_used=0/None (이전엔 +3.0 고착이던 회귀)."""
    temp_db.add_indicator("PPIACO", 292.0)
    temp_db.add_indicator("WTI", 95.0)
    res = pa.compute_inflation_score()
    assert res["n_used"] == 0 and res["score"] is None


def test_production_tracks_realized_inflation(temp_db):
    """실현 CPI 2%대만 심으면 생산 인플레 점수가 음(-)/완만 — 실현 추종."""
    temp_db.add_indicator("CPI_YOY", 2.5)    # 2.0≤2.5<3.0 → -0.3
    res = pa.compute_inflation_score()
    assert res["n_used"] == 1 and res["score"] is not None
    assert abs(res["score"] - (-0.9)) < 1e-6   # -0.3 정규화 → -0.9


def test_production_high_realized_is_inflationary(temp_db):
    """2022형 고인플레(CPI 7%·PCE 6%·PPI YoY 12%·WTI_1M +20%) → 인플레 우위(+)."""
    for kw, v in {"CPI_YOY": 7.0, "PCE_YOY": 6.0, "PPIACO_YOY": 12.0,
                  "WTI_1M": 0.20, "T5YIE": 3.0, "T10YIE": 2.9}.items():
        temp_db.add_indicator(kw, v)
    res = pa.compute_inflation_score()
    assert res["score"] is not None and res["score"] > 1.5


def test_wti_1m_is_decimal_in_axis(temp_db):
    """WTI_1M 은 decimal(0.20=+20%) — 임계 [-0.05,0.05,0.15] 상 +1.0 버킷."""
    temp_db.add_indicator("WTI_1M", 0.20)
    res = pa.compute_inflation_score()
    assert res["n_used"] == 1 and abs(res["score"] - 3.0) < 1e-6


def test_inflation_graceful_when_empty(temp_db):
    res = pa.compute_inflation_score()
    assert res["score"] is None and res["n_used"] == 0


def test_quadrant_snapshot_integration_v2(temp_db):
    """전체 4분면 경로(성장 + 인플레 v2 + 분면 매핑)가 실현 인플레로 동작 —
    고성장·실현 4%대 → 인플레 우위(+)·유효 분면."""
    for kw, v in {"CFNAI": 0.5, "INDPRO_YOY": 3.0,
                  "CPI_YOY": 4.5, "PCE_YOY": 4.0, "T5YIE": 2.8}.items():
        temp_db.add_indicator(kw, v)
    snap = pa.get_quadrant_snapshot()
    assert snap["growth"] is not None and snap["inflation"] is not None
    assert snap["inflation"] > 0
    assert snap["quadrant"] in ("Q1", "Q2", "Q3", "Q4")


# ── ② drift-guard: 생산 축 = v2 + 스펙 일치 ───────────────────────────

def test_production_inflation_axis_is_v2():
    """룰화 적용 확인: 실현 YoY 편입 + 레벨 지표 제거."""
    rules = pa.INDICATOR_SCORE_RULES
    assert "CPI_YOY" in rules and rules["CPI_YOY"]["weight"] == 0.20
    assert "PCE_YOY" in rules and "PPIACO_YOY" in rules and "WTI_1M" in rules
    # 레벨 기반 옛 항목은 퇴출
    assert "PPIACO" not in rules and "WTI" not in rules
    # 기대 인플레 가중 축소
    assert rules["T5YIE"]["weight"] == 0.15 and rules["T10YIE"]["weight"] == 0.10


def test_new_spec_matches_production():
    """백테 NEW_INFLATION_SPEC 가 생산 인플레 축과 정확히 일치 (단일 진실)."""
    assert bt.NEW_INFLATION_SPEC == _production_inflation_spec()


def test_old_spec_is_frozen_legacy():
    """OLD_INFLATION_SPEC 는 레거시(레벨) 동결 — 더는 생산본과 일치하지 않음."""
    assert bt.OLD_INFLATION_SPEC["PPIACO"]["thresholds"] == [240, 260, 280]
    assert bt.OLD_INFLATION_SPEC != _production_inflation_spec()


# ── ③ 백테 순수 함수 ──────────────────────────────────────────────────

def test_legacy_saturates_but_new_is_moderate():
    """백테 대조 핵심: 동일 시점 — 레거시(PPIACO 292 레벨)는 +고착, 신(실현
    2%대)은 음/완만. 재설계 근거를 순수 함수로 재현."""
    old = bt.score_axis({"PPIACO": 292.0}, bt.OLD_INFLATION_SPEC)
    assert old["score"] is not None and old["score"] > 2.0
    new = bt.score_axis({"CPI_YOY": 2.5, "PCE_YOY": 2.3, "PPIACO_YOY": 1.0},
                        bt.NEW_INFLATION_SPEC)
    assert new["score"] is not None and new["score"] < 0.0
    assert old["score"] - new["score"] > 2.0


def test_to_monthly_keeps_last_obs_of_month():
    obs = [("2024-02-10", 3.0), ("2024-01-31", 1.0), ("2024-01-15", 2.0)]
    m = bt.to_monthly(obs)
    assert m["2024-01"] == 1.0 and m["2024-02"] == 3.0


def test_monthly_yoy_and_mom():
    assert bt.monthly_yoy({"2023-01": 100.0, "2024-01": 110.0})["2024-01"] == 10.0
    assert bt.monthly_mom({"2024-01": 100.0, "2024-02": 110.0})["2024-02"] == 0.1


def test_is_false_high():
    assert bt.is_false_high(1.0, 2.0) is True
    assert bt.is_false_high(1.0, 3.5) is False
    assert bt.is_false_high(-0.5, 2.0) is False
    assert bt.is_false_high(None, 2.0) is False


def test_score_axis_normalization():
    sp = {"X": {"weight": 0.05, "thresholds": [1, 2, 3], "scores": [0, 0, 0, 1.0]}}
    assert abs(bt.score_axis({"X": 9.0}, sp)["score"] - 3.0) < 1e-9
    assert bt.score_axis({}, sp)["score"] is None


def test_summarize_counts():
    rows = [
        {"ym": "2024-01", "old": 1.0, "new": -0.5, "cpi_yoy": 2.0,
         "false_high": True,  "sign_flip": True},
        {"ym": "2024-02", "old": 1.0, "new": 1.0,  "cpi_yoy": 5.0,
         "false_high": False, "sign_flip": False},
    ]
    s = bt.summarize(rows)
    assert s["n"] == 2 and s["false_high_n"] == 1 and s["sign_flip_n"] == 1


# ── ④ 룰화 비침투: 성장 축 불변 + 가중 합 ─────────────────────────────

def test_growth_axis_untouched():
    """인플레 축만 교체 — 성장 축 지표/가중 불변."""
    rules = pa.INDICATOR_SCORE_RULES
    assert rules["CFNAI"]["weight"] == 0.25
    assert rules["INDPRO_YOY"]["axis"] == "growth"
    assert rules["ICSA"]["inverse"] is True


def test_inflation_weights_sum():
    """인플레 기여 가중 합(정규화 전) = 0.85 (확정값). 변경 시 의도 확인용."""
    total = sum(v["weight"] for v in _production_inflation_spec().values())
    assert abs(total - 0.85) < 1e-9

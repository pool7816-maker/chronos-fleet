# ══════════════════════════════════════════════════════════════════════
# tests/test_phase21_inflation_axis_v2.py — Phase 21-④ (정보성+백테)
#
# 검증 골격:
#   ① 핵심 논제: PPIACO 레벨 고착 → 현행 축은 '고인플레', 제안 v2(실현 YoY)는
#      정상권 (그림자 점수 괴리 정량 입증).
#   ② compute_inflation_score_v2 가 market_indicators 에서 v2 지표를 읽어
#      별도 점수를 낸다 (생산 점수 비침투).
#   ③ backtest_inflation_axis 순수 함수(score_axis/yoy/mom/false_high/summarize).
#   ④ drift-guard: 생산 INDICATOR_SCORE_RULES 인플레 항목이 **레벨 그대로**
#      (= 룰화 미적용) + OLD_INFLATION_SPEC 가 생산본과 일치.
#   ⑤ graceful: v2 지표 미수집 시 None / 가용 부분집합으로 산출.
# 모두 외부 API 무관 (temp_db + 순수 계산). pytest -m "not live_api" 대상.
# ══════════════════════════════════════════════════════════════════════

from analyzers import period_analytics as pa
import backtest_inflation_axis as bt


# ── ① 핵심 논제: 레벨 고착 vs 실현 YoY ────────────────────────────────

def test_ppiaco_level_saturates_old_but_v2_realized_is_moderate():
    """현행: PPIACO=292(레벨) → 최고 인플레 점수. 제안 v2: 실현 CPI/PCE 2%대
    → 디스인플레/정상. 동일 거시인데 축이 정반대로 말하는 구조 결함 입증."""
    # 현행 축 (레벨) — PPIACO 만 가용해도 +만점 버킷 고착
    old = bt.score_axis({"PPIACO": 292.0}, bt.OLD_INFLATION_SPEC)
    assert old["score"] is not None and old["score"] > 2.0, \
        f"PPIACO 292 레벨이 고인플레로 고착되지 않음: {old['score']}"

    # 제안 v2 — 실현 인플레가 정상권(2%대)이면 음(-)/완만
    new = bt.score_axis(
        {"CPI_YOY": 2.5, "PCE_YOY": 2.3, "PPIACO_YOY": 1.0},
        pa.INFLATION_AXIS_V2,
    )
    assert new["score"] is not None and new["score"] < 0.0, \
        f"실현 2%대인데 v2 가 인플레 우위로 나옴: {new['score']}"

    # 괴리(현행 - 제안) 가 충분히 커야 '재설계 근거' 성립
    assert old["score"] - new["score"] > 2.0


def test_v2_tracks_high_inflation_when_realized_is_high():
    """역방향: 실현 인플레가 실제로 높으면(2022형) v2 도 인플레 우위(+)."""
    new = bt.score_axis(
        {"CPI_YOY": 7.0, "PCE_YOY": 6.0, "PPIACO_YOY": 12.0,
         "T5YIE": 3.0, "T10YIE": 2.9, "WTI_1M": 0.20},
        pa.INFLATION_AXIS_V2,
    )
    assert new["score"] is not None and new["score"] > 1.5


# ── ② compute_inflation_score_v2 (DB 경로, 생산 비침투) ───────────────

def test_compute_v2_reads_realized_indicators(temp_db):
    """v2 지표를 market_indicators 에 심으면 v2 점수가 산출되고, 2%대 실현
    인플레는 음(-) 방향이어야 한다."""
    temp_db.add_indicator("CPI_YOY", 2.5)
    temp_db.add_indicator("PCE_YOY", 2.3)
    temp_db.add_indicator("PPIACO_YOY", 1.0)

    res = pa.compute_inflation_score_v2()
    assert res["score"] is not None and res["n_used"] == 3
    assert res["score"] < 0.0


def test_production_inflation_still_level_saturated(temp_db):
    """동일 DB 에 PPIACO 레벨만 심으면 **현행** compute_inflation_score 는
    여전히 고인플레(+) — 즉 생산 축은 레벨 그대로(룰화 미적용) 동작."""
    temp_db.add_indicator("PPIACO", 292.0)
    prod = pa.compute_inflation_score()
    assert prod["score"] is not None and prod["score"] > 2.0


def test_v2_graceful_when_no_indicators(temp_db):
    """v2 지표가 하나도 없으면 None / n_used=0 (현행과 동일 degradation)."""
    res = pa.compute_inflation_score_v2()
    assert res["score"] is None and res["n_used"] == 0


def test_v2_partial_subset(temp_db):
    """가용 부분집합만으로도 산출 (CPI_YOY 만 있어도 점수)."""
    temp_db.add_indicator("CPI_YOY", 3.5)   # 3.0≤3.5<4.0 → +0.3
    res = pa.compute_inflation_score_v2()
    assert res["n_used"] == 1
    # 단일 지표 → 정규화 후 +0.3*3.0 = +0.9
    assert abs(res["score"] - 0.9) < 1e-6


# ── ③ 백테 순수 함수 ──────────────────────────────────────────────────

def test_to_monthly_keeps_last_obs_of_month():
    obs = [("2024-02-10", 3.0), ("2024-01-31", 1.0), ("2024-01-15", 2.0)]
    m = bt.to_monthly(obs)
    assert m["2024-01"] == 1.0   # 1/31 이 그 달 마지막
    assert m["2024-02"] == 3.0


def test_monthly_yoy_and_mom():
    yoy = bt.monthly_yoy({"2023-01": 100.0, "2024-01": 110.0})
    assert yoy["2024-01"] == 10.0
    mom = bt.monthly_mom({"2024-01": 100.0, "2024-02": 110.0})
    assert mom["2024-02"] == 0.1


def test_is_false_high():
    assert bt.is_false_high(1.0, 2.0) is True       # 축은 고인플레, 실현 정상
    assert bt.is_false_high(1.0, 3.5) is False      # 실현도 높음 → 정당
    assert bt.is_false_high(-0.5, 2.0) is False     # 축이 디스인플레
    assert bt.is_false_high(None, 2.0) is False


def test_score_axis_normalization():
    """단일 지표 +1.0 → 정규화 후 +3.0 (가중 합과 무관)."""
    sp = {"X": {"weight": 0.05, "thresholds": [1, 2, 3], "scores": [0, 0, 0, 1.0]}}
    assert abs(bt.score_axis({"X": 9.0}, sp)["score"] - 3.0) < 1e-9
    assert bt.score_axis({}, sp)["score"] is None


def test_summarize_counts():
    rows = [
        {"ym": "2024-01", "old": 1.0, "new": -0.5, "cpi_yoy": 2.0,
         "false_high": True,  "sign_flip": True},
        {"ym": "2024-02", "old": 1.0, "new": 1.0,  "cpi_yoy": 5.0,
         "false_high": False, "sign_flip": False},
        {"ym": "2024-03", "old": -0.3, "new": -0.4, "cpi_yoy": 2.1,
         "false_high": False, "sign_flip": False},
    ]
    s = bt.summarize(rows)
    assert s["n"] == 3
    assert s["false_high_n"] == 1
    assert s["sign_flip_n"] == 1


# ── ④ drift-guard: 생산 축 불변 + OLD 스펙 일치 ───────────────────────

def test_production_inflation_axis_unchanged():
    """룰화(21-④)는 아직 미적용 — 생산 인플레 항목이 **레벨** 그대로여야 한다.
    이 가드가 깨지면 누군가 사령관 결정 없이 4분면을 바꾼 것."""
    rules = pa.INDICATOR_SCORE_RULES
    assert rules["PPIACO"]["thresholds"] == [240, 260, 280]   # 레벨 (미전환)
    assert rules["PPIACO"]["weight"] == 0.20
    assert rules["WTI"]["thresholds"] == [60, 80, 100]        # 레벨 (미전환)
    # CPI_YOY/PCE_YOY 는 아직 생산 축에 미편입 (정보성 단계)
    assert "CPI_YOY" not in rules and "PCE_YOY" not in rules


def test_old_spec_matches_production():
    """백테의 OLD_INFLATION_SPEC 가 생산 INDICATOR_SCORE_RULES 인플레 항목과
    정확히 일치 — 백테 '현행' 기준선이 실제 생산본을 반영하도록 강제."""
    expected = {}
    for kw, r in pa.INDICATOR_SCORE_RULES.items():
        axis = r.get("axis")
        if axis == "inflation":
            expected[kw] = {"weight": r["weight"],
                            "thresholds": r["thresholds"], "scores": r["scores"]}
        elif axis == "both":
            expected[kw] = {"weight": r["weight_inflation"],
                            "thresholds": r["thresholds"],
                            "scores": r["scores_inflation"]}
    assert bt.OLD_INFLATION_SPEC == expected


def test_v2_weights_sum_documented():
    """v2 가중 합(정규화 전) = 0.90 (PHASE21 §2-④ 제안값). 변경 시 의도 확인용."""
    total = sum(r["weight"] for r in pa.INFLATION_AXIS_V2.values())
    assert abs(total - 0.90) < 1e-9

# ══════════════════════════════════════════════════════════════════════
# tests/test_inflation_split.py — P29-K3 인플레 실현/기대 분해 핀
#
# 원칙: 인플레 축 v2(Phase 21-④b 백테 확정)는 불변 — 분해는 '표시 전용'.
# 합성 components 로 분해 산식을 핀 고정 + 기존 축 점수 회귀 불변 확인.
# ══════════════════════════════════════════════════════════════════════

import pytest

from analyzers.period_analytics import (
    INDICATOR_SCORE_RULES, decompose_inflation_axis,
)


def _mk(components):
    return {"score": 0.0, "components": components, "n_used": len(components)}


def _c(kw, score, weight):
    return {"keyword": kw, "value": 0.0, "score": score, "weight": weight}


# ── ① subgroup 태그 무결성 ───────────────────────────────────────────

def test_subgroup_tags_integrity():
    """분해 대상 태그가 설계대로 존재 + 점수 계산 키와 무충돌."""
    realized = {k for k, r in INDICATOR_SCORE_RULES.items()
                if r.get("subgroup") == "realized"}
    expected = {k for k, r in INDICATOR_SCORE_RULES.items()
                if r.get("subgroup") == "expected"}
    assert realized == {"CPI_YOY", "PCE_YOY", "PPIACO_YOY"}
    assert expected == {"T5YIE", "T10YIE"}
    # WTI_1M/DFII10/ATLANTA_WAGE 는 의도적 미태그 (분해 제외 명시)
    for kw in ("WTI_1M", "DFII10", "ATLANTA_WAGE"):
        assert "subgroup" not in INDICATOR_SCORE_RULES[kw]


def test_axis_weights_unchanged():
    """Phase 21-④b 백테 확정 가중 회귀 불변 (K3 는 태그만 추가)."""
    w = {k: r["weight"] for k, r in INDICATOR_SCORE_RULES.items()
         if r.get("axis") == "inflation"}
    assert w == {"CPI_YOY": 0.20, "PCE_YOY": 0.10, "T5YIE": 0.15,
                 "T10YIE": 0.10, "PPIACO_YOY": 0.10, "WTI_1M": 0.05,
                 "DFII10": 0.05}


# ── ② 분해 산식 (합성 components) ────────────────────────────────────

def test_split_realized_hot_expected_cold():
    """코요리 Q2 시나리오: 실현 hot(+1) vs 기대 cold(-0.3) → 분열."""
    res = decompose_inflation_axis(_mk([
        _c("CPI_YOY", +1.0, 0.20), _c("PCE_YOY", +1.0, 0.10),
        _c("PPIACO_YOY", +1.0, 0.10),
        _c("T5YIE", -0.3, 0.15), _c("T10YIE", -0.3, 0.10),
        _c("WTI_1M", +1.0, 0.05),          # 미태그 — 분해 무영향
    ]))
    assert res["realized"] == pytest.approx(+1.0)
    assert res["expected"] == pytest.approx(-0.3)
    assert res["divergence"] == pytest.approx(+1.3)
    assert res["split"] is True and res["label"] == "실현 hot · 기대 cold"


def test_aligned_no_split():
    res = decompose_inflation_axis(_mk([
        _c("CPI_YOY", +0.3, 0.20), _c("T10YIE", +0.3, 0.10),
    ]))
    assert res["split"] is False and res["label"] is None
    assert res["divergence"] == pytest.approx(0.0)


def test_reverse_split_label():
    res = decompose_inflation_axis(_mk([
        _c("CPI_YOY", -1.0, 0.20), _c("T5YIE", +0.3, 0.15),
    ]))
    assert res["split"] is True and res["label"] == "기대 hot · 실현 cold"


def test_missing_subgroup_fail_open():
    """어느 한쪽 서브그룹 지표 전멸 → None (캡션 생략 — fail-open)."""
    assert decompose_inflation_axis(_mk([_c("CPI_YOY", 1.0, 0.20)])) is None
    assert decompose_inflation_axis(_mk([])) is None
    assert decompose_inflation_axis(None) is None


def test_weight_renormalization():
    """결측 지표 시 서브그룹 내 가중 재정규화 (편향 없음)."""
    res = decompose_inflation_axis(_mk([
        _c("CPI_YOY", +1.0, 0.20),          # PCE/PPIACO 결측
        _c("T5YIE", -1.0, 0.15), _c("T10YIE", +1.0, 0.10),
    ]))
    assert res["realized"] == pytest.approx(+1.0)
    # (-1.0*0.15 + 1.0*0.10) / 0.25 = -0.2
    assert res["expected"] == pytest.approx(-0.2)

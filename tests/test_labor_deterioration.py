# ══════════════════════════════════════════════════════════════════════
# tests/test_labor_deterioration.py — Phase 22-B (정보성)
# 노동 4종 현재값 → '노동시장 악화' 복합 카운트 (룰 미연결). 순수 함수.
# ══════════════════════════════════════════════════════════════════════

from analyzers.cycle_phase import judge_labor_deterioration as jld


def test_all_healthy_zero_score():
    """현재 화면값(NFP+188/UR4.3/JOLTS7618/CC1.795M) → 악화 조건 0 → 양호."""
    r = jld({"NFP_3M_CHG": 188, "UNRATE": 4.3,
             "JOLTS_OPENINGS": 7618, "CONT_CLAIMS": 1_795_000})
    assert r["score"] == 0 and r["checked"] == 4 and r["tier"] == "양호"


def test_two_conditions_warn():
    """JOLTS<7000 + 연속청구≥1.9M → 2조건 → 🟡 주의."""
    r = jld({"NFP_3M_CHG": 150, "UNRATE": 4.2,
             "JOLTS_OPENINGS": 6800, "CONT_CLAIMS": 1_950_000})
    assert r["score"] == 2 and r["tier"] == "주의"


def test_three_conditions_alert():
    """고용<100 + 실업률≥4.5 + JOLTS<7000 → 3조건 → 🔴 악화."""
    r = jld({"NFP_3M_CHG": 40, "UNRATE": 4.6,
             "JOLTS_OPENINGS": 6500, "CONT_CLAIMS": 1_800_000})
    assert r["score"] == 3 and r["tier"] == "악화"


def test_nfp_negative_triggers():
    """고용 3M 음수(감소)는 악화 조건."""
    r = jld({"NFP_3M_CHG": -20})
    assert r["score"] == 1 and r["checked"] == 1
    assert "고용 3M" in r["triggers"][0]


def test_missing_keys_only_checked_counted():
    """없는 지표는 점검 제외 — checked 가 가용분만 반영."""
    r = jld({"UNRATE": 4.7})
    assert r["checked"] == 1 and r["score"] == 1
    # 1조건만 가용 → warn_count(2) 미만 → 양호 (과대경보 방지)
    assert r["tier"] == "양호"


def test_empty_values():
    r = jld({})
    assert r["checked"] == 0 and r["score"] == 0 and r["tier"] == "양호"

# ══════════════════════════════════════════════════════════════════════
# tests/test_secular_bear.py — P24 S9 하니스 시뮬레이터 코어 (hermetic)
#
# 합성 경로로 상태기계 검증 — 실제 2000~02 실행은 사령관 PC (live_api).
# 핵심 핀: config 파생(하드코딩 금지) / QLD 드래그 / 왕복 계수 /
# 모래시계 -30% 오버라이드 / 최후 탄창 격리·해제.
# ══════════════════════════════════════════════════════════════════════

import pytest

import config
from backtest_secular_bear import SimParams, simulate


def _series(*segments):
    """[(일수, 시작, 끝)] 선형 세그먼트 연결 → 가격 배열."""
    out = []
    for days, a, b in segments:
        for i in range(days):
            out.append(a + (b - a) * i / max(days - 1, 1))
    return out


def _run(qqq, vix=None, hy=3.0, sahm=0.1, params=None):
    n = len(qqq)
    dates = [f"2000-{(i // 21) % 12 + 1:02d}-{i % 21 + 1:02d}" for i in range(n)]
    vix = vix if vix is not None else [15.0] * n
    return simulate(dates, qqq, vix, [hy] * n, [sahm] * n, [5.0] * n,
                    params=params)


# ── ① config 파생 (하드코딩 금지 계약) ──────────────────────────────

def test_params_derived_from_config():
    p = SimParams()
    assert p.mdd_l1 == config.MDD_LEVELS["level1"]
    assert p.mdd_l3 == config.MDD_LEVELS["level3"]
    assert p.cut_t1 == config.CUTLOSS_THRESHOLDS["peacetime"]["tier1"]
    assert p.hg_days == config.HOURGLASS["trigger"]["sma200_months"] * 21
    assert p.hg_override == config.HOURGLASS["emergency_release_mdd"]
    assert p.refire_vix == config.REFIRING_RULE["second_trigger"]["vix_max"]
    assert p.vix_crush == config.VIX_CRUSH_THRESHOLD


# ── ② 평시 경로 — 룰 무발동이면 정적 대조군과 동일 ──────────────────

def test_flat_market_equals_static():
    res = _run([100.0] * 300)
    assert res.round_trips == 0 and res.deployments == 0
    assert res.final_total == pytest.approx(res.static_total, rel=1e-9)


# ── ③ 왕복 분쇄기 계수 — 베어 랠리 투하→컷로스 반복 ─────────────────

def _whipsaw_path():
    """평탄 → -40% 폭락 → 랠리(60일선 돌파) → 재폭락 → 재랠리 → 재폭락."""
    return _series(
        (260, 100, 100),      # SMA 형성
        (40, 100, 60),        # 폭락 -40% (stage 1/2/3 실탄)
        (60, 60, 92),         # 베어 랠리 1 (20/60일선 돌파 → 투하)
        (50, 92, 55),         # 재폭락 (컷로스)
        (60, 55, 85),         # 베어 랠리 2 (재격발 60일선)
        (50, 85, 45),         # 재폭락 (컷로스)
    )


def _whipsaw_vix(n_total):
    """폭락 구간 VIX 35 / 랠리 구간 22 (격발 허용)."""
    v = [15.0] * 260 + [35.0] * 40 + [22.0] * 60 + [35.0] * 50 \
        + [22.0] * 60 + [35.0] * 50
    return v[:n_total]


def test_round_trip_meat_grinder():
    qqq = _whipsaw_path()
    res = _run(qqq, vix=_whipsaw_vix(len(qqq)))
    assert res.deployments >= 2                      # 랠리마다 투하
    assert res.cutloss_events >= 2                   # 재폭락마다 컷로스
    assert res.round_trips >= 2                      # 왕복 분쇄기 계수
    kinds = [e[1] for e in res.events]
    assert "STAGE1_SELL" in kinds and "STAGE3_SELL" in kinds
    assert kinds.index("MAIN1") < kinds.index("CUTLOSS_T1")


# ── ④ 모래시계 + -30% 오버라이드 상호작용 ───────────────────────────

def test_hourglass_then_override():
    qqq = _series(
        (250, 100, 100),
        (20, 100, 72),        # -28% (stage 1/2 — 모래시계 mdd 조건)
        (150, 72, 74),        # 200일선 아래 7개월 체류 → 모래시계 ON
        (20, 74, 65),         # -35% → 오버라이드 (모래시계 강제 해제)
        (60, 65, 80),         # 랠리 → 이제야 투하 허용
    )
    n = len(qqq)
    # 체류 구간 VIX 32 (>30) — 기어 차단 → 모래시계 전 투하 없음 보장
    vix = [15.0] * 250 + [35.0] * 20 + [32.0] * 150 + [35.0] * 20 + [22.0] * 60
    res = _run(qqq, vix=vix[:n])
    assert res.hourglass_days > 0
    assert res.override_fired                        # -30% 강제 해제 실증
    kinds = [e[1] for e in res.events]
    assert kinds.count("HOURGLASS_ON") == 1          # 플래핑 없음
    assert kinds.count("HG_OVERRIDE_-30") == 1
    assert "MAIN1" in kinds                          # 투하는 오버라이드 이후만
    assert kinds.index("HG_OVERRIDE_-30") < kinds.index("MAIN1")


# ── ⑤ 최후 탄창 — 격리 + 해제 조건 ──────────────────────────────────

def test_reserve_withheld_without_recovery():
    """회복 없는 경로 — 탄창은 끝까지 격리 (RESERVE_RELEASE 없음)."""
    qqq = _series((260, 100, 100), (40, 100, 60), (100, 60, 62))
    p = SimParams(reserve_frac=0.3, reserve_release="sma60_120_both")
    res = _run(qqq, vix=([15.0] * 260 + [35.0] * 140)[:len(qqq)], params=p)
    kinds = [e[1] for e in res.events]
    assert "RESERVE_RELEASE" not in kinds


def test_reserve_released_on_recovery():
    """60+120일선 동시 회복 → 해제 이벤트."""
    qqq = _whipsaw_path() + _series((160, 45, 120))   # 강한 회복
    p = SimParams(reserve_frac=0.3, reserve_release="sma60_120_both")
    vix = _whipsaw_vix(len(_whipsaw_path())) + [18.0] * 160
    res = _run(qqq, vix=vix[:len(qqq)], params=p)
    kinds = [e[1] for e in res.events]
    assert "RESERVE_RELEASE" in kinds


def test_reserve_variant_reduces_roundtrip_exposure():
    """얕은 베어 랠리(60/120일선 미회복)에 투하 후 재폭락하는 경로 —
    R30% 격리가 왕복 손실을 줄여 base 보다 최종 자산이 커야 한다."""
    qqq = _series(
        (260, 100, 100),
        (40, 100, 60),        # 폭락 (실탄 + 탄창 격리)
        (30, 60, 70),         # 얕은 랠리 — 20일선만 돌파 (MAIN1 투하)
        (40, 70, 45),         # 재폭락 (투하분 -2x 왕복)
        (30, 45, 52),         # 얕은 랠리 2 (60일선 미달 — 재격발 불가)
        (40, 52, 40),         # 최종 폭락
    )
    n = len(qqq)
    vix = ([15.0] * 260 + [35.0] * 40 + [22.0] * 30 + [35.0] * 40
           + [22.0] * 30 + [35.0] * 40)[:n]
    base = _run(qqq, vix=vix)
    guarded = _run(qqq, vix=vix,
                   params=SimParams(reserve_frac=0.3,
                                    reserve_release="sma60_120_both"))
    kinds = [e[1] for e in guarded.events]
    assert "MAIN1" in [e[1] for e in base.events]     # base 는 실제로 투하
    assert "RESERVE_RELEASE" not in kinds             # 회복 없음 → 격리 유지
    assert guarded.final_total > base.final_total     # 분쇄기 노출 감소


# ── ⑥ QLD 합성 드래그 핀 ────────────────────────────────────────────

def test_qld_synthetic_drag():
    """QQQ +1% 하루 → QLD +2% − drag (ER 0.95% + FFR 5% + 스프레드 0.6%).

    2일 경로 — 월경계·SMA 무관 순수 드래그 핀 (day 0 드래그 미적용 포함).
    """
    res = _run([100.0, 101.0])
    drag = (0.0095 + 0.05 + 0.006) / 252
    expected_qld = 20.0 * (1 + 2 * 0.01 - drag)
    # SimResult 는 소수 2자리 반올림 저장 → 반올림 허용오차
    assert res.static_total == pytest.approx(80.0 + expected_qld, abs=0.005)
    assert res.final_total == pytest.approx(res.static_total, abs=0.005)

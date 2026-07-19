# ══════════════════════════════════════════════════════════════════════
# tests/test_volume_confirm.py — PHASE30-T2 거래량 확인 핀 (정보성)
#
# 핵심 계약: robust z 는 기준선의 소수 스파이크(옵션 만기·리밸런싱 데이)에
# 불변 / 표본 부족·동결(MAD=0) 시 None (죽은 데이터에 z 금지) / RV20 은
# 로그수익률 ddof=1 연율화. 격발 무연결 — 순수 함수만 검증.
# ══════════════════════════════════════════════════════════════════════

import math

from analyzers.volume_confirm import (
    log_volume_robust_z,
    realized_vol_20d_pct,
    volume_z_verdict,
)


def _baseline(n=60):
    """MAD>0 + 안정 중앙값 기준선 (0.94~1.06M 5단 순환).

    ⚠️ 두 값짜리 이봉(0.9M/1.1M) 기준선은 중앙값이 두 군집 사이 칼끝에
    놓여 소수 치환만으로 군집을 점프한다(실거래량 분포에 없는 병리) —
    연속형 순환으로 중앙값을 1.0M 에 안정시킨다.
    """
    steps = [0.94, 0.97, 1.00, 1.03, 1.06]
    return [1_000_000 * steps[i % 5] for i in range(n)]


def test_surge_positive_z():
    """당일 거래량 3배 → 큰 양의 z (확인 동반 방향)."""
    z = log_volume_robust_z(_baseline() + [3_000_000])
    assert z is not None and z > 1.0


def test_robust_to_baseline_spikes():
    """기준선에 만기일 스파이크 3개 섞여도 보통 거래량의 z 는 ~0 유지.

    평균/표준편차 기반이면 스파이크가 기준선을 끌어올려 왜곡되지만,
    중앙값/MAD 는 소수 스파이크에 불변 — robust 선택의 존재 이유 핀.
    """
    base = _baseline()
    spiked = list(base)
    spiked[10] = spiked[25] = spiked[40] = 8_000_000   # 쿼드러플 위칭류
    z_clean = log_volume_robust_z(base + [1_000_000])
    z_spiked = log_volume_robust_z(spiked + [1_000_000])
    assert z_clean is not None and z_spiked is not None
    assert abs(z_spiked - z_clean) < 0.3
    assert abs(z_spiked) < 1.0


def test_insufficient_obs_none():
    assert log_volume_robust_z(_baseline(20) + [2_000_000]) is None


def test_frozen_series_mad_zero_none():
    """전 기준선 동일값(동결 시계열) → MAD=0 → None (가짜 z 금지)."""
    assert log_volume_robust_z([1_000_000] * 60 + [1_500_000]) is None


def test_bad_inputs_none():
    assert log_volume_robust_z(None) is None
    assert log_volume_robust_z([]) is None
    assert log_volume_robust_z(_baseline() + [0]) is None      # 당일 0
    assert log_volume_robust_z(_baseline() + [None]) is None   # 당일 결측


def test_rv20_known_value():
    """±1% 로그수익률 교대 20개 → 해석적 기대값과 일치 (ddof=1 연율화)."""
    closes = [100.0]
    for i in range(20):
        closes.append(closes[-1] * math.exp(0.01 if i % 2 == 0 else -0.01))
    rets = [0.01 if i % 2 == 0 else -0.01 for i in range(20)]
    mean = sum(rets) / 20
    var = sum((r - mean) ** 2 for r in rets) / 19
    expected = round(math.sqrt(var) * math.sqrt(252) * 100, 2)
    assert realized_vol_20d_pct(closes) == expected


def test_rv20_insufficient_none():
    assert realized_vol_20d_pct([100.0] * 15) is None
    assert realized_vol_20d_pct(None) is None


def test_verdict_tiers():
    assert volume_z_verdict(1.5)[0] == "🟢"
    assert volume_z_verdict(0.0)[0] == "⚪"
    assert volume_z_verdict(-1.0)[0] == "🟡"
    assert volume_z_verdict(None) is None
    # 경계값 — config 임계 그대로 (confirm 1.0 / hollow -0.5)
    assert volume_z_verdict(1.0)[0] == "🟢"
    assert volume_z_verdict(-0.5)[0] == "🟡"

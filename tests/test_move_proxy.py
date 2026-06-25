# ══════════════════════════════════════════════════════════════════════
# tests/test_move_proxy.py — M2 MOVE 프록시 순수 계산부 (헤르메틱)
#
# 실현변동성(연율 bp) / OLS 보정 / 임계 추종도. yfinance 무관.
# ══════════════════════════════════════════════════════════════════════

import math

from backtest_move_proxy import realized_vol_bp, ols, threshold_agreement


def test_realized_vol_zero_when_flat():
    # 금리 불변 → 일간 변화 0 → 실현변동성 0 (길이 = yields−window)
    out = realized_vol_bp([4.0] * 30, window=21)
    assert len(out) == 9 and all(v == 0.0 for v in out)


def test_realized_vol_known():
    # 매일 +0.02%(2bp)씩 단조 → 변화가 일정(2bp) → stdev 0 → vol 0
    ys = [4.0 + 0.02 * i for i in range(30)]
    out = realized_vol_bp(ys, window=21)
    assert out and all(abs(v) < 1e-9 for v in out)   # 일정 증분 → 변동성 0


def test_realized_vol_scale_bp():
    # 교대로 +4bp/-4bp → |일간변화| 0.04%, stdev≈4bp, 연율 ≈ 4·√252 ≈ 63.5bp
    ys = []
    v = 4.0
    for i in range(30):
        ys.append(v)
        v += 0.04 if i % 2 == 0 else -0.04
    out = realized_vol_bp(ys, window=21)
    assert out
    assert 55 < out[-1] < 72                    # ≈ 4bp × √252


def test_realized_vol_alignment_length():
    ys = list(range(40))   # 임의
    out = realized_vol_bp([float(y) for y in ys], window=21)
    assert len(out) == len(ys) - 21             # yields[window:] 정렬


def test_ols_perfect_line():
    x = [1, 2, 3, 4, 5]
    y = [2 + 3 * xi for xi in x]                # y = 2 + 3x
    cal = ols(x, y)
    assert cal["a"] == 2.0 and cal["b"] == 3.0 and cal["r2"] == 1.0


def test_ols_insufficient_or_flat():
    assert ols([1], [1]) is None                # n<2
    assert ols([5, 5, 5], [1, 2, 3]) is None    # x 분산 0


def test_threshold_agreement():
    move =      [100, 120, 140, 90, 116]
    proxy_cal = [ 95, 118, 100, 88, 130]
    a = threshold_agreement(move, proxy_cal, 115)
    # MOVE≥115: 120,140,116 → 3일. 프록시도≥115: 118(✓),100(✗),130(✓) → 동시 2
    assert a["move_days"] == 3
    assert a["both"] == 2
    assert a["false_neg"] == 1                  # 140 인데 프록시 100
    assert a["hit_rate"] == round(2 / 3, 3)
    # 프록시 거짓양성: move<115 인데 proxy≥115 — 없음(100→95, 90→88)
    assert a["false_pos"] == 0

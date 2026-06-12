# ══════════════════════════════════════════════════════════════════════
# tests/test_icsa_recovery.py — Phase 18-④b 회복 신호 순수 계산
# 네트워크 무관 (합성 시계열 주입).
# ══════════════════════════════════════════════════════════════════════

from backtest_icsa_recovery import (
    compute_recovery_signal, extract_episodes, summarize,
    forward_return, mdd_at,
)


def _closes():
    """QQQ 류 합성 종가 — 2020-01-01부터 300 거래일."""
    import pandas as pd
    idx = pd.bdate_range("2020-01-01", periods=300)
    return pd.Series([100.0 + i * 0.1 for i in range(300)], index=idx)


def test_forward_return_before_inception_is_none():
    """상장 전 날짜 → None (첫 거래일 오매핑 방지 — 1968~1997 표 버그 수정)."""
    assert forward_return(_closes(), "1980-01-01", 60) is None


def test_forward_return_basic():
    c = _closes()
    out = forward_return(c, "2020-01-01", 60)
    assert out == round((float(c.iloc[60]) / float(c.iloc[0]) - 1) * 100, 2)


def test_mdd_at_deep_drawdown():
    """고점 후 -20% 시점의 MDD 계산."""
    import pandas as pd
    idx = pd.bdate_range("2020-01-01", periods=100)
    vals = [100.0] * 50 + [80.0] * 50          # -20% 하락 유지
    c = pd.Series(vals, index=idx)
    mdd = mdd_at(c, idx[70].strftime("%Y-%m-%d"))
    assert mdd == -20.0


def _weekly(values, start_year=2024):
    """주간 시계열 합성 — 7일 간격 ISO 날짜."""
    from datetime import date, timedelta
    d0 = date(start_year, 1, 5)
    return [((d0 + timedelta(weeks=i)).isoformat(), float(v))
            for i, v in enumerate(values)]


def test_signal_needs_full_window():
    """52주 윈도우 미충족 구간은 출력 제외."""
    sig = compute_recovery_signal(_weekly([200_000] * 60))
    assert len(sig) == 60 - 52 + 1


def test_signal_activates_after_20pct_drop():
    """스파이크 400K → 회복 310K(고점比 -22.5%) 시 ON, 330K(-17.5%)는 OFF."""
    base = [400_000] * 52
    sig_off = compute_recovery_signal(_weekly(base + [330_000] * 4))
    assert sig_off[-1][3] is False          # MA4 330K > 320K(=400K×0.8)
    sig_on = compute_recovery_signal(_weekly(base + [310_000] * 4))
    assert sig_on[-1][3] is True            # MA4 310K ≤ 320K


def test_signal_deactivates_when_peak_rolls_off():
    """스파이크가 52주 윈도우를 벗어나면 고점이 낮아져 신호 해제."""
    series = [400_000] * 10 + [250_000] * 60    # 10주 스파이크 후 60주 안정
    sig = compute_recovery_signal(_weekly(series))
    # 스파이크가 윈도우 안 (sig[5] = 시계열 idx 56): MA 250K ≤ 400K×0.8 → ON
    assert sig[5][3] is True
    # 스파이크 이탈 후: 고점 250K → 250K > 200K(=250K×0.8) → OFF
    assert sig[-1][3] is False


def test_signal_blocked_at_spike_onset():
    """⚠️ 핵심 가드: 스파이크 '진입' 시점(MA 상승 중)엔 미격발.

    고점은 즉시 갱신되지만 MA4 가 지연돼 '고점比 -20%'가 충족되는
    구간 — MA 비상승 가드 없으면 악화 국면에서 회복 오격발."""
    series = [300_000] * 52 + [500_000] * 2     # 스파이크 진입 직후
    sig = compute_recovery_signal(_weekly(series))
    # idx 52: MA4 350K ≤ 500K×0.8=400K 지만 MA 상승 중 → 차단
    assert sig[-2][3] is False
    assert sig[-1][3] is False


def test_extract_episodes():
    series = ([300_000] * 52        # 안정
              + [500_000] * 8       # 스파이크 (OFF — MA 상승)
              + [350_000] * 10      # 회복 (ON — 500K×0.8=400K 이하)
              + [450_000] * 5       # 재악화 (OFF)
              + [340_000] * 6)      # 재회복 (ON)
    sig = compute_recovery_signal(_weekly(series))
    eps = extract_episodes(sig)
    assert len(eps) == 2
    assert eps[0]["end"] is not None        # 첫 에피소드는 종료됨
    assert eps[1]["end"] is None            # 두 번째는 진행 중


def test_summarize():
    rows = [{"fwd60": 5.0}, {"fwd60": -2.0}, {"fwd60": 3.0}, {"fwd60": None}]
    s = summarize(rows, "fwd60")
    assert s["n"] == 3
    assert s["win_rate"] == round(2 / 3 * 100, 1)
    assert s["median"] == 3.0


def test_summarize_empty():
    assert summarize([], "fwd60") == {"n": 0}

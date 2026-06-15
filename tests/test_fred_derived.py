# ══════════════════════════════════════════════════════════════════════
# tests/test_fred_derived.py — Phase 18-⓪/② derived 순수 계산 헬퍼
# 네트워크 무관 (관측 리스트 직접 주입) — live_api 마커 불필요.
# ══════════════════════════════════════════════════════════════════════

from collectors.fred import (
    yoy_series, monthly_delta_series, rolling_mean_series,
)


def _monthly_obs(values_newest_first, start="2026-06-01"):
    """월간 관측 리스트 생성 — values[0]=최신. FRED 월초 관측일 형식."""
    from datetime import date
    y, m = int(start[:4]), int(start[5:7])
    out = []
    for v in values_newest_first:
        out.append((date(y, m, 1).isoformat(), float(v)))
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return out


# ── yoy_series ──────────────────────────────────────────────────────────

def test_yoy_series_basic():
    """13개 월간 관측 → 최신 1개 시점의 YoY."""
    obs = _monthly_obs([110] + [100] * 12)   # 최신 110, 12개월 전 100
    out = yoy_series(obs)
    assert len(out) == 1
    assert out[0] == ("2026-06-01", 10.0)


def test_yoy_series_multiple_points():
    """26개 관측 → 14개 시점 YoY (시계열 백필용)."""
    obs = _monthly_obs(list(range(126, 100, -1)))   # 126, 125, ..., 101
    out = yoy_series(obs)
    assert len(out) == 26 - 12
    # 최신: 126 vs 114 → +10.53%
    assert out[0][1] == round((126 / 114 - 1) * 100, 2)


def test_yoy_series_gap_skipped():
    """관측 결측으로 12칸 이전이 1년과 동떨어지면 해당 시점 건너뜀."""
    obs = _monthly_obs([110] + [100] * 12)
    # 12개월 전 관측 날짜를 3년 전으로 조작 (갭 시뮬레이션)
    obs[12] = ("2023-06-01", 100.0)
    assert yoy_series(obs) == []


def test_yoy_series_zero_base():
    obs = _monthly_obs([110] + [100] * 11 + [0])
    assert yoy_series(obs) == []


def test_yoy_series_insufficient():
    assert yoy_series(_monthly_obs([100] * 5)) == []


# ── monthly_delta_series + rolling_mean_series (NFP 3M 평균증분) ────────

def test_monthly_delta_series():
    """NFP 누적 레벨 → 월증분."""
    obs = _monthly_obs([159_500, 159_400, 159_150, 159_100])
    out = monthly_delta_series(obs)
    assert [v for _, v in out] == [100.0, 250.0, 50.0]
    assert out[0][0] == "2026-06-01"


def test_rolling_mean_series_3m():
    deltas = [("2026-06-01", 100.0), ("2026-05-01", 250.0),
              ("2026-04-01", 50.0), ("2026-03-01", -90.0)]
    out = rolling_mean_series(deltas, window=3)
    assert out[0] == ("2026-06-01", round((100 + 250 + 50) / 3, 1))
    assert out[1] == ("2026-05-01", round((250 + 50 - 90) / 3, 1))


def test_rolling_mean_insufficient():
    assert rolling_mean_series([("2026-06-01", 1.0)], window=3) == []


# ── Phase 21: 실현 인플레 YoY 파생 (CPI/PCE 지수 → YoY) ─────────────────

def test_cpi_index_to_yoy():
    """CPI 지수 13개월 → YoY %. 315 vs 12개월 전 300 → +5.00%."""
    obs = _monthly_obs([315.0] + [300.0] * 12)
    out = yoy_series(obs)
    assert len(out) == 1 and out[0] == ("2026-06-01", 5.0)


def test_core_cpi_disinflation_negative_accel():
    """근원 CPI 감속: 최신 YoY < 직전 YoY (디스인플레 추세 포착)."""
    # 26개월 지수: 완만 가속하다 최근 둔화
    idx = [float(300 + i) for i in range(26)]          # 선형 → YoY 일정
    obs = _monthly_obs(list(reversed(idx)))             # 최신순
    out = yoy_series(obs)
    assert len(out) == 26 - 12
    # 선형 증가는 YoY 가 점차 하락 (분모 커짐) → 최신이 가장 낮아야
    assert out[0][1] < out[-1][1]

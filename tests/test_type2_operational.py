# ══════════════════════════════════════════════════════════════════════
# tests/test_type2_operational.py — P4 운영 라벨 백테 순수 헬퍼 (헤르메틱)
#
# asof(발표지연 룩업) / daily_forward_mdd(일간 경로 최저) / month_change / evaluate.
# ══════════════════════════════════════════════════════════════════════

from backtest_type2_operational import (
    asof, daily_forward_mdd, month_change_pct, evaluate,
)


def test_asof_point_in_time():
    s = [("2025-01-01", 10.0), ("2025-04-01", 12.0), ("2025-07-01", 14.0)]
    # 2025-06-01 시점 → 04-01 값(12). 07-01 은 미래라 제외
    assert asof(s, "2025-06-01") == 12.0
    # lag 150일: 2025-08-01 − 150d ≈ 2025-03-04 → 01-01 값(10)
    assert asof(s, "2025-08-01", lag_days=150) == 10.0
    # 모두 미래 → None
    assert asof(s, "2024-01-01") is None


def test_daily_forward_mdd_path_low():
    dates = ["2026-01-02", "2026-01-03", "2026-01-04", "2026-01-05"]
    px = {"2026-01-02": 100, "2026-01-03": 95, "2026-01-04": 80, "2026-01-05": 90}
    # 앵커 01-02, 향후 3거래일 최저 80 → -20%
    assert daily_forward_mdd(dates, px, "2026-01-02", 3) == -20.0
    # 끝 날짜 → 향후 없음 → None
    assert daily_forward_mdd(dates, px, "2026-01-05", 3) is None


def test_month_change_pct():
    m = [("2026-01", 100), ("2026-02", 110), ("2026-03", 121), ("2026-04", 133.1)]
    assert month_change_pct(m, 3, 3) == round((133.1 / 100 - 1) * 100, 2)
    assert month_change_pct(m, 1, 5) is None        # 범위 밖


def test_evaluate_daily():
    rows = [("없음", -3.0), ("없음", 2.0), ("경계", -12.0), ("경계", -5.0), ("관찰", -1.0)]
    out = evaluate(rows)
    assert out["base_n"] == 5
    assert out["base_rate"] == round(1 / 5, 3)      # -12 ≤ -10
    s = out["signals"]["경계"]
    assert s["n"] == 2 and s["events"] == 1 and s["event_rate"] == 0.5
    assert s["lift"] == round(0.5 / (1 / 5), 2)

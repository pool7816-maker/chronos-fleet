from datetime import date

import pandas as pd

from analyzers.performance import long_period_start, slice_period


def test_long_period_presets_clamp_to_ledger_coverage():
    start, end = date(2025, 10, 1), date(2026, 8, 1)
    assert long_period_start("전략 시작", start, end) == date(2025, 11, 1)
    assert long_period_start("올해", start, end) == date(2026, 1, 1)
    assert long_period_start("전체 원장", start, end) == start


def test_ytd_uses_last_observation_year_not_wall_clock():
    frame = pd.DataFrame({"fleet": [0.1, 0.2, 0.3]}, index=pd.to_datetime([
        "2025-12-31", "2026-01-02", "2026-02-01"
    ]))
    out = slice_period(frame, "올해")
    assert list(out.index) == list(pd.to_datetime(["2026-01-02", "2026-02-01"]))

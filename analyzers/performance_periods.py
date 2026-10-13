"""달력 기준 성과 기간 계약. 자료 부족을 요청 기간 축소로 숨기지 않는다."""

from __future__ import annotations

from datetime import date

import pandas as pd


DEFAULT_PERIOD = "RECENT_1Y"
PERIOD_OPTIONS = (
    ("RECENT_1Y", "최근 1년"),
    ("RECENT_6M", "최근 6개월"),
    ("RECENT_1M", "최근 1개월"),
    ("CUSTOM", "임의 기간"),
    ("YEAR", "연도별"),
    ("ALL", "전체 자료"),
)
PERIOD_LABELS = dict(PERIOD_OPTIONS)


def performance_years(coverage_start: date, anchor: date) -> list[int]:
    """2027년 등 새 연도는 기준일이 해당 연도에 도달하면 자동 제공한다."""
    return list(range(anchor.year, min(coverage_start.year, anchor.year) - 1, -1))


def resolve_period(
    code: str,
    *,
    anchor: date,
    coverage_start: date,
    year: int | None = None,
    custom_start: date | None = None,
    custom_end: date | None = None,
) -> tuple[date, date]:
    end = anchor
    months = {"RECENT_1Y": 12, "RECENT_6M": 6, "RECENT_1M": 1}
    if code in months:
        start = (pd.Timestamp(anchor) - pd.DateOffset(months=months[code])).date()
    elif code == "YEAR":
        if year is None or year > anchor.year:
            raise ValueError("미래 연도는 선택할 수 없습니다.")
        start, end = date(year, 1, 1), min(date(year, 12, 31), anchor)
    elif code == "CUSTOM":
        if custom_start is None or custom_end is None:
            raise ValueError("시작일과 종료일을 모두 선택하세요.")
        start, end = custom_start, custom_end
    elif code == "ALL":
        start = coverage_start
    else:
        raise ValueError(f"알 수 없는 성과 기간: {code}")
    if start > end:
        raise ValueError("시작일은 종료일보다 늦을 수 없습니다.")
    if end > anchor:
        raise ValueError("종료일은 기준일보다 늦을 수 없습니다.")
    return start, end


def slice_date_range(frame, start: date, end: date):
    """양끝 날짜를 포함하며 종료일 이후 자료·거래를 소비하지 않는다."""
    if start > end:
        raise ValueError("invalid performance date range")
    index = pd.to_datetime(frame.index).tz_localize(None).normalize()
    return frame.loc[(index >= pd.Timestamp(start)) & (index <= pd.Timestamp(end))]


def common_curve_window(curves: dict[str, pd.Series]) -> pd.DataFrame:
    """선택한 모든 대상이 있는 같은 날짜에서만 비교한다. 누락 대상은 탈락시키지 않는다."""
    if not curves or any(curve is None or curve.empty for curve in curves.values()):
        return pd.DataFrame()
    return pd.concat(curves, axis=1, join="inner").dropna().sort_index()

"""거래원장·스냅샷이 공유하는 구조화 성과 기간 선택기."""

from datetime import date

import streamlit as st

from analyzers.performance_periods import (
    DEFAULT_PERIOD, PERIOD_LABELS, PERIOD_OPTIONS, performance_years, resolve_period,
)


def render_performance_period(*, key: str, coverage_start: date, anchor: date):
    codes = [code for code, _ in PERIOD_OPTIONS]
    code = st.segmented_control(
        "성과 기간", options=codes, default=DEFAULT_PERIOD,
        format_func=PERIOD_LABELS.__getitem__, key=f"{key}_period_v2",
    ) or DEFAULT_PERIOD
    year = None
    custom_start = custom_end = None
    if code == "YEAR":
        year = st.selectbox(
            "조회 연도", options=performance_years(coverage_start, anchor),
            format_func=lambda value: f"{value}년", key=f"{key}_year",
        )
    if code == "CUSTOM":
        initial_start, _ = resolve_period(
            DEFAULT_PERIOD, anchor=anchor, coverage_start=coverage_start,
        )
        left, right = st.columns(2)
        custom_start = left.date_input(
            "시작일", value=initial_start, max_value=anchor,
            key=f"{key}_custom_start",
        )
        custom_end = right.date_input(
            "종료일", value=anchor, max_value=anchor, key=f"{key}_custom_end",
        )
    try:
        start, end = resolve_period(
            code, anchor=anchor, coverage_start=coverage_start, year=year,
            custom_start=custom_start, custom_end=custom_end,
        )
    except ValueError as exc:
        st.error(str(exc))
        return None
    st.caption(f"요청 기간: {start} ~ {end} · 달력 기준 · 기준일 {anchor}")
    if start < coverage_start:
        st.info(f"자료 시작은 {coverage_start}입니다. 요청 기간 전체의 성과로 인증하지 않습니다.")
    return start, end

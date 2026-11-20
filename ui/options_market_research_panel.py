"""Read-only observations of the equity options market."""

from datetime import datetime
import sqlite3

from config import DATA_QUALITY
from indicator_display import KST, display_dates, read_market_indicator
from numeric_utils import finite_or_none
from platform_api_core import readonly_snapshot
from review_bundle import indicator_evidence


_SERIES = (
    ("PC_EQUITY", "Cboe 주식 풋콜 비율", "배", "cboe", "PC_EQUITY", DATA_QUALITY["core"]["PC_EQUITY"]),
    ("VIX", "VIX 기대 변동성", "pt", "yahoo", "^VIX", DATA_QUALITY["critical"]["VIX"]),
)


def render_options_market_research(st):
    """Read the two saved series without requesting a collection."""
    now = datetime.now(KST)
    today = now.date().isoformat()
    with st.expander("옵션시장 관측", expanded=True):
        st.caption("주식 풋콜은 옵션 거래 비율이고 VIX는 시장의 기대 변동성 지수입니다.")
        try:
            with readonly_snapshot() as snapshot:
                readings = [read_market_indicator(snapshot.connection, spec[0], today) for spec in _SERIES]
        except (OSError, RuntimeError, ValueError, sqlite3.Error):
            st.warning("저장된 옵션시장 자료를 확인하지 못했습니다.")
            return

        for column, reading, spec in zip(st.columns(len(_SERIES)), readings, _SERIES):
            keyword, label, unit, source, series, max_age = spec
            source_ok = (reading["source"], reading["source_series"]) == (source, series)
            # Cboe's older rows used the database date as observation metadata.
            if not source_ok or (keyword == "PC_EQUITY" and reading["observation_on"] == reading["materialized_on"]):
                reading["observation_on"] = None
            dates = display_dates(reading, "daily", now=now)
            value = finite_or_none(reading["value"]) if source_ok else None
            evidence = indicator_evidence(
                {**reading, "observation_date": reading["observation_on"]}, today, max_age=max_age
            )
            with column:
                st.metric(label, f"{value:.2f} {unit}" if value is not None and value >= 0 else "미확인")
                if source_ok and keyword == "VIX":
                    st.caption("자료 제공 Yahoo Finance (^VIX)")
                st.caption(" · ".join(dates[field] for field in ("observation", "materialization", "retrieval")))
                for notice in (dates["metadata_notice"], dates["materialization_notice"]):
                    if notice:
                        st.caption(notice)
                if "STALE" in evidence["quality_reasons"]:
                    st.warning("원천 관측이 지연되었습니다.")

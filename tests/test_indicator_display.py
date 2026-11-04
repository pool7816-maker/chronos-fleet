from datetime import datetime, timezone
import sqlite3

import pytest

from indicator_display import read_market_indicator, empty_reading, display_dates

NOW=datetime(2026,11,4,15,30,tzinfo=timezone.utc)  # Nov 5, 00:30 KST.


def reading(**changes):
    value={**empty_reading("ATLANTA_WAGE"),"read_state":"AVAILABLE","value":3.9,
           "materialized_on":"2026-11-04","observation_on":"2026-09-01",
           "retrieved_at":"2026-11-04T16:20:00+09:00","fetch_status":"ok"}
    return {**value,**changes}


def test_monthly_observation_remains_september_when_database_row_is_updated_in_november():
    result=display_dates(reading(),"monthly",now=NOW)
    assert result["observation"]=="관측월: 2026-09"
    assert result["materialization"]=="DB 반영일: 2026-11-04 (D+1)"
    assert result["retrieval"]=="원천 확보: 2026-11-04 16:20 KST"
    assert not result["freshness_certified"] and not result["official_release_date_certified"]
    assert result["metadata_notice"] is None


@pytest.mark.parametrize("bad",[None,"","20260901","bad","2026-11-06"])
def test_missing_or_invalid_observation_never_uses_materialization_as_a_replacement(bad):
    result=display_dates(reading(observation_on=bad),"monthly",now=NOW)
    assert result["observation"]=="⚠️ 관측월: 미확인" and result["metadata_notice"]
    assert "2026-11-04" in result["materialization"]


@pytest.mark.parametrize("bad",[None,"","2026-11-04T16:20:00","2026-11-04T16:00:00Z"])
def test_unknown_naive_or_future_retrieval_is_explicitly_unverified(bad):
    result=display_dates(reading(retrieved_at=bad),"monthly",now=NOW)
    assert result["retrieval"]=="원천 확보 시각: 미확인" and result["metadata_notice"]


def test_old_materialization_does_not_invent_collection_failure_or_change_source_validity():
    result=display_dates(reading(materialized_on="2026-10-20",observation_on="2026-09-01"),"monthly",now=NOW)
    assert result["materialization_notice"] and "실패" not in result["materialization_notice"]
    assert "원천" not in result["materialization_notice"] and not result["freshness_certified"]


def test_daily_date_and_degraded_metadata_are_separate_from_value():
    source=reading(fetch_status="degraded")
    result=display_dates(source,"daily",now=NOW)
    assert result["observation"]=="관측일: 2026-09-01" and result["metadata_notice"]
    assert source["value"]==3.9 and source["observation_on"]=="2026-09-01"


def test_query_joins_only_the_latest_eligible_rows_metadata_and_performs_no_writes():
    con=sqlite3.connect(":memory:")
    con.executescript("""
        CREATE TABLE market_indicators(date TEXT,keyword TEXT,value REAL);
        CREATE TABLE indicator_meta(date TEXT,keyword TEXT,observation_date TEXT,retrieved_at TEXT,
            fetch_status TEXT,source TEXT,source_series TEXT,run_id TEXT);
        INSERT INTO market_indicators VALUES('2026-11-03','WAGE',3.8),('2026-11-04','WAGE',3.9),
            ('2026-11-06','WAGE',99),('2026-11-04','OTHER',999);
        INSERT INTO indicator_meta VALUES('2026-11-03','WAGE','2026-08-01','2026-11-03T00:00:00Z','ok','FRED','SERIES','OLD'),
            ('2026-11-04','OTHER','2026-10-01','2026-11-04T00:00:00Z','ok','FRED','OTHER','WRONG');
    """)
    con.execute("PRAGMA query_only=ON");traces=[];con.set_trace_callback(traces.append)
    before=con.total_changes
    latest=read_market_indicator(con,"WAGE","2026-11-05")
    assert latest["value"]==3.9 and latest["observation_on"] is None and latest["run_id"] is None
    prior=read_market_indicator(con,"WAGE","2026-11-03")
    assert prior["observation_on"]=="2026-08-01" and prior["run_id"]=="OLD"
    assert read_market_indicator(con,"MISSING","2026-11-05")["read_state"]=="NOT_FOUND"
    assert con.total_changes==before and all(s.lstrip().startswith('SELECT') for s in traces)
    con.close()


def test_future_materialization_and_naive_display_clock_not_accepted():
    result=display_dates(reading(materialized_on="2026-11-06"),"monthly",now=NOW)
    assert result["materialization"]=="DB 반영일: 미확인" and result["observation"]=="⚠️ 관측월: 미확인"
    with pytest.raises(ValueError):display_dates(reading(),"monthly",now=datetime(2026,11,5))

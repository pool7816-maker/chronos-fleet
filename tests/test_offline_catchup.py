"""Offline gaps, long-range requests and recovery messages in disposable data."""
from datetime import date,datetime,timedelta,timezone
from copy import deepcopy

import pytest

from collection_gap_plan import missing_sessions,history_request
from analyzers.execution_lineage import _is_xnys_session

NOW=datetime.fromisoformat('2026-11-15T09:00:00+09:00')


def sessions(first,last):
    day=date.fromisoformat(first);end=date.fromisoformat(last);result=[]
    while day<=end:
        if _is_xnys_session(day):result.append(day.isoformat())
        day+=timedelta(days=1)
    return result


def test_newest_row_cannot_hide_an_old_internal_hole():
    existing=sessions('2026-10-01','2026-11-13')
    existing.remove('2026-10-02');existing.remove('2026-11-12')
    existing.append('2026-11-15')
    assert missing_sessions(existing,'2026-10-01',reference=NOW)==['2026-10-02','2026-11-12']


def test_long_gap_resumes_oldest_remaining_dates_after_today_is_collected():
    old='2026-08-03';expected=sessions('2026-08-04','2026-11-13');existing=[old]
    while expected:
        batch=missing_sessions(existing,old,reference=NOW)
        assert batch==expected[:14]
        existing+=batch+['2026-11-15'];expected=expected[len(batch):]
    assert missing_sessions(existing,old,reference=NOW)==[]


def test_open_sessions_weekends_and_holidays_are_not_missing_quotes():
    before_close=datetime.fromisoformat('2026-11-12T00:01:00+09:00')
    existing=['2026-11-09','2026-11-10']
    assert missing_sessions(existing,existing[0],reference=before_close)==[]
    assert missing_sessions(existing,existing[0],reference=before_close+timedelta(hours=9))==['2026-11-11']
    ref=datetime.fromisoformat('2026-12-01T09:00:00+09:00')
    assert '2026-11-26' not in missing_sessions(['2026-11-25'],'2026-11-25',reference=ref)


def test_empty_or_invalid_evidence_never_fabricates_a_history():
    assert missing_sessions([],None,reference=NOW)==[]
    with pytest.raises(ValueError):missing_sessions(['2099-01-01'],'2026-01-01',reference=NOW)
    with pytest.raises(ValueError):missing_sessions([], '2026-01-01',reference=NOW.replace(tzinfo=None))


def test_single_old_hole_uses_calendar_distance_in_both_provider_requests():
    days,period=history_request(['2026-01-07'],today=date(2026,11,15))
    assert days>=300 and period in {'1y','2y'}
    assert history_request(['2026-11-12'],today=date(2026,11,15))[1]=='1mo'


def test_db_scan_finds_old_holes_even_after_a_newest_value(temp_db):
    import collect_all
    with temp_db.conn() as con:
        con.executemany('INSERT INTO market_indicators(date,keyword,value) VALUES(?,?,?)',
            [(d,'VIX',20) for d in sessions('2026-11-02','2026-11-13') if d!='2026-11-05']+[('2026-11-15','VIX',20)])
    assert collect_all._detect_missing_business_days(reference=NOW)==['2026-11-05']


def test_storage_failure_is_not_reported_as_no_missing_dates(monkeypatch):
    import collect_all,database
    def broken_connection():raise OSError('unreadable database')
    monkeypatch.setattr(database,'get_connection',broken_connection)
    with pytest.raises(OSError,match='unreadable'):
        collect_all._detect_missing_business_days(reference=NOW)


def test_fill_preserves_existing_values_and_unknown_source_does_not_become_zero(temp_db,monkeypatch):
    import collect_all,config,database
    day=(database.kst_today()-timedelta(days=10)).isoformat()
    monkeypatch.setattr(config,'FRED_INDICATORS',[{'keyword':'ICSA','series':'ICSA'}])
    monkeypatch.setattr(config,'MARKET_TICKERS',[{'keyword':'VIX','ticker':'^VIX'}])
    monkeypatch.setattr('collectors.fred.fetch_history',lambda *a,**k:{day:999})
    monkeypatch.setattr(collect_all,'_backfill_yahoo_for_dates',lambda _:{day:{'VIX':20}})
    monkeypatch.setattr('analyzers.period_analytics.backfill_period_snapshots',lambda **k:{'filled':0,'skipped':1,'errors':0})
    with temp_db.conn() as con:con.execute('INSERT INTO market_indicators(date,keyword,value) VALUES(?,?,?)',(day,'ICSA',123))
    assert collect_all._backfill_missing_days([day])==1
    with temp_db.conn() as con:
        assert con.execute('SELECT keyword,value FROM market_indicators WHERE date=? ORDER BY keyword',(day,)).fetchall()==[('ICSA',123),('VIX',20)]
        con.execute('DELETE FROM market_indicators WHERE keyword=?',('VIX',))
    monkeypatch.setattr(collect_all,'_backfill_yahoo_for_dates',lambda _:{})
    with pytest.raises(RuntimeError,match='VIX'):
        collect_all._backfill_missing_days([day])
    with temp_db.conn() as con:
        assert con.execute("SELECT count(*) FROM market_indicators WHERE keyword='VIX'").fetchone()==(0,)


def test_broker_successful_windows_with_remaining_gap_request_existing_scheduler_retry():
    from run_broker_collection import completion_exit_code
    result={'status':'COMPLETE','committed_rounds':3,'remaining_history_days':30,'advanced_checkpoints':15}
    before=deepcopy(result)
    assert completion_exit_code(result)==1 and result==before
    assert completion_exit_code({**result,'remaining_history_days':0})==0
    assert completion_exit_code({'status':'PLAN_ONLY'})==0


def test_delayed_alert_keeps_occurrence_and_delivery_times_distinct():
    from server_notifications import render
    event={'event_id':'100f801f-62b8-42cb-85ce-e1771f386bc5','code':'BACKUP_NOT_READY',
        'severity':'critical','event':'OPEN','observed_at':'2026-11-13T08:55:00+00:00'}
    message=render(event,sent_at='2026-11-13T22:38:00+00:00')
    assert '발생 2026-11-13 17:55:00 KST' in message
    assert '지연 전달 · 전송 2026-11-14 07:38:00 KST' in message
    assert '지연 전달' not in render(event,sent_at='2026-11-13T08:55:05+00:00')

"""Pure bounded market gap planning; never invent quotes or daily snapshots."""
from datetime import date,timedelta
from analyzers.execution_lineage import _is_xnys_session,latest_completed_xnys_session

SCAN_DAYS=366


def missing_sessions(existing,earliest,*,reference,limit=14,scan_days=SCAN_DAYS):
    if type(limit) is not int or not 1<=limit<=31 or type(scan_days) is not int or not 1<=scan_days<=366:
        raise ValueError('BACKFILL_LIMIT')
    if reference.utcoffset() is None:raise ValueError('BACKFILL_CLOCK')
    today=reference.date()
    if earliest is None:return []
    start=date.fromisoformat(earliest)
    if start.isoformat()!=earliest or start>today:raise ValueError('BACKFILL_DATE')
    days=set()
    for value in existing:
        parsed=date.fromisoformat(value)
        if parsed.isoformat()!=value or parsed>today:raise ValueError('BACKFILL_DATE')
        days.add(parsed)
    closed=date.fromisoformat(latest_completed_xnys_session(reference)['latest_completed_session_date'])
    last=min(closed,today-timedelta(days=1))
    current=max(start+timedelta(days=1),today-timedelta(days=scan_days))
    missing=[]
    while current<=last and len(missing)<limit:
        if _is_xnys_session(current) and current not in days:missing.append(current.isoformat())
        current+=timedelta(days=1)
    return missing


def history_request(missing,*,today):
    if not missing:raise ValueError('BACKFILL_DATES_REQUIRED')
    parsed=[date.fromisoformat(s) for s in missing]
    if any(d.isoformat()!=s or d>=today for d,s in zip(parsed,missing)):
        raise ValueError('BACKFILL_DATE')
    # Distance from the oldest gap matters; a single old hole can need a year.
    span=max(15,(today-min(parsed)).days+7)
    if span>733:raise ValueError('BACKFILL_EXPLICIT_RANGE_REQUIRED')
    period=next(p for maximum,p in ((28,'1mo'),(84,'3mo'),(168,'6mo'),(350,'1y'),(733,'2y')) if span<=maximum)
    return span,period

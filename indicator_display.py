"""Read-only indicator display dates. Never substitutes DB dates for observations."""
from datetime import date, datetime
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")
FIELDS = ("value", "materialized_on", "observation_on", "retrieved_at", "fetch_status",
          "source", "source_series", "run_id")


def empty_reading(keyword, state="NOT_FOUND"):
    return {"keyword":keyword,"read_state":state,**dict.fromkeys(FIELDS)}


def read_market_indicator(con, keyword, as_of_on):
    """Join exactly the latest eligible materialization with its own metadata.

    Caller owns the connection. This helper does not open/create a database,
    apply DDL, fetch a provider, repair metadata or change consumption policy.
    """
    if not isinstance(keyword,str) or not 0 < len(keyword) <= 100:
        raise ValueError("Indicator key required")
    if date.fromisoformat(as_of_on).isoformat() != as_of_on:
        raise ValueError("Exact cutoff date required")
    row = con.execute("""
        SELECT m.value,m.date,i.observation_date,i.retrieved_at,i.fetch_status,
               i.source,i.source_series,i.run_id
        FROM market_indicators m
        LEFT JOIN indicator_meta i ON i.keyword=m.keyword AND i.date=m.date
        WHERE m.keyword=? AND m.date<=?
        ORDER BY m.date DESC LIMIT 1
    """,(keyword,as_of_on)).fetchone()
    return {"keyword":keyword,"read_state":"AVAILABLE",**dict(zip(FIELDS,row))} if row else empty_reading(keyword)


def _day(value):
    try:
        parsed=date.fromisoformat(value)
        return parsed if parsed.isoformat()==value else None
    except (ValueError,TypeError):
        return None


def display_dates(reading, frequency, *, now):
    """Caption data only; no source freshness/production validity assessment."""
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("Timezone-aware display clock required")
    today=now.astimezone(KST).date()
    materialized=_day(reading.get("materialized_on"))
    if materialized is not None and materialized>today:materialized=None
    observation=_day(reading.get("observation_on"))
    if observation is not None and (materialized is None or observation>materialized):observation=None
    try:
        retrieved=datetime.fromisoformat(reading.get("retrieved_at"))
        if retrieved.tzinfo is None or retrieved.utcoffset() is None or retrieved>now:retrieved=None
    except (ValueError,TypeError):
        retrieved=None
    label="관측월" if frequency=="monthly" else "관측일"
    observed=observation.strftime("%Y-%m") if observation and frequency=="monthly" else observation.isoformat() if observation else None
    age=(today-materialized).days if materialized else None
    return {
        "observation":f"{label}: {observed}" if observed else f"⚠️ {label}: 미확인",
        "materialization":f"DB 반영일: {materialized.isoformat()} (D+{age})" if materialized else "DB 반영일: 미확인",
        "retrieval":f"원천 확보: {retrieved.astimezone(KST).strftime('%Y-%m-%d %H:%M')} KST" if retrieved else "원천 확보 시각: 미확인",
        "metadata_notice":"⚠️ 원천 근거 추가 확인 필요" if reading.get("fetch_status")!="ok" or observation is None or retrieved is None else None,
        "materialization_notice":"⚠️ DB 반영일이 오래됐습니다. 자동 수집 실행 상태를 별도 확인하세요." if age is not None and age>7 else None,
        "freshness_certified":False,"official_release_date_certified":False,
    }

"""Exact Friday research sampling of daily Indeed observations.

An explicit future producer version must adopt this adapter. This diagnostic
candidate never changes the v1 engine, existing history, policy or production.
No forward fill, estimated timestamps, missing-Friday substitution or network.
"""
from datetime import timedelta
from zoneinfo import ZoneInfo
import annex_sources as sources
from research_observations import day,instant,digest,number

CONTRACT="chronos.indeed_friday_research_sampling.v1"
SOURCE_CALENDAR = ZoneInfo("America/Chicago")


def project(raw,read_at):
    cutoff=instant(read_at)
    meta={(r[0],r[1]):dict(zip(sources.COLUMNS["indicator_meta"],r)) for r in raw["rows"]["indicator_meta"]}
    selected={};ambiguous=set()
    for row in raw["rows"]["market_indicators"]:
        if row[2]!="INDEED_POSTINGS":
            continue
        m=meta.get((row[1],row[2]))
        try:
            if (not m or m["source_series"]!="IHLIDXUS" or m["source"] in (None,"","unknown")
                    or m["fetch_status"]!="ok" or not m["run_id"]):
                continue
            observed,retrieved=day(m["observation_date"]),instant(m["retrieved_at"])
            number(row[3],1e-12)
            if (retrieved>cutoff or observed>retrieved.astimezone(SOURCE_CALENDAR).date()
                    or observed>cutoff.astimezone(SOURCE_CALENDAR).date() or observed.weekday()!=4):
                continue
            old=selected.get(observed)
            if old and old["retrieved"]==retrieved and old["value"]!=row[3]:
                ambiguous.add(observed)
            if old is None or old["retrieved"]<retrieved:
                ambiguous.discard(observed)
                selected[observed]={"value":row[3],"retrieved":retrieved,
                    "source_row_sha256":digest(row),"meta_row_sha256":digest(m)}
        except (ValueError,TypeError):
            continue
    latest=max(selected) if selected else None
    dates=[latest-timedelta(weeks=52-i) for i in range(53)] if latest else []
    missing=[d.isoformat() for d in dates if d not in selected or d in ambiguous]
    ready=bool(dates) and not missing
    body={"contract":CONTRACT,"scope":"RESEARCH_CADENCE_CANDIDATE_ONLY","read_at":read_at,
          "source_sha256":digest(raw),"selection":"EXACT_FRIDAY_NO_FORWARD_FILL","source_calendar":"America/Chicago","required_weekly_points":53,
          "latest_friday":latest.isoformat() if latest else None,"first_required_friday":dates[0].isoformat() if dates else None,
          "missing_or_ambiguous_fridays":missing,"sampling_state":"READY" if ready else "INSUFFICIENT",
          "freshness_policy":"UNSET","production_connected":False,"execution_authority":False,
          "historical_public_availability_certified":False,"candidate_yoy":None,"point_reference_sha256":None}
    if ready:
        body["candidate_yoy"]=selected[dates[-1]]["value"]/selected[dates[0]]["value"]-1
        body["point_reference_sha256"]=digest([{k:selected[d][k] for k in ("source_row_sha256","meta_row_sha256")} for d in dates])
    return {"payload":body,"sha256":digest(body)}

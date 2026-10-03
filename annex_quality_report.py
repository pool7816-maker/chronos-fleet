"""Current source diagnostics with explicit cadence/lineage, never repairs data."""
from datetime import timedelta
from collections import Counter
import annex_sources as sources
from analyzers.execution_lineage import latest_completed_xnys_session, _is_xnys_session
from research_observations import instant,day,digest,ResearchError

CONTRACT="chronos.annex_quality_report.v1"
FREQUENCIES={"ICSA":"WEEKLY","NFCI_LEVERAGE":"WEEKLY_FRIDAY","INDEED_POSTINGS":"DAILY_7_DAY",
             "SAHM_RULE":"MONTHLY","VIX":"XNYS_SESSION","VIX3M":"XNYS_SESSION","HY_SPREAD":"XNYS_SESSION","MOVE":"XNYS_SESSION"}


def capture(con,read_at):
    if not con.in_transaction:
        raise ResearchError("ANNEX_QUALITY_TRANSACTION_REQUIRED")
    cutoff=instant(read_at)
    raw=sources.capture_raw(con,read_at)
    derived=sources.derive(raw,read_at)
    completed=day(latest_completed_xnys_session(read_at)["latest_completed_session_date"])
    run=raw["rows"]["collection_run"]
    run_state="MISSING"
    if run:
        try:
            start,finish=instant(run[0][2]),instant(run[0][3])
            run_state="AWARE_COMPLETED" if start<=finish<=cutoff else "INCOMPLETE_OR_FUTURE"
        except (ValueError,TypeError):
            run_state="TIMEZONE_UNKNOWN_OR_INVALID"
    metas={(r[0],r[1]):dict(zip(sources.COLUMNS["indicator_meta"],r)) for r in raw["rows"]["indicator_meta"]}
    indicators={}
    for name in sources.NAMES:
        values=[r for r in raw["rows"]["market_indicators"] if r[2]==name]
        latest=max(values,key=lambda r:(r[1],r[0])) if values else None
        m=metas.get((latest[1],name)) if latest else None
        known=[];invalid_meta=0
        for value in values:
            meta=metas.get((value[1],name))
            try:
                if (not meta or meta["fetch_status"]!="ok" or not meta["run_id"] or not meta["source_series"]
                        or meta["source"] in (None, "", "unknown")):
                    raise ResearchError("UNKNOWN_LINEAGE")
                observed,retrieved=day(meta["observation_date"]),instant(meta["retrieved_at"])
                if retrieved>cutoff or observed>completed:
                    raise ResearchError("FUTURE_LINEAGE")
                known.append(observed)
            except (ValueError,TypeError):
                invalid_meta+=1
        unique=sorted(set(known)); weeks=Counter((d.isocalendar().year,d.isocalendar().week) for d in unique)
        reasons=[]
        if name in ("NFCI_LEVERAGE","INDEED_POSTINGS"):
            reasons.append("FRESHNESS_POLICY_UNSET")
        if name=="INDEED_POSTINGS" and any(n>1 for n in weeks.values()):
            reasons.append("DAILY_SOURCE_REQUIRES_VERSIONED_WEEKLY_SAMPLING")
        latest_known = unique[-1] if unique else None
        age = None
        if m:
            try:
                observed, retrieved = day(m["observation_date"]), instant(m["retrieved_at"])
                if (m["fetch_status"] == "ok" and m["run_id"] and m["source_series"]
                        and m["source"] not in (None, "", "unknown")
                        and retrieved <= cutoff and observed <= completed):
                    age = (completed-observed).days
            except (ValueError, TypeError):
                pass
        indicators[name]={"declared_source_frequency":FREQUENCIES[name],"materialization_rows":len(values),
            "known_observations":len(unique),"unknown_or_future_lineage_rows":invalid_meta,
            "latest_materialization":latest[1] if latest else None,
            "latest_observation":m.get("observation_date") if m else None,
            "latest_retrieved_at":m.get("retrieved_at") if m else None,
            "latest_fetch_status":m.get("fetch_status") if m else None,
            "latest_belongs_to_current_run":bool(m and run and m.get("run_id")==run[0][0]),
            "latest_age_calendar_days":age,"latest_known_observation":latest_known.isoformat() if latest_known else None,
            "weeks_with_observations":len(weeks),
            "next_work_codes":reasons,"adapter_diagnostics":derived["diagnostics"][name]}
    price_dates=[];unknown_prices=0
    for row in raw["rows"]["portfolio_etf"]:
        try:
            d=day(row[4])
            if d>completed or not _is_xnys_session(d):
                raise ResearchError("INVALID_PRICE_SESSION")
            price_dates.append(d)
        except (ValueError,TypeError):
            unknown_prices+=1
    prices=set(price_dates);first=completed-timedelta(days=365)
    required=[];d=first
    while d<=completed:
        if _is_xnys_session(d):
            required.append(d)
        d+=timedelta(days=1)
    missing=[d.isoformat() for d in required if d not in prices]
    body={"contract":CONTRACT,"read_at":read_at,"source_sha256":digest(raw),
          "scope":"READ_ONLY_SOURCE_DIAGNOSTICS","production_connected":False,"execution_authority":False,
          "latest_run_id":run[0][0] if run else None,"run_time_state":run_state,
          "latest_completed_xnys_session":completed.isoformat(),"shadow_quality":derived["snapshot"]["quality"],
          "indicators":indicators,"qqq_price":{"unknown_or_invalid_price_asof_rows":unknown_prices,
            "missing_completed_sessions_365d":len(missing),"first_missing_session":missing[0] if missing else None,
            "last_missing_session":missing[-1] if missing else None},
          "policy_status":{"NFCI_LEVERAGE":"UNSET","INDEED_POSTINGS":"UNSET"}}
    from annex_weekly_sampling import project
    body["indeed_weekly_candidate"]=project(raw,read_at)
    return {"payload":body,"sha256":digest(body)}

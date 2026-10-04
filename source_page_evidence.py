"""Frozen public-page facts, date comparison only; no live fetch or freshness grant."""
from pathlib import Path
from research_observations import ResearchError,read_json,digest,instant,day
import annex_sources

PATH=Path(__file__).resolve().parent/"docs"/"SOURCE_PAGE_EVIDENCE_20261004.json"
SOURCES={"NFCI_LEVERAGE":("NFCILEVERAGE","https://fred.stlouisfed.org/series/NFCILEVERAGE"),
         "INDEED_POSTINGS":("IHLIDXUS","https://fred.stlouisfed.org/series/IHLIDXUS"),
         "HY_SPREAD":("BAMLH0A0HYM2","https://fred.stlouisfed.org/series/BAMLH0A0HYM2")}


def compare(raw,read_at,evidence=None):
    if evidence is None:
        with PATH.open("rb") as stream:
            data = stream.read(65537)
        if len(data) > 65536:
            raise ResearchError("PAGE_EVIDENCE_SIZE")
        evidence = read_json(data)
    if (set(evidence)!={"contract","reviewed_at","scope","sources"}
            or evidence["contract"]!="chronos.source_page_facts.v1"
            or evidence["scope"]!="MANUALLY_REVIEWED_OBSERVATION_DATES_ONLY"
            or set(evidence["sources"])!=set(SOURCES)):
        raise ResearchError("PAGE_EVIDENCE_CONTRACT")
    known=instant(evidence["reviewed_at"]);cutoff=instant(read_at)
    rows={}
    for name,(series,url) in SOURCES.items():
        fact=evidence["sources"][name]
        if set(fact)!={"series","url","observation_date","page_updated_at","next_release_date"} or (fact["series"],fact["url"])!=(series,url):
            raise ResearchError("PAGE_EVIDENCE_SOURCE")
        observed=day(fact["observation_date"]);updated=instant(fact["page_updated_at"])
        if updated>known or observed>updated.date():
            raise ResearchError("PAGE_EVIDENCE_CHRONOLOGY")
        if fact["next_release_date"] is not None:day(fact["next_release_date"])
        candidates=[dict(zip(annex_sources.COLUMNS["indicator_meta"],r)) for r in raw["rows"]["indicator_meta"] if r[1]==name]
        local=max(candidates,key=lambda r:r["date"]) if candidates else None
        actual=local.get("observation_date") if local else None
        state="MATCH_DATE_ONLY" if actual==fact["observation_date"] else "LOCAL_BEHIND_PAGE" if actual and actual<fact["observation_date"] else "LOCAL_NEWER_THAN_REVIEW" if actual else "LOCAL_DATE_UNVERIFIED"
        after_review = False
        local_issues = []
        if local:
            try:
                local_day, retrieved = day(actual), instant(local.get("retrieved_at"))
                if retrieved > cutoff or local_day > retrieved.date():
                    local_issues.append("FUTURE_LINEAGE")
                after_review = retrieved > known
            except (ValueError, TypeError):
                local_issues.append("UNKNOWN_OBSERVATION_OR_RETRIEVAL")
        if local_issues:
            state = "LOCAL_LINEAGE_UNVERIFIED"
        if known>cutoff:state="EVIDENCE_NOT_YET_KNOWN"
        rows[name]={"page_url":url,"page_observation_date":fact["observation_date"],
                    "page_updated_at":fact["page_updated_at"],"next_release_date":fact["next_release_date"],
                    "local_observation_date":actual,"state":state,
                    "local_retrieved_after_review": after_review, "local_issues": local_issues,
                    "value_equality_checked":False,"freshness_permission_granted":False}
    body={"contract":"chronos.source_page_date_comparison.v1","reviewed_at":evidence["reviewed_at"],
          "read_at":read_at,"evidence_sha256":digest(evidence),"sources":rows,
          "scope":"FROZEN_PAGE_DATE_FACTS_NOT_CURRENT_HEALTH_OR_VALUE_AUTHENTICATION",
          "production_connected":False,"execution_authority":False}
    return {"payload":body,"sha256":digest(body)}

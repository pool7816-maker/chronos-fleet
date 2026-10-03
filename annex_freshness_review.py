"""Public schedule/page fact review; no freshness policy or producer adoption."""
from copy import deepcopy
from datetime import time
from zoneinfo import ZoneInfo

import annex_sources as sources
from research_observations import ResearchError, day, instant, digest, keys

CONTRACT = "chronos.source_release_evidence.v1"
REPORT_CONTRACT = "chronos.source_freshness_review.v1"
CALENDAR_URL = "https://www.chicagofed.org/research/data/data-release-calendar"
NFCI_URL = "https://fred.stlouisfed.org/series/NFCILEVERAGE"
INDEED_URL = "https://fred.stlouisfed.org/series/IHLIDXUS"
PROVIDER_URL = "https://github.com/hiring-lab/job_postings_tracker"
NY = ZoneInfo("America/New_York")


def validate_evidence(evidence, read_at):
    keys(evidence, ("contract", "scope", "known_at", "nfci", "indeed",
                    "production_connected", "historical_public_availability_certified"))
    if (evidence["contract"] != CONTRACT or evidence["scope"] != "MANUALLY_REVIEWED_PUBLIC_PAGE_FACTS"
            or evidence["production_connected"] is not False
            or evidence["historical_public_availability_certified"] is not False
            or instant(evidence["known_at"]) > instant(read_at)):
        raise ResearchError("SOURCE_EVIDENCE_CONTRACT_OR_FUTURE")
    nfci, indeed = evidence["nfci"], evidence["indeed"]
    keys(nfci, ("calendar_url", "page_url", "latest_observation_date", "releases"))
    keys(indeed, ("page_url", "provider_url", "latest_observation_date", "observation_frequency",
                  "refresh_frequency", "next_release_at"))
    if (nfci["calendar_url"] != CALENDAR_URL or nfci["page_url"] != NFCI_URL
            or indeed["page_url"] != INDEED_URL or indeed["provider_url"] != PROVIDER_URL
            or indeed["observation_frequency"] != "DAILY_7_DAY"
            or indeed["refresh_frequency"] != "WEEKLY" or indeed["next_release_at"] is not None):
        raise ResearchError("SOURCE_EVIDENCE_SERIES_OR_CADENCE")
    known_day = instant(evidence["known_at"]).astimezone(NY).date()
    if (day(nfci["latest_observation_date"]).weekday() != 4
            or any(day(item["latest_observation_date"]) > known_day for item in (nfci, indeed))):
        raise ResearchError("SOURCE_EVIDENCE_OBSERVATION")
    entries = nfci["releases"]
    if not isinstance(entries, list) or not 2 <= len(entries) <= 64:
        raise ResearchError("SOURCE_EVIDENCE_CALENDAR_SIZE")
    previous = None
    for row in entries:
        keys(row, ("scheduled_at", "observation_date"))
        scheduled = instant(row["scheduled_at"]).astimezone(NY)
        observed = day(row["observation_date"])
        if (scheduled.time() != time(8, 30) or scheduled.weekday() not in (2, 3)
                or observed.weekday() != 4 or not 5 <= (scheduled.date()-observed).days <= 6
                or previous is not None and (scheduled <= previous[0] or (observed-previous[1]).days != 7)):
            raise ResearchError("SOURCE_EVIDENCE_CALENDAR_ORDER_OR_MEANING")
        previous = (scheduled, observed)
    return deepcopy(evidence)


def _local(meta, series, read_at):
    if meta is None:
        return None
    try:
        observed, retrieved = day(meta["observation_date"]), instant(meta["retrieved_at"])
        if (meta["source"] != "fred" or meta["source_series"] != series
                or meta["fetch_status"] != "ok" or not meta["run_id"]
                or retrieved > instant(read_at) or observed > retrieved.astimezone(NY).date()
                or series == "NFCILEVERAGE" and observed.weekday() != 4):
            return None
        return observed
    except (KeyError, TypeError, ValueError):
        return None


def review(metadata, evidence, read_at):
    """Compare observation dates only. A schedule is not an actual release receipt."""
    evidence = validate_evidence(evidence, read_at)
    at, known = instant(read_at), instant(evidence["known_at"])
    nfci, indeed = evidence["nfci"], evidence["indeed"]
    due = [r for r in nfci["releases"] if instant(r["scheduled_at"]) <= at]
    future = [r for r in nfci["releases"] if instant(r["scheduled_at"]) > at]
    local_nfci = _local(metadata.get("NFCI_LEVERAGE"), "NFCILEVERAGE", read_at)
    local_indeed = _local(metadata.get("INDEED_POSTINGS"), "IHLIDXUS", read_at)
    expected = due[-1] if due else None
    nstate = "CALENDAR_COVERAGE_UNAVAILABLE"
    if expected and future:
        if local_nfci is None:
            nstate = "LOCAL_LINEAGE_BLOCKED"
        elif known < instant(expected["scheduled_at"]) or nfci["latest_observation_date"] != expected["observation_date"]:
            nstate = "SCHEDULE_EXPECTATION_NOT_CONFIRMED_BY_PAGE"
        else:
            target = day(expected["observation_date"])
            nstate = ("LOCAL_DATE_MATCHES_SCHEDULE_AND_PAGE" if local_nfci == target
                      else "LOCAL_BEHIND_SCHEDULE_AND_PAGE" if local_nfci < target
                      else "LOCAL_AHEAD_REQUIRES_SOURCE_REVIEW")
    target_indeed = day(indeed["latest_observation_date"])
    istate = ("LOCAL_LINEAGE_BLOCKED" if local_indeed is None
              else "LOCAL_DATE_MATCHES_REVIEWED_PAGE" if local_indeed == target_indeed
              else "LOCAL_BEHIND_REVIEWED_PAGE" if local_indeed < target_indeed
              else "LOCAL_AHEAD_RECHECK_PAGE")
    body = {"contract": REPORT_CONTRACT, "scope": "SOURCE_DATE_REVIEW_ONLY", "read_at": read_at,
            "evidence_known_at": evidence["known_at"], "evidence_sha256": digest(evidence),
            "metadata_sha256": digest(metadata), "production_connected": False, "execution_authority": False,
            "source_authenticity_certified": False, "value_alignment_certified": False,
            "historical_public_availability_certified": False,
            "freshness_policy_status": "UNSET", "release_delay_grace_seconds": None,
            "nfci": {"review_state": nstate, "local_observation_date": local_nfci.isoformat() if local_nfci else None,
                     "expected_observation_date": expected["observation_date"] if expected else None,
                     "expected_scheduled_at": expected["scheduled_at"] if expected else None,
                     "next_scheduled_at": future[0]["scheduled_at"] if future else None,
                     "calendar_is_schedule_only": True},
            "indeed": {"review_state": istate, "local_observation_date": local_indeed.isoformat() if local_indeed else None,
                       "reviewed_page_observation_date": indeed["latest_observation_date"],
                       "observation_frequency": indeed["observation_frequency"],
                       "refresh_frequency": indeed["refresh_frequency"], "next_release_at": None,
                       "reviewed_page_age_seconds": (at-known).total_seconds()}}
    return {"payload": body, "sha256": digest(body)}


def capture(con, evidence, read_at):
    if not con.in_transaction:
        raise ResearchError("SOURCE_REVIEW_OWNER_TRANSACTION_REQUIRED")
    raw = sources.capture_raw(con, read_at)
    metas = {(r[0], r[1]): dict(zip(sources.COLUMNS["indicator_meta"], r)) for r in raw["rows"]["indicator_meta"]}
    metadata = {}
    for name in ("NFCI_LEVERAGE", "INDEED_POSTINGS"):
        rows = [r for r in raw["rows"]["market_indicators"] if r[2] == name]
        latest = max(rows, key=lambda r: (r[1], r[0])) if rows else None
        metadata[name] = metas.get((latest[1], name)) if latest else None
    result = review(metadata, evidence, read_at)
    result["payload"]["source_sha256"] = digest(raw)
    result["sha256"] = digest(result["payload"])
    return result

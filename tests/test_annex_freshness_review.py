from copy import deepcopy
from datetime import datetime
import json
import pytest

import annex_freshness_review as review
import review_annex_freshness as cli
from research_observations import ResearchError, digest
from tests.test_annex_history_writer import db

AT = "2026-10-04T01:00:00+09:00"


def evidence():
    return {"contract": review.CONTRACT, "scope": "MANUALLY_REVIEWED_PUBLIC_PAGE_FACTS",
            "known_at": "2026-10-04T00:30:00+09:00", "production_connected": False,
            "historical_public_availability_certified": False,
            "nfci": {"calendar_url": review.CALENDAR_URL, "page_url": review.NFCI_URL,
                     "latest_observation_date": "2026-09-25", "releases": [
                         {"scheduled_at": "2026-09-23T08:30:00-04:00", "observation_date": "2026-09-18"},
                         {"scheduled_at": "2026-09-30T08:30:00-04:00", "observation_date": "2026-09-25"},
                         {"scheduled_at": "2026-10-07T08:30:00-04:00", "observation_date": "2026-10-02"},
                         {"scheduled_at": "2026-10-15T08:30:00-04:00", "observation_date": "2026-10-09"}]},
            "indeed": {"page_url": review.INDEED_URL, "provider_url": review.PROVIDER_URL,
                       "latest_observation_date": "2026-09-18", "observation_frequency": "DAILY_7_DAY",
                       "refresh_frequency": "WEEKLY", "next_release_at": None}}


def metadata():
    return {name: {"source": "fred", "source_series": series, "observation_date": observed,
                   "retrieved_at": "2026-10-03T15:00:00+09:00", "run_id": "real-source-fixture", "fetch_status": "ok"}
            for name, series, observed in (("NFCI_LEVERAGE", "NFCILEVERAGE", "2026-09-25"),
                                           ("INDEED_POSTINGS", "IHLIDXUS", "2026-09-18"))}


def test_match_is_date_review_only_and_never_unset_policy_adoption():
    source, facts = metadata(), evidence(); before = deepcopy((source, facts))
    result = review.review(source, facts, AT)
    p = result["payload"]
    assert p["nfci"]["review_state"] == "LOCAL_DATE_MATCHES_SCHEDULE_AND_PAGE"
    assert p["indeed"]["review_state"] == "LOCAL_DATE_MATCHES_REVIEWED_PAGE"
    assert p["nfci"]["expected_observation_date"] == "2026-09-25"
    assert p["nfci"]["next_scheduled_at"] == "2026-10-07T08:30:00-04:00"
    assert p["freshness_policy_status"] == "UNSET" and p["release_delay_grace_seconds"] is None
    assert p["source_authenticity_certified"] is p["production_connected"] is p["value_alignment_certified"] is False
    assert (source, facts) == before and result["sha256"] == digest(p)


def test_next_release_boundary_requires_actual_page_recheck_not_future_calendar_data():
    facts = evidence()
    before = review.review(metadata(), facts, "2026-10-07T08:29:59-04:00")["payload"]
    after = review.review(metadata(), facts, "2026-10-07T08:30:00-04:00")["payload"]
    assert before["nfci"]["review_state"] == "LOCAL_DATE_MATCHES_SCHEDULE_AND_PAGE"
    assert after["nfci"]["review_state"] == "SCHEDULE_EXPECTATION_NOT_CONFIRMED_BY_PAGE"
    assert after["nfci"]["expected_observation_date"] == "2026-10-02"
    facts["known_at"] = "2026-10-07T09:00:00-04:00";facts["nfci"]["latest_observation_date"] = "2026-10-02"
    result = review.review(metadata(), facts, facts["known_at"])["payload"]
    assert result["nfci"]["review_state"] == "LOCAL_BEHIND_SCHEDULE_AND_PAGE"


def test_holiday_thursday_is_taken_from_explicit_calendar():
    facts = evidence(); facts["known_at"] = "2026-10-15T09:00:00-04:00"
    facts["nfci"]["latest_observation_date"] = "2026-10-09"
    facts["nfci"]["releases"].append({"scheduled_at": "2026-10-21T08:30:00-04:00", "observation_date": "2026-10-16"})
    result = review.review(metadata(), facts, facts["known_at"])["payload"]
    assert result["nfci"]["expected_scheduled_at"] == "2026-10-15T08:30:00-04:00"


def test_eastern_dst_is_checked_in_source_zone():
    facts = evidence();facts["known_at"] = "2026-11-05T09:00:00-05:00"
    facts["nfci"]["latest_observation_date"] = "2026-10-30"
    facts["nfci"]["releases"] = [
        {"scheduled_at": "2026-11-04T08:30:00-05:00", "observation_date": "2026-10-30"},
        {"scheduled_at": "2026-11-12T08:30:00-05:00", "observation_date": "2026-11-06"}]
    assert review.validate_evidence(facts, facts["known_at"]) == facts
    facts["nfci"]["releases"][0]["scheduled_at"] = "2026-11-04T08:30:00-04:00"
    with pytest.raises(ResearchError, match="CALENDAR"):
        review.validate_evidence(facts, facts["known_at"])


def test_expired_calendar_never_calls_its_last_observation_current():
    result = review.review(metadata(), evidence(), "2026-10-16T00:00:00+09:00")["payload"]
    assert result["nfci"]["review_state"] == "CALENDAR_COVERAGE_UNAVAILABLE"


@pytest.mark.parametrize("change", ["future", "naive", "authority", "historical", "wrong_url", "wrong_series",
                                    "daily_refresh", "made_up_next", "reverse_calendar", "missing_calendar_week", "not_friday"])
def test_unverified_evidence_is_rejected(change):
    facts = evidence()
    if change == "future": facts["known_at"] = "2026-10-04T02:00:00+09:00"
    elif change == "naive": facts["known_at"] = "2026-10-04 00:00:00"
    elif change == "authority": facts["production_connected"] = True
    elif change == "historical": facts["historical_public_availability_certified"] = True
    elif change == "wrong_url": facts["nfci"]["calendar_url"] = "https://example.com"
    elif change == "wrong_series": facts["indeed"]["page_url"] = review.NFCI_URL
    elif change == "daily_refresh": facts["indeed"]["refresh_frequency"] = "DAILY"
    elif change == "made_up_next": facts["indeed"]["next_release_at"] = "2026-10-07T08:30:00-04:00"
    elif change == "reverse_calendar": facts["nfci"]["releases"].reverse()
    elif change == "missing_calendar_week": facts["nfci"]["releases"].pop(2)
    else: facts["nfci"]["releases"][0]["observation_date"] = "2026-09-17"
    with pytest.raises(ResearchError): review.review(metadata(), facts, AT)


@pytest.mark.parametrize("field,value", [("source", "unknown"), ("source_series", "NFCI"),
                                       ("retrieved_at", "2026-10-04 00:00:00"),
                                       ("retrieved_at", "2026-10-04T02:00:00+09:00"),
                                       ("run_id", None), ("fetch_status", "failed")])
def test_local_bad_lineage_cannot_be_promoted_by_matching_date(field, value):
    local = metadata();local["NFCI_LEVERAGE"][field] = value
    assert review.review(local, evidence(), AT)["payload"]["nfci"]["review_state"] == "LOCAL_LINEAGE_BLOCKED"


@pytest.mark.parametrize("date,state", [("2026-09-17", "LOCAL_BEHIND_REVIEWED_PAGE"),
                                      ("2026-09-25", "LOCAL_AHEAD_RECHECK_PAGE")])
def test_indeed_local_lag_and_newer_local_data_are_different(date, state):
    local = metadata();local["INDEED_POSTINGS"]["observation_date"] = date
    assert review.review(local, evidence(), AT)["payload"]["indeed"]["review_state"] == state


def test_same_db_read_snapshot_and_cli_never_write_or_create_missing_db(db,tmp_path,monkeypatch):
    assert not db.in_transaction
    with pytest.raises(ResearchError, match='OWNER_TRANSACTION'):
        review.capture(db, evidence(), AT)
    db.execute('BEGIN');before = db.total_changes
    assert review.capture(db, evidence(), AT)["payload"]["source_sha256"]
    db.rollback();assert db.total_changes == before
    path = __import__('pathlib').Path(db.execute('PRAGMA database_list').fetchone()[2])
    frozen = path.read_bytes();facts = tmp_path/'evidence.json';facts.write_text(json.dumps(evidence()),encoding='utf-8')
    class FixedClock:
        @staticmethod
        def now(zone): return datetime.fromisoformat(AT)
    monkeypatch.setattr(cli, 'datetime', FixedClock)
    assert cli.run(facts,path)["payload"]["production_connected"] is False
    assert path.read_bytes() == frozen
    missing = tmp_path/'absent.db'
    with pytest.raises(FileNotFoundError): cli.run(facts, missing)
    assert not missing.exists()
    facts.write_bytes(b'x'*65537)
    with pytest.raises(ResearchError, match='SIZE'): cli.run(facts,path)

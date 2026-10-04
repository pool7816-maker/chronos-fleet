from copy import deepcopy
import sqlite3
import pytest
import annex_sources
import source_delivery_review as delivery
import source_page_evidence as pages
from research_observations import ResearchError, digest

AT = "2026-10-04T15:30:00+09:00"

def snapshot():
    raw = {"schemas": {k: list(v) for k, v in annex_sources.COLUMNS.items()},
           "rows": {k: [] for k in annex_sources.COLUMNS}}
    raw["rows"]["collection_run"] = [["run-now", "2026-10-04", "2026-10-04T14:59:00+09:00",
                                       "2026-10-04T15:02:00+09:00", "degraded", "[]"]]
    raw["rows"]["collection_stage"] = [["run-now", "fred", "ok", 1, 3], ["run-now", "optional", "degraded", 0, 0]]
    for i, (key, series) in enumerate(delivery.SOURCES.items()):
        observed = {"NFCI_LEVERAGE": "2026-09-25", "INDEED_POSTINGS": "2026-09-18", "HY_SPREAD": "2026-10-01"}[key]
        raw["rows"]["market_indicators"].append([i, "2026-10-04", key, .5+i])
        raw["rows"]["indicator_meta"].append(["2026-10-04", key, "fred", series, observed,
                                              "2026-10-04T15:00:00+09:00", "run-now", "ok", None, None])
    return raw


def state(raw):
    return delivery.review(raw, AT)["payload"]["sources"]["NFCI_LEVERAGE"]["state"]


def test_run_value_binding_never_grants_freshness_or_authenticity():
    raw = snapshot(); before = deepcopy(raw)
    result = delivery.review(raw, AT); p = result["payload"]
    assert result["sha256"] == digest(p) and raw == before
    assert p["run_state"] == "COMPLETED_RUN_BOUND"
    assert all(r["state"] == "CURRENT_RUN_VALUE_BOUND" for r in p["sources"].values())
    assert all(not r["freshness_permission_granted"] and not r["public_value_equality_checked"] for r in p["sources"].values())
    assert not p["db_writes"] and not p["production_connected"] and p["freshness_policy_status"] == "UNSET"


@pytest.mark.parametrize("column,value", [(2, "unknown"), (3, "NFCI"), (4, None), (4, "2026-10-04"),
                                          (5, "2026-10-04 15:00:00"), (5, "2026-10-04T16:00:00+09:00"),
                                          (7, "failed")])
def test_matching_date_cannot_override_bad_lineage(column, value):
    raw = snapshot(); raw["rows"]["indicator_meta"][0][column] = value
    assert state(raw) == "LINEAGE_UNVERIFIED"


@pytest.mark.parametrize("column,value", [(2, "2026-10-04 14:59:00"), (3, "2026-10-04T16:00:00+09:00"),
                                          (3, "2026-10-04T14:58:00+09:00"), (1, "2026-10-03"), (5, "{}")])
def test_invalid_run_times_and_missing_contract_block(column, value):
    raw = snapshot(); raw["rows"]["collection_run"][0][column] = value
    assert state(raw) == "RUN_CHRONOLOGY_UNVERIFIED"


def test_run_missing_and_failure_are_distinct_from_old_value():
    raw = snapshot(); raw["rows"]["collection_run"][0][5] = '["NFCI_LEVERAGE"]'
    assert state(raw) == "KEY_MISSING_IN_LATEST_RUN"
    raw = snapshot(); raw["rows"]["indicator_meta"][0][6] = "old-run"
    assert state(raw) == "VALUE_FROM_PREVIOUS_RUN"
    raw = snapshot(); raw["rows"]["collection_run"][0][4] = "failed"
    assert state(raw) == "LATEST_RUN_FAILED"
    raw = snapshot(); raw["rows"]["collection_stage"][0][2] = "failed"
    assert state(raw) == "LATEST_RUN_FAILED"
    raw = snapshot(); raw["rows"]["collection_run"] = []
    assert state(raw) == "NO_COMPLETED_RUN"


def test_retrieval_and_materialization_must_belong_to_same_run():
    raw = snapshot(); raw["rows"]["indicator_meta"][0][5] = "2026-10-04T14:58:00+09:00"
    assert state(raw) == "RETRIEVAL_OUTSIDE_RUN"
    raw = snapshot(); raw["rows"]["market_indicators"][0][1] = "2026-10-03"
    raw["rows"]["indicator_meta"][0][0] = "2026-10-03"
    assert state(raw) == "MATERIALIZATION_OUTSIDE_RUN"


def test_duplicate_values_block_and_new_bad_row_never_uses_older_good_meta():
    raw = snapshot(); duplicate = deepcopy(raw["rows"]["market_indicators"][0]); duplicate[0] = 10; duplicate[3] = 9
    raw["rows"]["market_indicators"].append(duplicate)
    assert state(raw) == "DUPLICATE_CURRENT_VALUES"
    raw = snapshot(); raw["rows"]["market_indicators"].append([10,"2026-10-05","NFCI_LEVERAGE",9])
    assert state(raw) == "LINEAGE_UNVERIFIED"
    raw = snapshot(); raw["rows"]["indicator_meta"].append(deepcopy(raw["rows"]["indicator_meta"][0]))
    with pytest.raises(ResearchError, match="DUPLICATE_METADATA"): state(raw)


def test_wrong_stage_owner_and_unknown_status_do_not_certify_run():
    raw = snapshot(); raw["rows"]["collection_stage"][0][0] = "another-run"
    assert state(raw) == "RUN_CHRONOLOGY_UNVERIFIED"
    raw = snapshot(); raw["rows"]["collection_run"][0][4] = "complete"
    assert state(raw) == "RUN_CHRONOLOGY_UNVERIFIED"


@pytest.mark.parametrize("value", [None, "2026-10-04 15:00:00", "2026-10-04T16:00:00+09:00"])
def test_page_date_review_handles_bad_retrieval_without_crashing_whole_panel(value):
    raw = snapshot(); raw["rows"]["indicator_meta"][0][5] = value
    result = pages.compare(raw, AT)["payload"]
    assert result["sources"]["NFCI_LEVERAGE"]["state"] == "LOCAL_LINEAGE_UNVERIFIED"
    assert not result["sources"]["NFCI_LEVERAGE"]["freshness_permission_granted"]


def test_one_owner_readonly_snapshot_is_reused_without_writes(tmp_path):
    from tests.test_annex_source_journal import seed
    path = tmp_path / "source.db"; con = sqlite3.connect(path); seed(con); con.close()
    before = path.read_bytes(); con = sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)
    con.execute("PRAGMA query_only=ON"); con.execute("BEGIN")
    raw = annex_sources.capture_raw(con, "2026-10-02T12:00:00+09:00")
    result = delivery.review(raw, "2026-10-02T12:00:00+09:00")
    assert result["payload"]["source_sha256"] == digest(raw) and con.total_changes == 0
    con.rollback(); con.close(); assert path.read_bytes() == before



def test_calendar_and_run_are_bound_but_date_match_never_adopts_grace():
    from tests.test_annex_freshness_review import evidence
    raw=snapshot(); result=delivery.with_calendar(raw,evidence(),AT);p=result["payload"]
    assert p["assessments"]["NFCI_LEVERAGE"]["state"]=="LAST_CONFIRMED_RELEASE_MATCH"
    assert p["assessments"]["INDEED_POSTINGS"]["state"]=="SOURCE_DATE_MATCH_SCHEDULE_UNSPECIFIED"
    assert p["freshness_policy_status"]=="UNSET" and p["release_delay_grace_seconds"] is None
    assert p["hy_release_schedule_status"]=="NOT_PROVIDED" and not p["production_connected"]
    raw["rows"]["indicator_meta"][0][6]="old-run"
    assert delivery.with_calendar(raw,evidence(),AT)["payload"]["assessments"]["NFCI_LEVERAGE"]["state"]=="LOCAL_DELIVERY_NOT_VERIFIED"


def test_due_release_needs_confirmation_and_does_not_label_source_failed():
    from tests.test_annex_freshness_review import evidence
    raw=snapshot();facts=evidence()
    at="2026-10-07T08:30:00-04:00"
    assert delivery.with_calendar(raw,facts,at)["payload"]["assessments"]["NFCI_LEVERAGE"]["state"]=="RELEASE_CONFIRMATION_PENDING"
    # Evidence confirms a later observation, while this current run contains the
    # previous publication. Calendar expectation alone would not prove that.
    facts["known_at"]="2026-10-07T09:00:00-04:00";facts["nfci"]["latest_observation_date"]="2026-10-02"
    assert delivery.with_calendar(raw,facts,facts["known_at"])["payload"]["assessments"]["NFCI_LEVERAGE"]["state"]=="LOCAL_BEHIND_CONFIRMED_RELEASE"

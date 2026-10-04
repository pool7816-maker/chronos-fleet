from copy import deepcopy
from datetime import date,timedelta
import pytest
from tests.test_v2_signal_replay import base_records, spec as signal_spec
from tests.test_v2_account_replay import spec as account_spec
import v2_account_sources as bridge
import v2_signal_replay
import v2_replay
from research_observations import ResearchError

def sources(records):
    r=deepcopy(records)
    for item in r:
        if item["series"] in ("INDEED_POSTINGS","NFCI_LEVERAGE"):
            d=(date.fromisoformat(item["observation_date"])-timedelta(days=1)).isoformat()
            item["observation_date"]=d;item["observed_at"]=d+"T00:00:00+00:00"
    return signal_spec(r)

def test_core_source_and_persistence_bridge_preserves_supplied_broader_gate(base_records):
    source=sources(base_records);book=account_spec(count=3,war=False)
    source["engine_identity"]=v2_signal_replay.engine_identity()
    book["foundation"]["engine_identity"]=v2_replay.engine_identity()
    book["foundation"]["frames"][1]["signals"]["data_ready"]=False
    r=bridge.replay(source,book)["payload"]
    frames=r["derived_account_spec"]["foundation"]["frames"]
    assert frames[0]["signals"]["data_ready"] is True
    assert frames[1]["signals"]["data_ready"] is False
    assert r["account_result"]["payload"]["full_v2_control_certified"] is False
    assert r["remaining_tactical_controls"]=="PROVIDED_FROZEN_INPUTS"

def test_future_source_value_cannot_change_past_asof_plan_source_identity(base_records):
    source=sources(base_records);book=account_spec(count=3,war=False)
    source["engine_identity"]=v2_signal_replay.engine_identity()
    book["foundation"]["engine_identity"]=v2_replay.engine_identity()
    a=bridge.replay(source,book)["payload"]["derived_account_spec"]["foundation"]["frames"][0]
    for r in source["records"]:
        if r["series"]=="QQQ_PRICE" and r["observation_date"]=="2026-09-28":r["value"]=999
    b=bridge.replay(source,book)["payload"]["derived_account_spec"]["foundation"]["frames"][0]
    assert a["signal_source"]==b["signal_source"]
    assert a["signals"]==b["signals"]

def test_nfci_non_friday_and_mismatched_grids_are_not_silently_accepted(base_records):
    source=signal_spec(base_records);book=account_spec(count=3,war=False)
    source["engine_identity"]=v2_signal_replay.engine_identity()
    book["foundation"]["engine_identity"]=v2_replay.engine_identity()
    with pytest.raises(ResearchError,match="NFCI_EXACT_FRIDAY"):bridge.replay(source,book)


def test_source_bound_zip_preserves_original_inputs_and_replays(base_records):
    import research_account_artifacts as artifacts
    import research_artifacts
    source=sources(base_records);book=account_spec(count=3,war=False)
    source["engine_identity"]=v2_signal_replay.engine_identity()
    book["foundation"]["engine_identity"]=v2_replay.engine_identity()
    result=bridge.replay(source,book)
    derived=result["payload"]["derived_account_spec"];account_result=result["payload"]["account_result"]
    raw=artifacts.build(derived,account_result,source_input=source,source_result=result)
    read=artifacts.read(raw)
    assert read["source_input"]==source and read["source_result"]==result
    assert research_artifacts.read_artifact(raw,recompute=True)["account_source_result"]==result

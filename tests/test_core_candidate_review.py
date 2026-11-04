from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json

import pytest

import core_candidate_review as core
import review_core_candidate as cli
from config import CORE_REPLACEMENT_POLICY
from research_observations import ResearchError, digest, encode, read_json

NOW = datetime(2026,11,5,12,tzinfo=timezone.utc)
RAW = b"SYNTHETIC ONLY: no source content or candidate recommendation certified."


def fixture(*, unknown=False, role=None):
    facts={k:{"value":None if unknown else True,"as_of_on":None if unknown else "2026-11-01",
              "evidence_ids":[] if unknown else ["SYNTHETIC_SOURCE"]} for k in core.BOOLEANS}
    for k,(_,threshold,_) in core.NUMBERS.items():
        facts[k]={"value":None if unknown else CORE_REPLACEMENT_POLICY["candidate_hard_gates"][threshold],
                  "as_of_on":None if unknown else "2026-11-01","evidence_ids":[] if unknown else ["SYNTHETIC_SOURCE"]}
    record={"id":"SYNTHETIC_SOURCE","kind":"DECLARED_REVIEW_NOTE","file":"source.txt",
            "sha256":hashlib.sha256(RAW).hexdigest(),"observed_on":"2026-11-01",
            "available_at":"2026-11-01T15:00:00+00:00","retrieved_at":"2026-11-01T16:00:00+00:00"}
    return {"contract":core.CONTRACT,"policy_identity":core.policy_identity(),"evaluation_id":"SYNTHETIC_CHECK",
            "data_kind":"SYNTHETIC","role_id":role or "long_treasury_convexity","candidate_ticker":"TESTETF",
            "reviewed_at":"2026-11-05T10:00:00+00:00",
            "review_trigger":{"code":"ANNUAL_UNIVERSE_REVIEW","evidence_ids":[] if unknown else [record["id"]]},
            "evidence":[] if unknown else [record],"facts":facts}


def evaluate(pack):
    return core.review(pack,{} if not pack["evidence"] else {"SYNTHETIC_SOURCE":RAW},now=NOW)


def test_missing_facts_are_unknown_not_zero_score_or_false_completion():
    pack=fixture(unknown=True);p=evaluate(pack)["payload"]
    assert all(g["status"]=="UNKNOWN" and g["declared_value"] is None for g in p["gates"])
    assert not p["all_required_claims_satisfied"] and not p["evidence_bytes_matched"]
    assert p["candidate_score"] is None and p["ranking"] is None
    assert "REVIEW_TRIGGER_EVIDENCE" in p["next_requirements"]


def test_every_claim_passing_never_registers_or_recommends_or_opens_approval():
    pack=fixture();before=deepcopy(pack);policy=deepcopy(CORE_REPLACEMENT_POLICY)
    result=evaluate(pack);p=result["payload"]
    assert result["sha256"]==digest(p) and evaluate(pack)==result and pack==before
    assert p["all_required_claims_satisfied"] and p["evidence_bytes_matched"]
    assert p["candidate_state"]=="PRELIMINARY" and p["incumbent_ticker"]=="EDV"
    for key in ("source_truth_authenticated","source_freshness_certified","episode_independence_certified",
                "role_audit_recomputed","same_cost_portfolio_comparison_certified","review_opened",
                "candidate_registered","approval_ready","production_connected","automatic_replacement",
                "execution_authority","db_writes","external_network_used"):
        assert p[key] is False
    assert p["candidate_score"] is p["incumbent_score"] is p["score_advantage"] is p["ranking"] is None
    p["score_weights"]["role_fidelity"]=999
    assert CORE_REPLACEMENT_POLICY==policy


@pytest.mark.parametrize("key",list(core.NUMBERS))
def test_canonical_numeric_boundary_and_real_zero_are_explicit_failed_claims(key):
    pack=fixture();pack["facts"][key]["value"]=0
    if key=="live_history_days":pack["facts"]["oos_days"]["value"]=0
    if key=="independent_role_episodes":pack["facts"]["live_stress_episodes"]["value"]=0
    result=evaluate(pack)["payload"]
    assert next(x for x in result["gates"] if x["code"]==key)["status"]=="DECLARED_FAIL"
    assert not result["all_required_claims_satisfied"]


@pytest.mark.parametrize("role",list(CORE_REPLACEMENT_POLICY["role_slots"]))
def test_each_canonical_role_maps_to_unchanged_incumbent(role):
    p=evaluate(fixture(role=role))["payload"]
    assert p["incumbent_ticker"]==CORE_REPLACEMENT_POLICY["role_slots"][role]


@pytest.mark.parametrize("key",list(core.BOOLEANS))
def test_false_qualitative_claim_is_distinct_from_missing_evidence(key):
    pack=fixture();pack["facts"][key]["value"]=False
    assert next(x for x in evaluate(pack)["payload"]["gates"] if x["code"]==key)["status"]=="DECLARED_FAIL"
    pack["facts"][key]["evidence_ids"]=[]
    assert next(x for x in evaluate(pack)["payload"]["gates"] if x["code"]==key)["status"]=="UNKNOWN"


@pytest.mark.parametrize("change",[
    lambda p:p.update(policy_identity={}),
    lambda p:p.update(candidate_ticker="EDV"),
    lambda p:p.update(role_id="not_a_role"),
    lambda p:p.update(reviewed_at="2026-11-06T00:00:00Z"),
    lambda p:p["review_trigger"].update(code="UNDERPERFORMANCE_ONLY"),
    lambda p:p["evidence"][0].update(sha256="0"*64),
    lambda p:p["evidence"][0].update(available_at="2026-11-05T11:00:00Z"),
    lambda p:p["evidence"][0].update(observed_on="2026-11-06"),
    lambda p:p["facts"]["aum_musd"].update(value=True),
    lambda p:p["facts"]["oos_days"].update(value=252.0),
    lambda p:p["facts"]["broker_accessible"].update(value="true"),
    lambda p:p["facts"]["broker_accessible"].update(evidence_ids=[{}]),
    lambda p:p["facts"]["broker_accessible"].update(evidence_ids=["MISSING"]),
    lambda p:p["facts"]["broker_accessible"].update(evidence_ids=["SYNTHETIC_SOURCE"]*2),
    lambda p:p["facts"]["aum_musd"].update(as_of_on="2026-11-06"),
    lambda p:p["facts"]["oos_days"].update(value=505),
    lambda p:p["facts"]["live_stress_episodes"].update(value=6),
    lambda p:p.update(candidate_score=90),
])
def test_tamper_future_bad_types_inconsistent_counts_and_arbitrary_scoring_rejected(change):
    pack=fixture();change(pack)
    with pytest.raises(ResearchError):evaluate(pack)


def test_duplicate_or_unbound_source_and_mutating_policy_during_review_rejected(monkeypatch):
    pack=fixture();pack["evidence"].append(deepcopy(pack["evidence"][0]))
    with pytest.raises(ResearchError):evaluate(pack)
    pack=fixture()
    with pytest.raises(ResearchError):core.review(pack,{"SYNTHETIC_SOURCE":RAW,"UNBOUND":RAW},now=NOW)
    with pytest.raises(ResearchError):core.review(pack,{"SYNTHETIC_SOURCE":RAW+b"changed"},now=NOW)
    original=core.policy_identity;calls=0
    def changed():
        nonlocal calls
        calls+=1
        return original() if calls==1 else {}
    monkeypatch.setattr(core,"policy_identity",changed)
    with pytest.raises(ResearchError):evaluate(pack)


def test_review_has_no_database_or_outbound_network(monkeypatch):
    import socket,sqlite3
    def forbidden(*args,**kwargs):raise AssertionError("No database or network in evidence review")
    monkeypatch.setattr(socket,"create_connection",forbidden)
    monkeypatch.setattr(sqlite3,"connect",forbidden)
    assert evaluate(fixture())["payload"]["execution_authority"] is False


@pytest.mark.parametrize("field",["observed_on","available_at","retrieved_at"])
def test_held_original_with_unknown_dates_is_preserved_but_does_not_satisfy_gate(field):
    pack=fixture();pack["evidence"][0][field]=None
    p=evaluate(pack)["payload"]
    assert p["evidence_bytes_matched"] and not p["all_required_claims_satisfied"]
    assert all(x["status"]=="UNKNOWN" for x in p["gates"])
    assert p["evidence"][0][field] is None and p["trigger_assertion_status"]=="UNKNOWN"


def test_known_value_without_asof_date_stays_unknown():
    pack=fixture();pack["facts"]["aum_musd"]["as_of_on"]=None
    g=next(g for g in evaluate(pack)["payload"]["gates"] if g["code"]=="aum_musd")
    assert g["status"]=="UNKNOWN" and g["declared_value"]==100


def test_explicit_cli_output_preserves_source_and_existing_result(tmp_path,monkeypatch):
    monkeypatch.setattr(cli,"ROOT",tmp_path/"repository")
    pack=fixture();pack["reviewed_at"]="2026-11-01T20:00:00Z"
    source=tmp_path/"request.json";source.write_bytes(encode(pack));(tmp_path/"source.txt").write_bytes(RAW)
    output=tmp_path/"result.json"
    result=cli.run(source,tmp_path,output)
    assert result["completed"] and not result["approval_ready"]
    assert read_json(output.read_bytes())["payload"]["candidate_state"]=="PRELIMINARY"
    before={p.name:p.read_bytes() for p in (source,output,tmp_path/"source.txt")}
    with pytest.raises(ResearchError):cli.run(source,tmp_path,output)
    assert all((tmp_path/name).read_bytes()==raw for name,raw in before.items())


@pytest.mark.parametrize("name",["../outside.txt","/outside.txt","C:/outside.txt","a\\outside.txt","a//b.txt"])
def test_cli_rejects_source_escape_before_reading(name,tmp_path,monkeypatch):
    monkeypatch.setattr(cli,"ROOT",tmp_path/"repository")
    pack=fixture();pack["evidence"][0]["file"]=name
    source=tmp_path/"input.json";source.write_bytes(encode(pack));output=tmp_path/"output.json"
    with pytest.raises(ResearchError):cli.run(source,tmp_path,output)
    assert not output.exists()


def test_cli_failure_redacts_paths_and_untrusted_source_text(capsys,tmp_path):
    source=tmp_path/"input.json";source.write_bytes(b'{"secret":"private"}')
    output=tmp_path/"output.json"
    assert cli.main(["--input",str(source),"--evidence-directory",str(tmp_path),"--output",str(output)])==1
    text=capsys.readouterr().out
    assert "private" not in text and str(tmp_path) not in text and not output.exists()
    assert json.loads(text)["code"]=="CORE_REVIEW_LOCAL_EVIDENCE_REJECTED"

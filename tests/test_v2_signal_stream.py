"""Declared source continuation, not authenticated history or production trust."""
from copy import deepcopy
import json
from pathlib import Path
import socket
import sqlite3

import pytest

import v2_signal_replay as signal
import v2_signal_stream as stream
from research_observations import ResearchError, digest
from tests.test_v2_signal_replay import base_records, spec, record, set_value


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def deny(*a, **k):raise AssertionError("declared replay must stay offline")
    monkeypatch.setattr(sqlite3, "connect", deny)
    monkeypatch.setattr(socket.socket, "connect", deny)


def legacy_cases(records):
    green = spec(records)
    revisions = deepcopy(green)
    set_value(revisions, "SAHM_RULE", "2026-09-01", .6)
    for value, at in ((.4, "2026-09-22"), (.29, "2026-09-23")):
        r = record("SAHM_RULE", "2026-09-01", value, retrieved=at+"T15:00:00+00:00", vintage=at)
        r["released_at"] = at+"T14:00:00+00:00"
        revisions["records"].append(r)
    missing = deepcopy(green)
    missing["records"] = [r for r in missing["records"] if r["series"] != "QQQ_PRICE"]
    return {"green": green, "revisions": revisions, "missing": missing}


def test_public_signal_results_stay_identical_to_pre_refactor_synthetic_hashes(base_records, monkeypatch):
    # Source identities are fixed only in this synthetic arithmetic regression.
    # The production/research engine check itself has no bypass.
    baseline = json.loads((Path(__file__).parent/"fixtures/v2_signal_carry_legacy_synthetic.json").read_text(encoding="utf-8"))
    monkeypatch.setattr(signal, "engine_identity", lambda: baseline["signal_engine_identity"])
    for name, value in legacy_cases(base_records).items():
        assert signal.replay(value)["sha256"] == baseline["signals"][name]


@pytest.mark.parametrize("case", ["green", "revisions", "missing"])
def test_all_chunk_boundaries_keep_exact_legacy_rows_and_latch_transitions(base_records, case):
    value = legacy_cases(base_records)[case]
    before = deepcopy(value)
    original = signal.replay(value)["payload"]["rows"]
    expected = stream.replay(value, chunk_size=3)
    assert expected["rows"] == original
    for size in (1, 2):
        assert stream.replay(value, chunk_size=size) == expected
    assert value == before
    assert not expected["result"]["payload"]["full_v2_control_certified"]
    if case == "revisions":
        assert [r["payload"]["methodology_reference"]["states"]["sahm"] for r in original] == ["ACTIVE", "ACTIVE", "INACTIVE"]
        assert any(t["signal"] == "sahm" for t in original[2]["payload"]["transitions_since_previous_decision"])


def test_intervening_availability_is_processed_once_even_with_sparse_decisions(base_records):
    value = legacy_cases(base_records)["revisions"]
    value["decision_at"] = value["decision_at"][::2]
    result = stream.replay(value, chunk_size=1)
    assert result["rows"] == signal.replay(value)["payload"]["rows"]
    changes = [t for t in result["rows"][-1]["payload"]["transitions_since_previous_decision"] if t["signal"] == "sahm"]
    assert len(changes) == 1 and changes[0]["after"] == "INACTIVE"


def test_overlap_tamper_prefix_environment_and_source_drift_are_rejected(base_records, monkeypatch):
    value = spec(base_records)
    initial = stream.begin(stream.header_from_spec(value))
    saved = stream.advance(initial, {"start_index": 0, "decision_at": value["decision_at"][:1]},
                           expected_checkpoint_sha256=initial["sha256"])["checkpoint"]
    for bad in ({"start_index": 0, "decision_at": value["decision_at"][1:]},
                {"start_index": 2, "decision_at": value["decision_at"][1:]}):
        with pytest.raises(ResearchError, match="SEQUENCE"):
            stream.advance(saved, bad, expected_checkpoint_sha256=saved["sha256"])
    with pytest.raises(ResearchError, match="TIMELINE"):
        stream.advance(saved, {"start_index": 1, "decision_at": value["decision_at"][:1]}, expected_checkpoint_sha256=saved["sha256"])
    changed = deepcopy(saved);changed["payload"]["carry"]["states"]["sahm"] = "ACTIVE"
    with pytest.raises(ResearchError, match="CHANGED"):stream.validate_checkpoint(changed, saved["sha256"])
    changed = deepcopy(saved);changed["payload"]["carry"]["cursor"] += 1
    changed["sha256"] = digest(changed["payload"])
    with pytest.raises(ResearchError, match="CARRY_SOURCE"):stream.validate_checkpoint(changed, changed["sha256"])
    environment = deepcopy(stream.environment_identity());environment["python"] = "different"
    monkeypatch.setattr(stream, "environment_identity", lambda: environment)
    with pytest.raises(ResearchError, match="ENVIRONMENT"):stream.validate_checkpoint(saved, saved["sha256"])


@pytest.mark.parametrize("count", [0, True, 257])
def test_chunk_bounds_are_strict(base_records, count):
    with pytest.raises(ResearchError, match="CHUNK_SIZE"):stream.replay(spec(base_records), chunk_size=count)


def test_first_cutoff_and_uninitialized_carry_cannot_be_invented(base_records):
    value = spec(base_records)
    initial = stream.begin(stream.header_from_spec(value))
    with pytest.raises(ResearchError, match="FIRST_DECISION_CHANGED"):
        stream.advance(initial, {"start_index": 0, "decision_at": value["decision_at"][1:]}, expected_checkpoint_sha256=initial["sha256"])
    empty = spec([], dates=("2026-09-21", "2026-09-22"))
    cp = stream.begin(stream.header_from_spec(empty))
    cp = stream.advance(cp, {"start_index": 0, "decision_at": empty["decision_at"][:1]}, expected_checkpoint_sha256=cp["sha256"])["checkpoint"]
    cp["payload"]["carry"]["states"]["sahm"] = "ACTIVE";cp["sha256"] = digest(cp["payload"])
    with pytest.raises(ResearchError, match="UNINITIALIZED"):
        stream.advance(cp, {"start_index": 1, "decision_at": empty["decision_at"][1:]}, expected_checkpoint_sha256=cp["sha256"])

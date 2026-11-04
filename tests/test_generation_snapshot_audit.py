"""Offline capacity tools use disposable, synthetic snapshots and frozen code."""
from copy import deepcopy
from datetime import datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import sqlite3
import subprocess

import pytest

import annex_generation_history as history
import annex_generation_runtime as runtime
import annex_generation_schema as schema
import generation_snapshot_audit as job
import inspect_generation_snapshot as cli
from research_observations import ResearchError, digest, encode
from tests.test_annex_source_journal import seed, AT, LIMITS


@pytest.fixture(autouse=True)
def no_installed_config_reads(monkeypatch):
    # Real operation discovers configured live paths; tests use no installed
    # settings, source database or private credentials from the workstation.
    monkeypatch.setattr(job, "_repository_roots", lambda: set())


@pytest.fixture(scope="module")
def base(tmp_path_factory):
    directory = tmp_path_factory.mktemp("offline-generation-base")
    path = directory / "source.sqlite"
    con = sqlite3.connect(path)
    seed(con)
    con.execute("BEGIN")
    schema.apply_temporary(con)
    con.commit()
    generation = history.descriptor(LIMITS)
    capsule = directory / "capsule"
    pack = runtime.create_temporary_bundle(capsule, generation)
    con.execute("BEGIN")
    prepared = history.prepare(con, AT, generation, pack["sha256"])
    con.rollback()
    published = history.publish_temporary(con, prepared)
    pin = {"sequence": 1, "sha256": published["receipt"]["sha256"]}
    con.close()
    return path, capsule, pack, pin


@pytest.fixture
def inputs(base, tmp_path):
    source, capsule, pack, pin = base
    target = tmp_path / "snapshot.sqlite"
    shutil.copyfile(source, target)
    return target, capsule, pack, deepcopy(pin)


def plan_for(inputs, **kwargs):
    source, capsule, pack, pin = inputs
    return job.make_plan(source, hashlib.sha256(source.read_bytes()).hexdigest(), capsule, pack["sha256"], pin, **kwargs)


def test_real_frozen_child_reads_only_new_copy_replays_all_and_preserves_source(inputs, tmp_path, monkeypatch):
    plan = plan_for(inputs)
    source = inputs[0]
    original = source.read_bytes()
    def deny(*args, **kwargs): pytest.fail("parent must not connect to any database or network")
    monkeypatch.setattr(sqlite3, "connect", deny)
    monkeypatch.setattr(socket.socket, "connect", deny)
    result = job.run_plan(plan, plan["sha256"], tmp_path / "new-job", now=plan["payload"]["created_at"])
    body = result["payload"]
    assert result["sha256"] == digest(body) and body["state"] == "VERIFIED_OFFLINE_FULL_REPLAY"
    assert body["report"]["payload"]["sequence"] == 1 and body["report"]["payload"]["trusted_history_pin"] == inputs[3]
    assert source.read_bytes() == original == (tmp_path / "new-job/snapshot.sqlite").read_bytes()
    assert all(body[key] is False for key in ("source_sql_writes", "child_db_writes", "production_connected",
        "production_capacity_certified", "production_budgets_changed", "execution_authority", "actual_observations_or_oos_certified"))
    assert body["local_snapshot_copy_created"] and body["timings"]["child_seconds"] > 0
    assert history.READ_SECONDS == 8. and history.WRITE_SECONDS == 3.


@pytest.mark.parametrize("problem", ["plan-hash", "future", "expired", "source", "scope", "tool", "seconds", "pin"])
def test_changed_stale_or_different_source_plans_create_no_job(inputs, tmp_path, monkeypatch, problem):
    plan = plan_for(inputs)
    expected = plan["sha256"]
    now = datetime.fromisoformat(plan["payload"]["created_at"])
    if problem == "plan-hash": expected = "b" * 64
    elif problem == "future": now -= timedelta(seconds=1)
    elif problem == "expired": now += timedelta(seconds=3601)
    elif problem == "source":
        with inputs[0].open("ab") as stream: stream.write(b"changed")
    elif problem == "tool": monkeypatch.setattr(job, "_tool_identity", lambda: "b" * 64)
    else:
        if problem == "scope": plan["payload"]["production_connected"] = True
        elif problem == "seconds": plan["payload"]["job_seconds"] = 601
        else: plan["payload"]["external_history_pin"]["sequence"] = True
        plan["sha256"] = expected = digest(plan["payload"])
    with pytest.raises(ResearchError): job.run_plan(plan, expected, tmp_path / "absent-job", now=now.isoformat())
    assert not (tmp_path / "absent-job").exists()


@pytest.mark.parametrize("suffix", ["-wal", "-shm", "-journal"])
def test_sidecars_are_rejected_without_opening_sqlite(inputs, suffix, monkeypatch):
    Path(str(inputs[0]) + suffix).write_bytes(b"preserve me")
    monkeypatch.setattr(sqlite3, "connect", lambda *a, **k: pytest.fail("source connection forbidden"))
    with pytest.raises(ResearchError, match="SIDECAR"): plan_for(inputs)


def test_configured_live_and_retired_paths_are_rejected_before_content_read(inputs, tmp_path, monkeypatch):
    for path in (Path(r"D:\chronos-data\db\chronos.db"), Path(r"G:\내 드라이브\chronos-fleet-db\chronos.db")):
        with pytest.raises(ResearchError, match="LIVE_OR_RETIRED"): job._reject_live_source(path)
    root = tmp_path / "configured-host"
    root.mkdir()
    (root / "chronos.local.json").write_bytes(encode({"db_path": str(inputs[0])}))
    monkeypatch.setattr(job, "_repository_roots", lambda: {root})
    with pytest.raises(ResearchError, match="LIVE_OR_RETIRED"): plan_for(inputs)


def test_hard_link_alias_cannot_be_mistaken_for_an_independent_snapshot(inputs, tmp_path):
    alias = tmp_path / "hardlinked-snapshot.sqlite"
    os.link(inputs[0], alias)
    with pytest.raises(ResearchError, match="HARDLINKED_SOURCE"): plan_for(inputs)
    assert alias.is_file() and inputs[0].is_file()


def test_git_output_existing_job_and_source_size_are_preserved(inputs, tmp_path, monkeypatch):
    plan = plan_for(inputs)
    existing = tmp_path / "existing-job"
    existing.mkdir()
    marker = existing / "keep.txt"
    marker.write_bytes(b"retained")
    with pytest.raises(ResearchError, match="PRIVATE"): job.run_plan(plan, plan["sha256"], existing)
    assert marker.read_bytes() == b"retained" and list(existing.iterdir()) == [marker]
    with pytest.raises(ResearchError, match="PRIVATE"): job.write_new_private(job.ROOT / "private-diagnostic.json", {})
    monkeypatch.setattr(job, "MAX_DATABASE_BYTES", 1)
    with pytest.raises(ResearchError, match="SOURCE_SIZE"): plan_for(inputs)


@pytest.mark.parametrize("path", [r"G:\내 드라이브\private-snapshot-job", r"\\unapproved-server\share\snapshot-job"])
def test_cloud_or_unc_output_is_denied_before_any_filesystem_probe(path, monkeypatch):
    monkeypatch.setattr(job, "_unlinked", lambda *_: pytest.fail("unapproved output path was probed"))
    with pytest.raises(ResearchError, match="PRIVATE_LOCAL"):
        job._private_output(path)


def test_output_outside_the_declared_private_roots_is_rejected(tmp_path, monkeypatch):
    private = tmp_path / "private"
    private.mkdir()
    monkeypatch.setattr(job, "_local_output_roots", lambda: (private,))
    with pytest.raises(ResearchError, match="PRIVATE_LOCAL"):
        job._private_output(tmp_path / "outside")


@pytest.mark.parametrize("problem", ["timeout", "bad-json", "oversize", "bad-report", "wrong-pin-proof", "copy-changed", "source-changed", "tool-changed"])
def test_child_failure_and_drift_are_safe_retained_unavailable_results(inputs, tmp_path, monkeypatch, problem):
    plan = plan_for(inputs)
    real_run = job.subprocess.run
    def injected(args, **kwargs):
        if args[0] == "git": return real_run(args, **kwargs)
        if problem == "timeout": raise subprocess.TimeoutExpired(args, 1)
        if problem == "bad-json":
            kwargs["stdout"].write(b'{"private-source-secret":INVALID}')
            return subprocess.CompletedProcess(args, 1)
        if problem == "oversize":
            kwargs["stdout"].write(b"x" * (runtime.MAX_OUTPUT_BYTES + 1))
            return subprocess.CompletedProcess(args, 0)
        if problem == "bad-report":
            kwargs["stdout"].write(encode({"status": "VERIFIED_ARCHIVED_GENERATION", "payload": {}, "sha256": "b" * 64}))
            return subprocess.CompletedProcess(args, 0)
        if problem == "wrong-pin-proof":
            body = {"contract": runtime.REPORT, "scope": "ARCHIVED_HISTORY_REPLAY_ONLY", "manifest_sha256": plan["payload"]["manifest_sha256"],
                "generation_sha256": plan["payload"]["generation_sha256"], "trusted_history_pin": plan["payload"]["external_history_pin"],
                "sequence": 1, "audit_sha256": "b" * 64, "checkpoint_sha256": "a" * 64, "loaded_source_count": 1,
                "db_writes": False, "production_connected": False, "execution_authority": False, "package_binary_integrity_certified": False}
            kwargs["stdout"].write(encode({"status": "VERIFIED_ARCHIVED_GENERATION", "payload": body, "sha256": digest(body)}))
            return subprocess.CompletedProcess(args, 0)
        result = real_run(args, **kwargs)
        if problem == "tool-changed":
            monkeypatch.setattr(job, "_tool_identity", lambda: "b" * 64)
            return result
        target = inputs[0] if problem == "source-changed" else Path(kwargs["cwd"]) / "snapshot.sqlite"
        with target.open("ab") as stream: stream.write(b"fixture drift")
        return result
    monkeypatch.setattr(job.subprocess, "run", injected)
    directory = tmp_path / "failed-job"
    result = job.run_plan(plan, plan["sha256"], directory)
    assert result["payload"]["state"] == "UNAVAILABLE" and result["payload"]["report"] is None
    assert "private-source-secret" not in encode(result).decode()
    assert (directory / "result.json").is_file() and (directory / "plan.json").is_file()
    assert (directory / "snapshot.sqlite").is_file() and (directory / "child-stdout.bin").is_file()


def test_real_frozen_replay_rejects_a_wrong_external_history_pin(inputs, tmp_path):
    inputs[3]["sha256"] = "b" * 64
    plan = plan_for(inputs)
    result = job.run_plan(plan, plan["sha256"], tmp_path / "wrong-pin-job")
    assert result["payload"]["state"] == "UNAVAILABLE" and "PIN_MISMATCH" in result["payload"]["error_code"]


def test_existing_archived_interface_and_normal_read_write_budgets_are_unchanged(inputs):
    source, capsule, pack, pin = inputs
    assert history.READ_SECONDS == 8. and history.WRITE_SECONDS == 3.
    with pytest.raises(ResearchError, match="ANNEX_RUNTIME_TIME_BUDGET"):
        runtime.audit_bundle(capsule, pack["sha256"], source, pin, timeout_seconds=600)


def test_cli_plan_run_summary_does_not_echo_paths_or_financial_input(inputs, tmp_path, capsys):
    source, capsule, pack, pin = inputs
    pinfile = tmp_path / "private-pin.json"
    pinfile.write_bytes(encode(pin))
    plan = tmp_path / "plan.json"
    assert cli.main(["plan", "--snapshot", str(source), "--snapshot-sha256", hashlib.sha256(source.read_bytes()).hexdigest(),
        "--bundle", str(capsule), "--manifest-sha256", pack["sha256"], "--pin", str(pinfile), "--output", str(plan)]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["state"] == "OFFLINE_PLAN_CREATED" and str(source) not in str(summary)
    assert cli.main(["run", "--plan", str(plan), "--expect-plan-sha256", summary["plan_sha256"],
                     "--job-directory", str(tmp_path / "cli-job")]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["state"] == "VERIFIED_OFFLINE_FULL_REPLAY" and summary["sequence"] == 1
    assert str(tmp_path) not in str(summary) and not summary["production_capacity_certified"]
    original = plan.read_bytes()
    with pytest.raises(ResearchError): job.write_new_private(plan, {})
    assert plan.read_bytes() == original

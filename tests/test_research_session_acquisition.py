"""Single-session research with disposable files and mocked SDK, never live data."""
from copy import deepcopy
from datetime import datetime, timedelta
from importlib import metadata
import json
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
from types import SimpleNamespace

import pandas as pd
import pytest

import research_session_acquisition as session
import research_price_acquisition as legacy
import prepare_qqq_session as cli
from research_observations import ResearchError, digest, encode

AT = "2026-11-02T00:00:00+00:00"
DAY = "2026-10-21"


def feed(day=DAY):
    frame = pd.DataFrame({"Open": [100.], "Close": [100.1234567890123], "Adj Close": [99.],
        "Volume": [1000], "Dividends": [.3], "Stock Splits": [0.]},
        index=pd.DatetimeIndex([day], tz="America/New_York", name="Date"))
    meta = dict(zip(session.META_FIELDS, ("QQQ", "USD", "ETF", "America/New_York", "1d")))
    return frame, meta


@pytest.fixture
def offline(tmp_path, monkeypatch):
    root = tmp_path/"research"; root.mkdir()
    proposal = session.plan(DAY, AT, str(root), context_sha256="a"*64, library_version=metadata.version("yfinance"))
    calls = []
    frame, meta = feed()
    monkeypatch.setattr(session, "_now", lambda: datetime.fromisoformat(AT)+timedelta(minutes=1))
    def fetch(p, on_frame):
        calls.append(deepcopy(p)); on_frame(frame); return deepcopy(meta)
    monkeypatch.setattr(session, "_fetch", fetch)
    monkeypatch.setattr(session, "_run_worker", session.worker)
    return proposal, root, calls, frame, meta


def apply(proposal):
    return session.acquire(proposal, apply=True, expected_plan_sha256=proposal["sha256"])


def directory(offline):
    proposal, root, *_ = offline
    return root/session.SUBDIRECTORY/proposal["sha256"]


def test_historical_one_day_plan_dry_run_has_no_io(offline, monkeypatch):
    proposal, root, calls, *_ = offline
    def forbid(*a, **k): pytest.fail("dry run must not connect")
    monkeypatch.setattr(socket, "socket", forbid)
    monkeypatch.setattr(sqlite3, "connect", forbid)
    result = session.acquire(proposal)
    assert result["status"] == "DRY_RUN" and not calls and list(root.iterdir()) == []
    p = proposal["payload"]
    assert p["session"] == DAY and p["review_completed_session"] == "2026-10-30"
    assert p["history_options"]["end"] == "2026-10-22"
    assert p["history_options"]["auto_adjust"] is p["history_options"]["repair"] is False


@pytest.mark.parametrize("day", ["2026-10-24", "2026-11-02", "2024-01-02", "2026-1-01"])
def test_bad_or_future_or_overwide_session_refused(offline, day):
    _, root, calls, *_ = offline
    with pytest.raises(ValueError): session.plan(day, AT, str(root), context_sha256="a"*64, library_version="1.2.0")
    assert not calls


def test_exact_saved_plan_and_freshness_library_precede_files_and_fetch(offline, monkeypatch):
    proposal, root, calls, *_ = offline
    with pytest.raises(ResearchError, match="EXACT_PLAN"): session.acquire(proposal, apply=True)
    altered = deepcopy(proposal); altered["payload"]["ticker"] = "SPY"; altered["sha256"] = digest(altered["payload"])
    with pytest.raises(ResearchError, match="PLAN_CHANGED"): apply(altered)
    monkeypatch.setattr(session, "_now", lambda: datetime.fromisoformat(AT)+timedelta(hours=2))
    with pytest.raises(ResearchError, match="REVIEW_EXPIRED"): apply(proposal)
    monkeypatch.setattr(session, "_now", lambda: datetime.fromisoformat(AT)-timedelta(seconds=1))
    with pytest.raises(ResearchError, match="REVIEW_EXPIRED"): apply(proposal)
    monkeypatch.setattr(session, "_now", lambda: datetime.fromisoformat(AT))
    monkeypatch.setattr(session.metadata, "version", lambda _: "changed")
    with pytest.raises(ResearchError, match="LIBRARY_CHANGED"): apply(proposal)
    assert not calls and list(root.iterdir()) == []


def test_plan_hash_binds_json_boolean_types_even_when_python_values_compare_equal(offline):
    proposal, root, calls, *_ = offline
    altered = deepcopy(proposal)
    altered["payload"]["history_options"]["auto_adjust"] = 0
    assert altered == proposal and digest(altered["payload"]) != proposal["sha256"]
    with pytest.raises(ResearchError, match="PLAN_CHANGED"): apply(altered)
    altered["sha256"] = digest(altered["payload"])
    with pytest.raises(ResearchError, match="PLAN_CHANGED"): apply(altered)
    assert not calls and list(root.iterdir()) == []


def test_lossless_frame_options_clock_and_reuse_without_another_fetch(offline, monkeypatch):
    proposal, root, calls, frame, meta = offline
    before = frame.copy(deep=True)
    result = apply(proposal); path = directory(offline)
    assert result["status"] == "VERIFIED_RETROSPECTIVE_SESSION" and not result["reused"]
    assert len(calls) == 1 and calls[0]["history_options"] == proposal["payload"]["history_options"]
    raw = json.loads((path/"frame.json").read_bytes())
    assert raw["index"] == [frame.index[0].isoformat()] and raw["index_timezone"] == "America/New_York"
    close = raw["rows"][0][raw["columns"].index("Close")]
    assert float.fromhex(close["float_hex"]) == frame["Close"].iloc[0]
    pd.testing.assert_frame_equal(before, frame)
    receipt = json.loads((path/"receipt.json").read_bytes())
    assert receipt["history_calls"] == receipt["metadata_accesses"] == 1 and receipt["sdk_internal_request_count"] is None
    assert receipt["worker_retries"] == 0
    assert receipt["raw_http_captured"] is receipt["cache_contents_archived"] is False
    assert receipt["source_authenticity_certified"] is receipt["original_row_repair_certified"] is False
    assert session.inspect_artifact(path, proposal["sha256"], expected_receipt_sha256=result["receipt_sha256"])["row"] == result["row"]
    pins = {p.name: p.read_bytes() for p in path.iterdir()}
    monkeypatch.setattr(session, "_now", lambda: datetime.fromisoformat(AT)+timedelta(days=2))
    again = apply(proposal)
    assert again["reused"] and not again["network_calls"] and len(calls) == 1
    assert pins == {p.name: p.read_bytes() for p in path.iterdir()}


def test_numeric_parity_with_unchanged_v1_for_same_completed_session(offline):
    _, root, *_ = offline
    frame, meta = feed("2026-10-30")
    p = session.plan("2026-10-30", AT, str(root), context_sha256="a"*64, library_version="1.2.0")
    new = session.normalize_snapshot(session.snapshot_frame(frame), meta, p["payload"])
    old = legacy.normalize(frame, meta, legacy.plan("2026-10-30", "2026-10-30", AT))[0]
    assert new == old


@pytest.mark.parametrize("change", ["empty", "duplicate", "date", "naive", "nan", "inf", "optional_nan", "split", "missing", "currency", "timezone", "granularity"])
def test_invalid_provider_frame_is_preserved_when_possible_but_never_completed(offline, monkeypatch, change):
    proposal, root, calls, frame, meta = offline
    if change == "empty": frame = frame.iloc[:0]
    elif change == "duplicate": frame = pd.concat([frame, frame])
    elif change == "date": frame.index = pd.DatetimeIndex(["2026-10-22"], tz="America/New_York")
    elif change == "naive": frame.index = frame.index.tz_localize(None)
    elif change == "nan": frame.iloc[0, frame.columns.get_loc("Close")] = float("nan")
    elif change == "inf": frame.iloc[0, frame.columns.get_loc("Adj Close")] = float("inf")
    elif change == "optional_nan": frame.iloc[0, frame.columns.get_loc("Open")] = float("nan")
    elif change == "split": frame.iloc[0, frame.columns.get_loc("Stock Splits")] = 2
    elif change == "missing": frame = frame.drop(columns=["Adj Close"])
    elif change == "currency": meta["currency"] = "CAD"
    elif change == "timezone": meta["exchangeTimezoneName"] = "Asia/Tokyo"
    else: meta["dataGranularity"] = "1h"
    def fetch(p, callback): calls.append(1); callback(frame); return meta
    monkeypatch.setattr(session, "_fetch", fetch)
    with pytest.raises(ValueError): apply(proposal)
    path = directory(offline)
    assert path.is_dir() and not (path/"complete.json").exists() and len(calls) == 1
    assert (path/"failure.json").exists()
    with pytest.raises((ValueError, OSError)): apply(proposal)
    assert len(calls) == 1  # Incomplete attempts never silently refetch.


def test_metadata_failure_keeps_frame_before_access_error_and_omits_exception(offline, monkeypatch):
    proposal, _, calls, frame, _ = offline
    def fail(p, callback):
        calls.append(1); callback(frame); raise ValueError("token-cookie-private-url")
    monkeypatch.setattr(session, "_fetch", fail)
    with pytest.raises(ValueError): apply(proposal)
    path = directory(offline)
    assert (path/"frame.json").exists() and not (path/"metadata.json").exists()
    assert b"token-cookie" not in (path/"failure.json").read_bytes()


@pytest.mark.parametrize("name", ["frame.json", "metadata.json", "normalized.json", "prices.csv", "receipt.json", "request.json", "complete.json"])
def test_any_artifact_byte_tamper_blocks_reuse_without_network(offline, name):
    proposal, _, calls, *_ = offline
    original = apply(proposal); path = directory(offline)
    target = path/name; target.write_bytes(target.read_bytes()+b" ")
    with pytest.raises(ValueError): session.inspect_artifact(path, proposal["sha256"], expected_receipt_sha256=original["receipt_sha256"])
    with pytest.raises(ValueError): apply(proposal)
    assert len(calls) == 1


def test_rehashing_tampered_normalized_data_still_fails_frame_replay(offline):
    proposal, *_ = offline; apply(proposal); path = directory(offline)
    row = json.loads((path/"normalized.json").read_bytes()); row["close"] = 777.
    (path/"normalized.json").write_bytes(encode(row))
    receipt = json.loads((path/"receipt.json").read_bytes())
    receipt["file_sha256"]["normalized.json"] = __import__("hashlib").sha256(encode(row)).hexdigest()
    (path/"receipt.json").write_bytes(encode(receipt))
    (path/"complete.json").write_bytes(encode({"receipt_sha256": digest(receipt)}))
    with pytest.raises(ResearchError, match="NORMALIZATION_CHANGED"): session.inspect_artifact(path, proposal["sha256"])


def test_worker_timeout_kills_child_and_discards_all_logs(offline, monkeypatch):
    proposal, _, calls, *_ = offline
    operations = []
    class Process:
        def wait(self, timeout):
            operations.append(("wait", timeout))
            if timeout == session.WORKER_SECONDS: raise subprocess.TimeoutExpired("private-url", timeout)
            return -1
        def kill(self): operations.append(("kill",))
    def popen(args, **kwargs):
        assert "-I" in args and kwargs["stdout"] == kwargs["stderr"] == subprocess.DEVNULL
        assert not any(k.startswith("CHRONOS_") for k in kwargs["env"])
        return Process()
    monkeypatch.setattr(session, "_run_worker", _REAL_RUN_WORKER)
    monkeypatch.setattr(session.subprocess, "Popen", popen)
    with pytest.raises(ResearchError, match="WORKER_TIMEOUT"): apply(proposal)
    assert operations == [("wait", 30), ("kill",), ("wait", 5)] and not calls
    assert b"private-url" not in (directory(offline)/"failure.json").read_bytes()


_REAL_RUN_WORKER = session._run_worker


def test_real_isolated_worker_rejects_changed_request_before_provider_or_files(offline):
    proposal, root, calls, *_ = offline
    path = directory(offline); path.mkdir(parents=True)
    (path/"request.json").write_bytes(encode({"plan": proposal, "producer": session._code()}))
    before = {p.name: p.read_bytes() for p in path.iterdir()}
    result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(session.ROOT/"research_session_worker.py"), str(path), "0"*64],
        capture_output=True, timeout=10)
    assert result.returncode == 1 and result.stdout == result.stderr == b""
    assert before == {p.name: p.read_bytes() for p in path.iterdir()} and not calls


def test_isolated_artifact_inspection_with_db_and_sockets_denied(offline):
    proposal, *_ = offline; result = apply(proposal); path = directory(offline)
    code = "import sys,ssl,socket,sqlite3;sys.path.insert(0,sys.argv[1]);\n" + \
        "def deny(*a,**k):raise AssertionError('IO forbidden')\n" + \
        "socket.socket=deny;sqlite3.connect=deny\n" + \
        "from research_session_acquisition import inspect_artifact\n" + \
        "r=inspect_artifact(sys.argv[2],sys.argv[3],read_at='2026-11-03T00:00:00+00:00');assert r['receipt_sha256']==sys.argv[4]\n"
    child = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-c", code,
                            str(session.ROOT), str(path), proposal["sha256"], result["receipt_sha256"]], capture_output=True, timeout=10)
    assert child.returncode == 0, child.stderr.decode()


def test_cli_saved_plan_and_inspection_only_show_safe_summary(offline, tmp_path, capsys):
    proposal, root, calls, *_ = offline
    file = tmp_path/"plan.json"; file.write_bytes(encode(proposal))
    assert cli.main(["--plan", str(file)]) == 0
    shown = json.loads(capsys.readouterr().out)
    assert shown["status"] == "DRY_RUN" and str(root) not in json.dumps(shown) and not calls
    assert cli.main(["--plan", str(file), "--apply", "--expected-plan-sha256", proposal["sha256"]]) == 0
    shown = json.loads(capsys.readouterr().out)
    assert "row" not in shown and "research_root" not in shown
    assert cli.main(["--inspect-directory", str(directory(offline)), "--expected-plan-sha256", proposal["sha256"],
                     "--expected-receipt-sha256", shown["receipt_sha256"]]) == 0
    assert len(calls) == 1


def test_cli_invalid_approval_missing_root_and_no_implicit_live_apply(offline, capsys):
    proposal, root, calls, *_ = offline
    assert cli.main(["--session", DAY, "--research-root", str(root), "--context-sha256", "a"*64, "--apply"]) == 1
    assert cli.main(["--session", DAY, "--context-sha256", "a"*64]) == 1
    assert "UNAVAILABLE" in capsys.readouterr().out and not calls
    assert list(root.iterdir()) == []


def test_sdk_options_local_cache_and_frame_capture_before_metadata(offline, monkeypatch, tmp_path):
    proposal, _, calls, frame, meta = offline
    operations = []
    class Ticker:
        def __init__(self, symbol): assert symbol == "QQQ"
        def history(self, **options):
            assert options == proposal["payload"]["history_options"]
            operations.append("history")
            class Cached:
                @property
                def _history_metadata(self):
                    assert (directory(offline)/"frame.json").is_file()
                    operations.append("metadata")
                    return {**meta, "private_cookie": "must-not-archive"}
            self._price_history = Cached()
            return frame
        @property
        def history_metadata(self):
            pytest.fail("public metadata getter may fetch extra history")
    import tempfile
    local_cache = tmp_path/"local-sdk-cache"
    monkeypatch.setattr(tempfile, "mkdtemp", lambda **_: str(local_cache))
    fake_sdk = SimpleNamespace(Ticker=Ticker, set_tz_cache_location=lambda path: operations.append(("cache", path)))
    monkeypatch.setitem(sys.modules, "yfinance", fake_sdk)
    monkeypatch.setattr(session, "_fetch", _REAL_FETCH)
    apply(proposal)
    assert operations == [("cache", str(local_cache)), "history", "metadata"]
    assert not calls
    assert all(b"must-not-archive" not in p.read_bytes() for p in directory(offline).iterdir())


_REAL_FETCH = session._fetch


def test_missing_cached_sdk_metadata_never_falls_back_to_network_getter(offline, monkeypatch):
    proposal, _, calls, frame, _ = offline
    class Ticker:
        def __init__(self, symbol): self._price_history = None
        def history(self, **options): calls.append(1); return frame
        @property
        def history_metadata(self): pytest.fail("implicit wider history request forbidden")
    fake = SimpleNamespace(Ticker=Ticker, set_tz_cache_location=lambda _: None)
    monkeypatch.setitem(sys.modules, "yfinance", fake)
    monkeypatch.setattr(session, "_fetch", _REAL_FETCH)
    with pytest.raises(ResearchError, match="CACHED_METADATA_UNAVAILABLE"): apply(proposal)
    assert (directory(offline)/"frame.json").exists() and len(calls) == 1
    with pytest.raises(ResearchError): apply(proposal)
    assert len(calls) == 1


def test_incomplete_reserved_directory_never_starts_second_worker(offline, monkeypatch):
    proposal, _, calls, *_ = offline
    def first_worker(path, request_sha):
        with pytest.raises((OSError, ResearchError)): apply(proposal)
        assert not calls
        session.worker(path, request_sha)
    monkeypatch.setattr(session, "_run_worker", first_worker)
    apply(proposal)
    assert len(calls) == 1


def test_redirected_root_refused_without_fetch(offline, monkeypatch, tmp_path):
    proposal, root, calls, *_ = offline
    # Portable check of a redirect reported by the OS, without creating real links.
    original = Path.is_junction
    monkeypatch.setattr(Path, "is_junction", lambda path: path == root or original(path))
    with pytest.raises(ResearchError, match="REDIRECTED_PATH"): apply(proposal)
    assert not calls and list(root.iterdir()) == []

"""Synthetic probe/CLI tests: no credentials, account, network or private file IO."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from pathlib import PureWindowsPath
from types import SimpleNamespace
import subprocess

import pytest

import probe_broker_readonly as probe


OUTPUT = r"D:\chronos-data\record-rehearsals\synthetic_probe"
SECRET = "SYNTHETIC_PRIVATE_KEY_VALUE"
ACCOUNT_NO = "SYNTHETIC_PRIVATE_ACCOUNT"
CREDS = {name: {"client_id": SECRET, "client_secret": SECRET} for name in ("meritz", "toss")}


def response(data):
    return {"data": deepcopy(data), "headers": {}, "http_status": 200,
            "read_at": "2026-11-06T00:00:00Z", "raw_body_utf8": json.dumps(data)}


class Harness:
    def __init__(self, *, accounts=1, fail=None):
        self.accounts, self.fail = accounts, fail
        self.calls, self.saved, self.factories, self.closed, self.loads = [], {}, [], [], []

    def load(self, path):
        self.loads.append(path)
        return deepcopy(CREDS)

    def write(self, directory, filename, payload):
        assert directory == OUTPUT
        assert filename not in self.saved
        self.saved[filename] = deepcopy(payload)

    def factory(self, provider, credential, **limits):
        self.factories.append((provider, deepcopy(credential), limits))
        harness = self

        class Session:
            def close(self):
                harness.closed.append(provider)

            def call(self, path, params, *, headers=None):
                harness.calls.append((provider, path, deepcopy(params), deepcopy(headers)))
                if harness.fail == provider:
                    raise RuntimeError(SECRET)
                if provider == "meritz":
                    data = ({"aset_vltn_amt": "0"} if path.endswith("valuation") else [])
                    return response({"rsp_cd": "5766", "tr_cont": "0", "data": data})
                if path.endswith("accounts"):
                    return response({"result": [
                        {"accountSeq": index + 1, "accountNo": ACCOUNT_NO + str(index),
                         "accountType": "BROKERAGE"} for index in range(harness.accounts)]})
                if path.endswith("holdings"):
                    return response({"result": {"items": [], "totalPurchaseAmount": {},
                                     "marketValue": {}, "profitLoss": {}, "dailyProfitLoss": {}}})
                if path.endswith("buying-power"):
                    return response({"result": {"currency": params["currency"], "cashBuyingPower": "12345"}})
                key = "transactions" if path.endswith("transactions") else "orders"
                return response({"result": {key: [], "hasNext": False, "nextCursor": None}})

        return Session()

    def run(self, **kwargs):
        return probe.run_probe(OUTPUT, load=self.load, session_factory=self.factory, write=self.write, **kwargs)


def test_both_providers_work_with_explicit_all_and_private_evidence_only(capsys):
    h = Harness(accounts=2)
    today = datetime.now(timezone(timedelta(hours=9))).date()
    result = h.run(all_toss_accounts=True, from_date=(today - timedelta(days=30)).isoformat(),
                   to_date=(today + timedelta(days=7)).isoformat())
    assert result["status"] == "READS_OBSERVED"
    assert result["complete"] is False
    assert result["settled_cash_certified"] is False
    assert result["historical_coverage_certified"] is False
    assert result["providers"]["toss"]["selected_account_count"] == 2
    assert result["providers"]["toss"]["snapshots_written"] == 2
    assert h.closed == ["meritz", "toss"]
    assert len(h.loads) == 1
    assert h.loads[0] == probe.broker_credentials.credential_path()
    for _, _, limits in h.factories:
        assert limits == {"max_calls": 20, "max_total_bytes": 4_000_000, "max_seconds": 90.0}
    encoded = json.dumps(result)
    assert SECRET not in encoded and ACCOUNT_NO not in encoded
    assert "cashBuyingPower" not in encoded and "accountSeq" not in encoded
    assert capsys.readouterr().out == ""
    assert h.saved["account_bindings.json"]["toss"] == [
        {"alias": "T01", "account_seq": 1}, {"alias": "T02", "account_seq": 2}]
    assert "meritz_get_001.json" in h.saved and "toss_get_001.json" in h.saved
    assert ACCOUNT_NO in json.dumps(h.saved["toss_discovery.json"])


def test_without_all_flag_only_discovers_and_never_selects_first():
    h = Harness(accounts=2)
    result = h.run()
    summary = result["providers"]["toss"]
    assert summary["status"] == "ACCOUNTS_ONLY"
    assert summary["account_selection_required"] is True
    assert summary["selected_account_count"] == 0
    assert [path for provider, path, _, _ in h.calls if provider == "toss"] == ["/api/v1/accounts"]
    assert "account_bindings.json" not in h.saved


def test_more_than_five_accounts_does_not_silently_select_first_five():
    h = Harness(accounts=6)
    summary = h.run(all_toss_accounts=True)["providers"]["toss"]
    assert summary["selected_account_count"] == 0
    assert "PROBE_TOSS_ACCOUNT_LIMIT" in summary["error_codes"]
    assert len([row for row in h.calls if row[0] == "toss"]) == 1


@pytest.mark.parametrize("failed,successful", [("meritz", "toss"), ("toss", "meritz")])
def test_provider_failure_preserves_other_and_hides_unknown_exception(failed, successful):
    h = Harness(fail=failed)
    result = h.run(all_toss_accounts=True)
    assert result["status"] == "PARTIAL"
    assert result["providers"][successful]["read_access_observed"] is True
    assert result["providers"][failed]["status"] == "FAILED"
    assert SECRET not in json.dumps(result)
    assert h.closed == ["meritz", "toss"]
    assert "probe_result.json" in h.saved


def test_loader_failure_never_constructs_session_or_prints_exception():
    h = Harness()

    def load(path):
        raise RuntimeError(SECRET)

    result = probe.run_probe(OUTPUT, load=load, session_factory=h.factory, write=h.write)
    assert result["error_codes"] == ["INTERNAL_FAILURE"]
    assert not h.factories and not h.calls
    assert SECRET not in json.dumps(result)


def test_initial_storage_failure_does_not_load_credentials():
    h = Harness()

    def write(*args):
        raise OSError(SECRET)

    result = probe.run_probe(OUTPUT, load=h.load, session_factory=h.factory, write=write)
    assert result["error_codes"] == ["PROBE_STORAGE_FAILED"]
    assert not h.loads and not h.factories


def test_mid_probe_storage_failure_stops_subsequent_network_and_preserves_previous():
    h = Harness()

    def write(directory, filename, payload):
        if filename == "meritz_get_002.json":
            raise OSError(SECRET)
        h.write(directory, filename, payload)

    result = probe.run_probe(OUTPUT, load=h.load, session_factory=h.factory, write=write)
    assert len(h.calls) == 2
    assert "meritz_get_001.json" in h.saved
    assert "PROBE_STORAGE_FAILED" in result["error_codes"]
    assert h.closed == ["meritz"]


@pytest.mark.parametrize("directory", [
    r"C:\chronos-data\record-rehearsals\child", r"D:\chronos-data\child",
    r"D:\chronos-data\record-rehearsals", r"D:\chronos-data\record-rehearsals\a\b",
    r"D:\chronos-data\record-rehearsals\..\escape", r"relative\child",
    r"\\server\share\child", r"D:\chronos-data\record-rehearsals\child.json",
])
def test_bad_output_is_rejected_before_any_dependency(directory):
    h = Harness()
    result = probe.run_probe(directory, load=h.load, session_factory=h.factory, write=h.write)
    assert result["error_codes"] == ["PROBE_OUTPUT_PATH"]
    assert not h.saved and not h.loads


def test_invalid_range_is_not_echoed_or_allowed_to_load_credentials():
    h = Harness()
    result = h.run(from_date=SECRET)
    assert result["error_codes"] == ["PROBE_RANGE_INVALID"]
    assert SECRET not in json.dumps(result)
    assert not h.saved and not h.loads


def test_supervisor_uses_hard_timeout_and_whitelists_worker_stdout(monkeypatch, capsys):
    worker = probe._summary(probe.DEFAULT_FROM, probe.DEFAULT_TO)
    worker["providers"]["toss"].update(status="ACCOUNTS_ONLY", read_access_observed=True, account_count=1)
    worker["private_account"] = ACCOUNT_NO
    worker["providers"]["toss"]["private_token"] = SECRET
    calls = []

    def run(command, **kwargs):
        calls.append((command, kwargs))
        return SimpleNamespace(returncode=0, stdout=json.dumps(worker), stderr=SECRET)

    monkeypatch.setattr(probe.subprocess, "run", run)
    monkeypatch.setenv("SYNTHETIC_BROKER_SECRET", SECRET)
    assert probe.main(["--output-dir", OUTPUT, "--all-toss-accounts"]) == 0
    stdout = capsys.readouterr().out
    assert SECRET not in stdout and ACCOUNT_NO not in stdout
    assert calls[0][1]["timeout"] == 240
    assert "SYNTHETIC_BROKER_SECRET" not in calls[0][1]["env"]
    assert "--worker" in calls[0][0] and "--all-toss-accounts" in calls[0][0]
    assert SECRET not in json.dumps(calls)


def test_timeout_preserves_partial_evidence_and_writes_only_safe_summary(monkeypatch, capsys):
    saved = []

    def run(*args, **kwargs):
        raise subprocess.TimeoutExpired("redacted-command", 240, output=SECRET, stderr=ACCOUNT_NO)

    class Writer:
        def __init__(self, **kwargs):
            assert kwargs == {"allow_existing": True}

        def __call__(self, directory, filename, payload):
            saved.append((directory, filename, deepcopy(payload)))

    monkeypatch.setattr(probe.subprocess, "run", run)
    monkeypatch.setattr(probe, "_PrivateWriter", Writer)
    assert probe.main(["--output-dir", OUTPUT]) == 2
    stdout = capsys.readouterr().out
    assert "PROBE_WORKER_TIMEOUT" in stdout
    assert SECRET not in stdout and ACCOUNT_NO not in stdout
    assert saved[0][1] == "probe_timeout.json"


def test_argument_errors_do_not_echo_unrecognized_arguments(monkeypatch, capsys):
    assert probe.main(["--secret-argument", SECRET]) == 2
    captured = capsys.readouterr()
    assert SECRET not in captured.out + captured.err
    assert "PROBE_ARGUMENTS_INVALID" in captured.out


def test_public_projection_never_passes_through_unknown_error_strings():
    value = probe._summary(probe.DEFAULT_FROM, probe.DEFAULT_TO)
    value["error_codes"] = [SECRET]
    value["providers"]["meritz"]["error_codes"] = [ACCOUNT_NO]
    clean = probe._public(value, probe.DEFAULT_FROM, probe.DEFAULT_TO)
    assert clean["error_codes"] == ["INTERNAL_FAILURE"]
    assert SECRET not in json.dumps(clean) and ACCOUNT_NO not in json.dumps(clean)


@pytest.mark.parametrize("suffix", sorted(probe.SAFE_ERROR_CODES))
def test_known_http_suffix_diagnostics_survive_whitelist(suffix):
    assert probe._code("BROKER_HTTP_403_" + suffix) == "BROKER_HTTP_403_" + suffix
    assert probe._code("BROKER_HTTP_403_" + SECRET) == "INTERNAL_FAILURE"

"""Isolated scenario tests reproducing 2026-12-22~23 broker failures, recovery,
ledger safety, cash/action error distinction, and grouped Telegram alerts.

No production DB writes, no live network calls, no real alerts.
"""
from contextlib import nullcontext
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
from types import SimpleNamespace

import pytest
from requests.exceptions import ConnectTimeout, ReadTimeout, SSLError

import analyzers.execution_feasibility as feasibility
import analyzers.exposure as exposure
import analyzers.period_analytics as period_analytics
import analyzers.portfolio_risk_budget as risk_budget
import broker_collection_state as collection_state
import broker_ledger_worker as ledger_worker
import broker_meritz_api_source as meritz_api
import broker_monitor
from broker_collection_plan import CHECKPOINT, KST
from broker_readonly_transport import BrokerReadError, ReadOnlySession
from research_observations import digest
import run_broker_collection as runner
import server_monitor as monitor
import server_notifications as notify
from tests.test_broker_readonly_transport import CREDS, Response
from tests.test_meritz_api_settlement import ACCOUNT as MERITZ_ACCOUNT, history as meritz_sample_history
from tests.test_platform_broker_trades import ACCOUNT, OWNER, REVIEW, reviewed, verify

NOW_UTC = datetime(2026, 12, 22, 0, 52, 37, tzinfo=timezone.utc)
ACCOUNT_PIN = "a" * 64


# ---------------------------------------------------------------------------
# 1. Transport timeouts, bounded retries, token refresh, and safe diagnostics
# ---------------------------------------------------------------------------

def test_read_timeout_on_get_retries_once_and_recovers():
    now = [0.0]
    calls = []

    def sender(method, url, **kwargs):
        calls.append((method, now[0], kwargs["timeout"]))
        if method == "POST":
            return Response({"access_token": "PRIVATE_TOKEN", "expires_in": 3600})
        if len(calls) == 2:
            raise ReadTimeout("PRIVATE_GATEWAY_TIMEOUT")
        return Response({"rsp_cd": "5820", "tr_cont": "0", "data": []})

    def sleep(seconds):
        now[0] += seconds

    session = ReadOnlySession("meritz", CREDS, sender=sender, clock=lambda: now[0], sleep=sleep, retry_connect=True)
    result = session.call("/forex/v1/exchanges/history", {"iqry_sta_date": "20261215", "iqry_fin_date": "20261221"})
    assert result["http_status"] == 200
    assert [(m, t) for m, t, _ in calls] == [("POST", 0.0), ("GET", 0.3), ("GET", 3.3)]
    assert calls[0][2] == (5.0, 12.0)


def test_repeated_read_timeout_stops_after_one_retry_with_safe_code():
    now = [0.0]
    calls = []

    def sender(method, url, **kwargs):
        calls.append(method)
        if method == "POST":
            return Response({"access_token": "PRIVATE_TOKEN", "expires_in": 3600})
        raise ReadTimeout("PRIVATE_SECRET_TIMEOUT")

    session = ReadOnlySession("meritz", CREDS, sender=sender, clock=lambda: now[0],
                              sleep=lambda s: now.__setitem__(0, now[0] + s), retry_connect=True)
    with pytest.raises(BrokerReadError) as exc:
        session.call("/forex/v1/exchanges/history", {"iqry_sta_date": "20261215", "iqry_fin_date": "20261221"})
    assert str(exc.value) == "BROKER_READ_TIMEOUT"
    assert "PRIVATE" not in str(exc.value)
    assert calls == ["POST", "GET", "GET"]


def test_transient_503_on_get_retries_once_while_rate_limit_never_retries():
    now = [0.0]
    calls = []

    def sender_503(method, url, **kwargs):
        calls.append(method)
        if method == "POST":
            return Response({"access_token": "PRIVATE_TOKEN", "expires_in": 3600})
        if len(calls) == 2:
            return Response({"message": "PRIVATE_503"}, status=503)
        return Response({"rsp_cd": "5820", "tr_cont": "0", "data": []})

    session = ReadOnlySession("meritz", CREDS, sender=sender_503, clock=lambda: now[0],
                              sleep=lambda s: now.__setitem__(0, now[0] + s), retry_connect=True)
    assert session.call("/accounts/v1/me/overseas/currencies", {})["http_status"] == 200
    assert calls == ["POST", "GET", "GET"]

    rate_calls = []

    def sender_429(method, url, **kwargs):
        rate_calls.append(method)
        if method == "POST":
            return Response({"rsp_cd": "EGW00133", "rsp_msg": "PRIVATE"}, status=500)
        return Response({}, status=429)

    limited = ReadOnlySession("meritz", CREDS, sender=sender_429, retry_connect=True)
    with pytest.raises(BrokerReadError) as exc:
        limited.call("/accounts/v1/me/overseas/currencies", {})
    assert str(exc.value) == "BROKER_HTTP_500_EGW00133"
    assert rate_calls == ["POST"]
    assert limited.auth_error == "BROKER_HTTP_500_EGW00133"


def test_token_read_timeout_caches_auth_error_and_distinguishes_tls_error():
    calls = []

    def sender_timeout(method, url, **kwargs):
        calls.append(method)
        raise ReadTimeout("PRIVATE")

    session = ReadOnlySession("meritz", CREDS, sender=sender_timeout, retry_connect=True)
    with pytest.raises(BrokerReadError, match="BROKER_READ_TIMEOUT"):
        session.call("/forex/v1/exchanges/history", {})
    with pytest.raises(BrokerReadError, match="BROKER_READ_TIMEOUT"):
        session.call("/accounts/v1/me/overseas/currencies", {})
    assert calls == ["POST"]

    tls_session = ReadOnlySession("meritz", CREDS, sender=lambda *a, **k: (_ for _ in ()).throw(SSLError("PRIVATE")))
    with pytest.raises(BrokerReadError, match="BROKER_TLS_FAILED"):
        tls_session.call("/accounts/v1/me/overseas/currencies", {})


def test_mid_session_meritz_egw00123_refreshes_token_once_only():
    now = [0.0]
    calls = []

    def sender(method, url, **kwargs):
        calls.append((method, kwargs.get("headers", {}).get("Authorization")))
        if method == "POST":
            token = "TOK1" if len([c for c in calls if c[0] == "POST"]) == 1 else "TOK2"
            return Response({"access_token": token, "expires_in": 3600})
        if kwargs["headers"]["Authorization"] == "Bearer TOK1":
            return Response({"rsp_cd": "EGW00123", "rsp_msg": "PRIVATE"}, status=500)
        return Response({"rsp_cd": "5766", "tr_cont": "0", "data": []})

    session = ReadOnlySession("meritz", CREDS, sender=sender, clock=lambda: now[0],
                              sleep=lambda s: now.__setitem__(0, now[0] + s), retry_connect=True)
    assert session.call("/accounts/v1/me/overseas/currencies", {})["http_status"] == 200
    assert calls == [("POST", None), ("GET", "Bearer TOK1"), ("POST", None), ("GET", "Bearer TOK2")]

    # Repeated EGW00123 must never loop infinitely.
    loop_calls = []

    def always_expired(method, url, **kwargs):
        loop_calls.append(method)
        if method == "POST":
            return Response({"access_token": "TOK", "expires_in": 3600})
        return Response({"rsp_cd": "EGW00123"}, status=500)

    bounded = ReadOnlySession("meritz", CREDS, sender=always_expired, clock=lambda: now[0],
                              sleep=lambda s: now.__setitem__(0, now[0] + s), retry_connect=True)
    with pytest.raises(BrokerReadError, match="BROKER_HTTP_500_EGW00123"):
        bounded.call("/accounts/v1/me/overseas/currencies", {})
    assert loop_calls == ["POST", "GET", "POST", "GET"]


# ---------------------------------------------------------------------------
# 2. run_once partial failure vs repeated/auth failure isolation
# ---------------------------------------------------------------------------

def _make_run_state(tmp_path, resources, last_day="2026-12-20"):
    cred_pin = "c" * 64
    requests = []
    for res in resources:
        provider = res.split(".")[0]
        acct_pin = runner.account_scope_pin(provider, cred_pin, account_seq="1" if provider == "toss" else None)
        scope = {"resource": res, "account_scope_sha256": acct_pin, "source_sha256": runner.source_scope_pin(res)}
        cp = None
        if not res.endswith((".cash", ".holdings")):
            cp = {
                "contract": CHECKPOINT, "scope": scope, "coverage_start": "2026-12-01",
                "last_covered_day": last_day, "evidence_sha256": "e" * 64,
                "previous_checkpoint_sha256": None, "plan_sha256": None, "completion_sha256": None,
            }
        requests.append({"scope": scope, "checkpoint": cp,
                         "expected_checkpoint_sha256": None if cp is None else digest(cp)})
    return collection_state.CollectionState(tmp_path / "seed.json", "s" * 64, cred_pin, requests, None)


def _setup_run_once_env(monkeypatch, tmp_path, session_factory):
    evidence_root = tmp_path / "evidence"
    evidence_root.mkdir()
    written = {}

    class FakeWriter:
        def __call__(self, folder, name, payload):
            path = tmp_path / "evidence" / folder.split("\\")[-1].split("/")[-1] / name
            path.parent.mkdir(parents=True, exist_ok=True)
            raw = (json.dumps(payload, sort_keys=True) + "\n").encode("utf-8")
            path.write_bytes(raw)
            written[name] = payload

    monkeypatch.setattr(runner, "_PrivateWriter", FakeWriter)
    monkeypatch.setattr(runner, "_read", lambda path, limit=0, inherited=True: path.read_bytes())
    monkeypatch.setattr(runner, "_no_links", lambda path: None)
    monkeypatch.setattr(runner, "_verify_acl", lambda path: None)
    monkeypatch.setattr(runner, "commit_state", lambda *a, **k: None)
    monkeypatch.setattr(runner, "ReadOnlySession", session_factory)
    monkeypatch.setattr(runner.time, "sleep", lambda _: None)
    return evidence_root, written


def test_single_meritz_resource_transient_failure_does_not_defer_other_meritz_resources(monkeypatch, tmp_path):
    now = datetime(2026, 12, 22, 10, 20, tzinfo=KST)
    state = _make_run_state(tmp_path, ["meritz.fx", "meritz.transactions", "meritz.cash"])

    class PartialMeritzSession:
        def __init__(self, provider, cred, **kwargs):
            self.auth_error = None
            self.calls = []

        def call(self, path, params, *, headers=None):
            self.calls.append(path)
            if path == "/forex/v1/exchanges/history":
                raise BrokerReadError("BROKER_READ_TIMEOUT")
            return {
                "http_status": 200, "headers": {}, "read_at": "2026-12-22T01:20:05Z",
                "data": {"rsp_cd": "5820" if "transactions" in path else "5766", "tr_cont": "0", "data": []},
            }

        def close(self):
            pass

    evidence_root, written = _setup_run_once_env(monkeypatch, tmp_path, PartialMeritzSession)
    launch = ("c" * 64, {"meritz": CREDS}, {}, {}, set(), {})
    res = runner.run_once(state, object(), now=now, evidence_root=evidence_root, launch=launch)
    assert res["status"] == "PARTIAL"
    assert res["complete_windows"] == 2 and res["window_count"] == 3
    w1 = written["window_01.json"]["source_reply"]
    assert w1["status"] == "FAILED"
    assert w1["result"]["transport_error_codes"] == ["BROKER_READ_TIMEOUT"]
    assert written["window_02.json"]["source_reply"]["status"] == "COMPLETE"
    assert written["window_03.json"]["source_reply"]["status"] == "COMPLETE"


def test_meritz_auth_failure_or_repeated_failure_defers_remaining_meritz_while_toss_succeeds(monkeypatch, tmp_path):
    now = datetime(2026, 12, 22, 10, 20, tzinfo=KST)
    state = _make_run_state(tmp_path, ["meritz.fx", "meritz.overseas_orders", "meritz.cash", "toss.cash"])
    meritz_calls = []

    class FakeSession:
        def __init__(self, provider, cred, **kwargs):
            self.provider = provider
            self.auth_error = None

        def call(self, path, params, *, headers=None):
            if self.provider == "meritz":
                meritz_calls.append(path)
                self.auth_error = "BROKER_READ_TIMEOUT"
                raise BrokerReadError("BROKER_READ_TIMEOUT")
            if path == "/api/v1/accounts":
                return {"http_status": 200, "headers": {}, "read_at": "2026-12-22T01:20:10Z",
                        "data": {"result": [{"accountSeq": 1, "accountNo": "SYNTH-01", "accountType": "BROKERAGE"}]}}
            return {"http_status": 200, "headers": {}, "read_at": "2026-12-22T01:20:11Z",
                    "data": {"result": {"currency": params["currency"], "cashBuyingPower": "10.00"}}}

        def close(self):
            pass

    evidence_root, written = _setup_run_once_env(monkeypatch, tmp_path, FakeSession)
    launch = ("c" * 64, {"meritz": CREDS, "toss": CREDS}, {}, {}, set(), {})
    res = runner.run_once(state, object(), now=now, evidence_root=evidence_root, launch=launch)
    assert res["status"] == "PARTIAL"
    assert res["complete_windows"] == 1 and res["window_count"] == 4
    assert meritz_calls == ["/forex/v1/exchanges/history"]
    assert written["window_01.json"]["source_reply"]["result"]["transport_error_codes"] == ["BROKER_READ_TIMEOUT"]
    assert written["window_02.json"]["source_reply"]["result"]["reason_code"] == "PROVIDER_DEFERRED"
    assert written["window_03.json"]["source_reply"]["result"]["reason_code"] == "PROVIDER_DEFERRED"
    assert written["window_04.json"]["source_reply"]["status"] == "COMPLETE"


def test_two_consecutive_meritz_get_failures_block_remaining_meritz_windows(monkeypatch, tmp_path):
    now = datetime(2026, 12, 22, 10, 20, tzinfo=KST)
    state = _make_run_state(tmp_path, ["meritz.fx", "meritz.overseas_orders", "meritz.transactions", "meritz.cash"])
    calls = []

    class RepeatedTimeoutSession:
        def __init__(self, provider, cred, **kwargs):
            self.auth_error = None

        def call(self, path, params, *, headers=None):
            calls.append(path)
            raise BrokerReadError("BROKER_READ_TIMEOUT")

        def close(self):
            pass

    evidence_root, written = _setup_run_once_env(monkeypatch, tmp_path, RepeatedTimeoutSession)
    launch = ("c" * 64, {"meritz": CREDS}, {}, {}, set(), {})
    res = runner.run_once(state, object(), now=now, evidence_root=evidence_root, launch=launch)
    assert res["status"] == "FAILED"
    assert calls == ["/forex/v1/exchanges/history", "/trading/v1/overseas/orders/history"]
    assert written["window_03.json"]["source_reply"]["result"]["reason_code"] == "PROVIDER_DEFERRED"
    assert written["window_04.json"]["source_reply"]["result"]["reason_code"] == "PROVIDER_DEFERRED"


# ---------------------------------------------------------------------------
# 3. 12/22 -> 12/23 Meritz ledger replay recovery & duplicate posting prevention
# ---------------------------------------------------------------------------

def _wire_chain(monkeypatch, tmp_path, runs):
    """runs: list of (name, lo, hi, status, rows, finished_at) ordered newest -> oldest."""
    frames = {}
    previous = {}
    finished = {}
    for idx, (name, lo, hi, status, rows, fin) in enumerate(runs):
        frames[name] = [
            (res, {"status": status}, {"rows": rows}, {"from_day": lo, "to_day": hi}, "b" * 64)
            for res in ("meritz.overseas_orders", "meritz.transactions")
        ]
        previous[name] = runs[idx + 1][0].encode() if idx + 1 < len(runs) else None
        finished[name] = fin
    history = {
        "scope": {"from_date": "2026-12-10", "to_date": "2026-12-13"},
        "resources": {name: {"rows": ["baseline"]} for name in ("orders", "details", "transactions")},
    }
    monkeypatch.setattr(meritz_api.state, "_root", lambda *a, **k: tmp_path)
    monkeypatch.setattr(meritz_api.state, "_read_bound", lambda *a, **k: b"seed")
    reqs = [{"scope": {"resource": r, "account_scope_sha256": ACCOUNT_PIN}}
            for r in ("meritz.overseas_orders", "meritz.transactions")]
    monkeypatch.setattr(meritz_api.state, "_load_seed", lambda *a: (None, reqs))
    monkeypatch.setattr(meritz_api.state, "_read_pointer", lambda *a: runs[0][0].encode())
    monkeypatch.setattr(meritz_api.state, "_parse_pointer",
                        lambda raw, _: {"run_folder": raw.decode(), "manifest_sha256": "b" * 64})
    monkeypatch.setattr(meritz_api.state, "_bundle", lambda folder, *a: (
        {"name": folder.name, "finished_at": finished[folder.name]}, previous[folder.name], {}))
    monkeypatch.setattr(meritz_api, "_run_windows", lambda result, *a: iter(frames[result["name"]]))
    return history


def test_dec22_failure_then_dec23_recovery_unblocks_meritz_ledger_replay(monkeypatch, tmp_path):
    """Reproduces the exact 12/22 -> 12/23 window shift (12-15..21 FAILED -> 12-16..22 COMPLETE)."""
    history = _wire_chain(monkeypatch, tmp_path, [
        ("dec23_pm", "2026-12-16", "2026-12-22", "COMPLETE", ["dec23"], "2026-12-23T03:40:58+00:00"),
        ("dec23_am", "2026-12-16", "2026-12-22", "COMPLETE", ["dec23"], "2026-12-23T01:20:21+00:00"),
        ("dec22_am", "2026-12-15", "2026-12-21", "FAILED", [], "2026-12-22T01:20:21+00:00"),
        ("dec22_boot", "2026-12-15", "2026-12-21", "FAILED", [], "2026-12-22T00:52:13+00:00"),
        ("dec21_am", "2026-12-14", "2026-12-20", "COMPLETE", ["dec21"], "2026-12-21T01:20:26+00:00"),
    ])
    result = meritz_api._with_latest_resources(history, ACCOUNT_PIN)
    tx_parts = result["resources"]["transactions"]
    assert [(p["from_day"], p["to_day"]) for p in tx_parts] == [
        ("2026-12-10", "2026-12-13"),
        ("2026-12-14", "2026-12-20"),
        ("2026-12-16", "2026-12-22"),
    ]


def test_active_dec22_failure_partial_response_or_real_gap_still_fails_closed(monkeypatch, tmp_path):
    # Active failure at HEAD (12/22 before 12/23 recovery) -> MUST fail closed.
    history = _wire_chain(monkeypatch, tmp_path, [
        ("dec22_am", "2026-12-15", "2026-12-21", "FAILED", [], "2026-12-22T01:20:21+00:00"),
        ("dec21_am", "2026-12-14", "2026-12-20", "COMPLETE", ["dec21"], "2026-12-21T01:20:26+00:00"),
    ])
    with pytest.raises(ValueError, match="LATEST_INCOMPLETE"):
        meritz_api._with_latest_resources(history, ACCOUNT_PIN)

    # Intermediate PARTIAL response -> MUST fail closed (never fall back from partial).
    history = _wire_chain(monkeypatch, tmp_path, [
        ("dec23_am", "2026-12-16", "2026-12-22", "COMPLETE", ["dec23"], "2026-12-23T01:20:21+00:00"),
        ("dec22_am", "2026-12-15", "2026-12-21", "PARTIAL", ["partial"], "2026-12-22T01:20:21+00:00"),
        ("dec21_am", "2026-12-14", "2026-12-20", "COMPLETE", ["dec21"], "2026-12-21T01:20:26+00:00"),
    ])
    with pytest.raises(ValueError, match="LATEST_INCOMPLETE"):
        meritz_api._with_latest_resources(history, ACCOUNT_PIN)

    # Real uncovered gap (12-15 never covered by any COMPLETE run) -> MUST fail closed.
    history = _wire_chain(monkeypatch, tmp_path, [
        ("dec23_am", "2026-12-16", "2026-12-22", "COMPLETE", ["dec23"], "2026-12-23T01:20:21+00:00"),
        ("dec22_am", "2026-12-15", "2026-12-21", "FAILED", [], "2026-12-22T01:20:21+00:00"),
    ])
    with pytest.raises(ValueError, match="LATEST_INCOMPLETE"):
        meritz_api._with_latest_resources(history, ACCOUNT_PIN)


def test_long_multi_day_meritz_outage_recovers_cleanly_after_catchup(monkeypatch, tmp_path):
    """5 days of consecutive Meritz outages followed by recovery catchup."""
    history = _wire_chain(monkeypatch, tmp_path, [
        ("dec27", "2026-12-20", "2026-12-26", "COMPLETE", ["dec27"], "2026-12-27T01:20:21+00:00"),
        ("dec26", "2026-12-19", "2026-12-25", "FAILED", [], "2026-12-26T01:20:21+00:00"),
        ("dec25", "2026-12-18", "2026-12-24", "FAILED", [], "2026-12-25T01:20:21+00:00"),
        ("dec24", "2026-12-17", "2026-12-23", "FAILED", [], "2026-12-24T01:20:21+00:00"),
        ("dec23", "2026-12-16", "2026-12-22", "FAILED", [], "2026-12-23T01:20:21+00:00"),
        ("dec22", "2026-12-15", "2026-12-21", "FAILED", [], "2026-12-22T01:20:21+00:00"),
        ("dec21", "2026-12-14", "2026-12-20", "COMPLETE", ["dec21"], "2026-12-21T01:20:26+00:00"),
    ])
    result = meritz_api._with_latest_resources(history, ACCOUNT_PIN)
    tx_parts = result["resources"]["transactions"]
    assert [(p["from_day"], p["to_day"]) for p in tx_parts] == [
        ("2026-12-10", "2026-12-13"),
        ("2026-12-14", "2026-12-20"),
        ("2026-12-20", "2026-12-26"),
    ]


def test_corroborate_skips_superseded_failed_overlap_but_blocks_unrecovered_failure(monkeypatch, tmp_path):
    row = {"tr_date": "20261215", "smcd": "255070", "frcr_tr_amt": "100.000"}
    _wire_chain(monkeypatch, tmp_path, [
        ("dec23", "2026-12-16", "2026-12-22", "COMPLETE", [], "2026-12-23T01:20:21+00:00"),
        ("dec22", "2026-12-15", "2026-12-21", "FAILED", [], "2026-12-22T01:20:21+00:00"),
        ("dec21", "2026-12-14", "2026-12-20", "COMPLETE", [row], "2026-12-21T01:20:26+00:00"),
    ])
    pin = meritz_api._corroborate({"review": {"settlement_day": "2026-12-15"}, "transactions": [row]}, ACCOUNT_PIN)
    assert len(pin) == 64

    # If the latest run covering >= 12-21 has NOT recovered yet, _corroborate MUST fail closed.
    _wire_chain(monkeypatch, tmp_path, [
        ("dec22", "2026-12-15", "2026-12-21", "FAILED", [], "2026-12-22T01:20:21+00:00"),
        ("dec21", "2026-12-14", "2026-12-20", "COMPLETE", [row], "2026-12-21T01:20:26+00:00"),
    ])
    with pytest.raises(ValueError, match="LATEST_INCOMPLETE"):
        meritz_api._corroborate({"review": {"settlement_day": "2026-12-15"}, "transactions": [row]}, ACCOUNT_PIN)


def test_aged_out_baseline_order_does_not_trigger_phantom_review_while_recent_unsettled_order_does(monkeypatch):
    base = meritz_sample_history()
    # Baseline has order on 2026-11-05 (scope 11-01..11-06) whose settlement aged out
    # because recent retained collection only starts at 2026-11-11.
    aged_order = deepcopy(base["resources"]["orders"]["rows"][0])
    aged_order.update(oder_date="20261105", oder_no=999, cntg_ymdh="2026-11-05 23:30:01", oder_exec_ymdh="2026-11-05 23:30:00")
    recent_empty_tx = deepcopy(base["resources"]["transactions"])
    recent_empty_tx["rows"] = []
    recent_empty_tx["row_count"] = 0
    recent_empty_tx["raw_pages"][0]["data"]["data"] = []
    raw_empty = json.dumps(recent_empty_tx["raw_pages"][0]["data"], ensure_ascii=False)
    recent_empty_tx["raw_pages"][0].update(
        raw_body_utf8=raw_empty,
        source_sha256=hashlib.sha256(raw_empty.encode()).hexdigest(),
        read_at="2026-11-18T01:20:00+00:00",
    )
    baseline_orders = deepcopy(base["resources"]["orders"])
    baseline_orders["rows"] = [aged_order]
    baseline_orders["row_count"] = 1
    baseline_orders["raw_pages"][0]["data"]["data"] = [aged_order]
    raw_ord = json.dumps(baseline_orders["raw_pages"][0]["data"], ensure_ascii=False)
    baseline_orders["raw_pages"][0].update(
        raw_body_utf8=raw_ord,
        source_sha256=hashlib.sha256(raw_ord.encode()).hexdigest(),
    )
    baseline_tx = deepcopy(recent_empty_tx)
    baseline_tx["raw_pages"][0]["read_at"] = "2026-11-06T03:50:00+00:00"

    source = {
        "contract": "chronos.meritz_settlement_sources.v1", "provider": "meritz",
        "scope": {"from_date": "2026-11-01", "to_date": "2026-11-17"},
        "summary": {"status": "COMPLETE"},
        "resources": {
            "orders": [{"from_day": "2026-11-01", "to_day": "2026-11-06", "resource": baseline_orders}],
            "details": [],
            "transactions": [
                {"from_day": "2026-11-01", "to_day": "2026-11-06", "resource": baseline_tx},
                {"from_day": "2026-11-11", "to_day": "2026-11-17", "resource": recent_empty_tx},
            ],
        },
    }
    identity = "synthetic"
    files = {"account_bindings.json": {"meritz": {"identity": identity}}, "meritz_history.json": base, "meritz_snapshot.json": {}}
    monkeypatch.setattr(meritz_api, "_read_latest_sources", lambda: ({"manifest_sha256": "b" * 64}, files))
    monkeypatch.setattr(meritz_api, "_with_latest_resources", lambda *_: source)
    monkeypatch.setattr(meritz_api, "_bound_symbols", lambda *_: {})
    monkeypatch.setattr(meritz_api, "_corroborate", lambda *_: "c" * 64)
    monkeypatch.setattr("broker_rollforward_store.load_published", lambda: (None, {"meritz_symbols": {"QQQ.OQ": "QQQ"}}, True))
    cfg = {"account_uuid": MERITZ_ACCOUNT, "account_scope_sha256": ACCOUNT_PIN,
           "source_identity_sha256": digest(identity), "first_day": "2026-11-03"}
    reviews, rejected = meritz_api.load_api_reviews(cfg)
    assert reviews == {} and rejected == 0

    # A recent order (2026-11-15, inside retained coverage) without settlement MUST still raise rejected >= 1.
    recent_order = deepcopy(aged_order)
    recent_order.update(oder_date="20261115", oder_no=1001, cntg_ymdh="2026-11-15 23:30:01", oder_exec_ymdh="2026-11-15 23:30:00")
    recent_orders_res = deepcopy(baseline_orders)
    recent_orders_res["rows"] = [recent_order]
    recent_orders_res["raw_pages"][0]["data"]["data"] = [recent_order]
    raw_ro = json.dumps(recent_orders_res["raw_pages"][0]["data"], ensure_ascii=False)
    recent_orders_res["raw_pages"][0].update(
        raw_body_utf8=raw_ro, source_sha256=hashlib.sha256(raw_ro.encode()).hexdigest(),
        read_at="2026-11-18T01:20:00+00:00",
    )
    source["resources"]["orders"].append({"from_day": "2026-11-11", "to_day": "2026-11-17", "resource": recent_orders_res})
    reviews2, rejected2 = meritz_api.load_api_reviews(cfg)
    assert reviews2 == {} and rejected2 == 1


def test_ledger_worker_recovery_prevents_duplicate_posting_across_recollections(temp_db, reviewed, tmp_path, monkeypatch):
    import platform_broker_trades as broker
    import server_runtime

    path = tmp_path / "enrollment.json"
    path.touch()
    cfg = {"automatic_initial_records": True, "account_uuid": ACCOUNT}
    monkeypatch.setattr(broker, "CONFIG", path)
    monkeypatch.setattr(broker, "read_enrollment", lambda: cfg.copy())
    monkeypatch.setattr(server_runtime, "load", lambda: {"writes_enabled": True, "owner_login": OWNER})
    monkeypatch.setattr(server_runtime, "writer_gate", lambda _: SimpleNamespace(require_ready=lambda _: {"ok": True}))

    # Day 1 (12/22): source fails -> ADMISSION_PENDING, 0 DB writes.
    monkeypatch.setattr(meritz_api, "load_api_reviews",
                        lambda _: (_ for _ in ()).throw(ValueError("MERITZ_SETTLEMENT_LATEST_INCOMPLETE")))
    pending = ledger_worker.post_verified_initials()
    assert pending["status"] == "ADMISSION_PENDING"
    assert temp_db.count("trades") == 0

    # Day 2 (12/23 AM): source recovers -> posts exactly once.
    monkeypatch.setattr(meritz_api, "load_api_reviews", lambda _: ({REVIEW: (verify(reviewed["bundle"]), "a" * 64)}, 0))
    first = ledger_worker.post_verified_initials()
    assert first["status"] == "COMPLETE" and first["stored"] == 1
    assert temp_db.count("trades") == 2

    # Day 2 (12/23 PM): re-collection runs again -> idempotent already_recorded=1, zero duplicate rows.
    second = ledger_worker.post_verified_initials()
    assert second["status"] == "COMPLETE" and second["stored"] == 0 and second["already_recorded"] == 1
    assert temp_db.count("trades") == 2 and temp_db.count("platform_command_receipt") == 1


# ---------------------------------------------------------------------------
# 4. Normal 0 / $0 vs query error / unconfirmed distinction
# ---------------------------------------------------------------------------

def test_cash_query_error_distinguished_from_normal_zero(temp_db, monkeypatch):
    import database as db
    from tests.conftest import snap_rows

    _d, _h = snap_rows({"QLD": 100.0})
    _d[0]["market_value_usd"] = 10_000.0
    db.publish_portfolio_snapshot("2026-12-23", _d, _h)

    # Normal $0 (valid query, zero CASH rows).
    assert exposure._load_cash_usd() == 0.0
    exp_zero = exposure.compute_exposure()
    assert exp_zero["available"] is True and exp_zero["cash_usd"] == 0.0
    act_zero = feasibility.assess_action(
        {"action": "BUY", "ticker": "QLD", "target_pct": 50.0},
        total_value_usd=10_000.0, market_values={"QLD": 4_000.0}, cash_usd=0.0,
        data_quality={"level": "ok"}, portfolio_status={"usable_for_actions": True},
    )
    assert act_zero["state"] == "NEEDS_FUNDING_SOURCE" and act_zero["cash_available_usd"] == 0.0

    # DB query error -> None / UNAVAILABLE / REVIEW_REQUIRED (never silent $0.00).
    monkeypatch.setattr(exposure, "get_connection", lambda: (_ for _ in ()).throw(RuntimeError("db locked")))
    assert exposure._load_cash_usd() is None
    exp_err = exposure.compute_exposure()
    assert exp_err["available"] is False and exp_err["cash_status"] == "UNAVAILABLE" and exp_err["cash_usd"] is None
    rb_err = risk_budget.load_current_risk_budget()
    assert rb_err["available"] is False and rb_err["cash_status"] == "UNAVAILABLE"
    act_err = feasibility.assess_action(
        {"action": "BUY", "ticker": "QLD", "target_pct": 50.0},
        total_value_usd=10_000.0, market_values={"QLD": 4_000.0}, cash_usd=None,
        data_quality={"level": "ok"}, portfolio_status={"usable_for_actions": True},
    )
    assert act_err["state"] == "REVIEW_REQUIRED" and act_err["cash_available_usd"] is None
    evaluated = feasibility.evaluate_action_items(
        [{"action": "BUY", "ticker": "QLD", "target_pct": 50.0}],
        data_quality={"level": "ok"}, portfolio_status={"usable_for_actions": True},
    )
    assert evaluated["cash_usd"] is None and evaluated["cash_status"] == "UNAVAILABLE"


def test_action_count_query_error_distinguished_from_normal_zero(temp_db, monkeypatch):
    # Normal 0 executed actions.
    assert period_analytics.get_weekly_action_count(2026, 52) == 0
    assert period_analytics.get_monthly_action_count(2026, 12) == 0

    # DB query error -> None (never silent 0).
    monkeypatch.setattr(period_analytics, "get_connection", lambda: (_ for _ in ()).throw(OSError("db unreadable")))
    assert period_analytics.get_weekly_action_count(2026, 52) is None
    assert period_analytics.get_monthly_action_count(2026, 12) is None


# ---------------------------------------------------------------------------
# 5. Grouped broker alerts, partial recovery, and no false recovery
# ---------------------------------------------------------------------------

def _notify_config():
    return {
        "schema_version": 1, "enabled": True,
        "telegram_token": "123456:synthetic_token_that_is_not_a_credential",
        "telegram_chat_id": 12345, "include_warnings": False, "heartbeat_uuid": None,
    }


def _write_broker_obs(root, issues_map, *, at):
    value = {
        "contract": monitor.CONTRACT, "observed_at": at.isoformat(),
        "issues": {}, "counts": {}, "active": {}, "pending": [], "status": "OBSERVED_OK", "events": [],
        "broker": {
            "issues": [{"code": code, "severity": sev, "label": notify.BROKER_LABELS[code]}
                       for code, sev in sorted(issues_map.items())],
        },
    }
    notify.atomic_json(root / "logs/server_monitor/state.json", value)


def test_dec22_to_dec23_alert_grouping_partial_recovery_and_no_false_recovery(tmp_path):
    cfg = _notify_config()
    sent_texts = []
    sent_payloads = []
    msg_id = [400]

    def sender(config, payload):
        msg_id[0] += 1
        sent_payloads.append(payload)
        text = notify.render(payload, sent_at=payload["observed_at"])
        sent_texts.append(text)
        return {"status": "ACCEPTED", "message_id": msg_id[0], "retry_seconds": None}

    # Step 1: 12/21 prior state — BROKER_LEDGER_REVIEW_REQUIRED open.
    t0 = NOW_UTC - timedelta(hours=1)
    _write_broker_obs(tmp_path, {"BROKER_LEDGER_REVIEW_REQUIRED": "warning"}, at=t0)
    notify.run_broker(cfg, root=tmp_path, now=t0, sender=sender)
    assert len(sent_texts) == 1

    # Step 2: 12/22 09:52 — 1 Meritz failure causes 4 OPEN + 1 unverified ledger transition -> 1 grouped message!
    t1 = NOW_UTC
    _write_broker_obs(tmp_path, {
        "BROKER_TASK_FAILED": "critical",
        "BROKER_MERITZ_COLLECTION_INCOMPLETE": "warning",
        "BROKER_INTRADAY_INCOMPLETE": "warning",
        "BROKER_LEDGER_PENDING": "warning",
    }, at=t1)
    summary_t1 = notify.run_broker(cfg, root=tmp_path, now=t1, sender=sender)
    assert len(sent_texts) == 2  # All 5 transitions collapsed into ONE message!
    assert summary_t1["counts"]["ACCEPTED"] == 6  # 1 prior + 5 detailed per-code records preserved!
    assert summary_t1["counts"]["WAITING"] == 0
    msg_dec22 = sent_texts[1]
    assert "긴급 장애·확인 필요" in msg_dec22
    assert "[발생·악화 4건]" in msg_dec22
    assert msg_dec22.index("[긴급] 증권사 수집 예약의 최근 실행 실패") < msg_dec22.index("[주의] 메리츠 최근 조회")
    assert "[미확인 전환 · 복구 아님 1건]" in msg_dec22
    assert "복구 확인" not in msg_dec22  # Must NOT claim BROKER_LEDGER_REVIEW_REQUIRED recovered!
    # Verify all 5 detailed entries share the same Telegram message_id and valid state schema.
    st = monitor._read(tmp_path / "logs/server_broker_notifications/state.json", notify.MAX_BYTES)
    notify.validate_state(st, broker=True)
    t1_entries = [e for e in st["entries"].values() if e["event"]["observed_at"] == t1.isoformat()]
    assert len(t1_entries) == 5 and len({e["message_id"] for e in t1_entries}) == 1

    # Step 3: 12/22 10:35 — Escalation (BROKER_MERITZ_HISTORY_GAP) is NOT suppressed!
    t2 = t1 + timedelta(minutes=43)
    _write_broker_obs(tmp_path, {
        "BROKER_TASK_FAILED": "critical",
        "BROKER_MERITZ_COLLECTION_INCOMPLETE": "warning",
        "BROKER_MERITZ_HISTORY_GAP": "warning",
        "BROKER_INTRADAY_INCOMPLETE": "warning",
        "BROKER_LEDGER_PENDING": "warning",
    }, at=t2)
    notify.run_broker(cfg, root=tmp_path, now=t2, sender=sender)
    assert len(sent_texts) == 3
    assert "메리츠 기간 이력에 미확인 날짜가 있음" in sent_texts[2]
    assert "[진행 중 문제 4건]" in sent_texts[2]

    # Step 4: 12/23 10:20 — Collection recovers (3 codes), ledger+task remain (2 codes) -> ONE partial recovery message!
    t3 = t2 + timedelta(hours=23, minutes=45)
    _write_broker_obs(tmp_path, {
        "BROKER_TASK_FAILED": "critical",
        "BROKER_LEDGER_PENDING": "warning",
    }, at=t3)
    notify.run_broker(cfg, root=tmp_path, now=t3, sender=sender)
    assert len(sent_texts) == 4  # All 3 recoveries collapsed into ONE partial-recovery message!
    msg_partial = sent_texts[3]
    assert "부분 복구 (남은 문제 있음)" in msg_partial
    assert "[복구 확인 3건]" in msg_partial
    assert "[남은 문제 · 미해소 2건]" in msg_partial
    assert "[긴급] 증권사 수집 예약의 최근 실행 실패" in msg_partial
    assert "[주의] 증권사 금융 원장 자동 기장 보류" in msg_partial

    # Step 5: Remaining ledger + task recover -> ONE full recovery message!
    t4 = t3 + timedelta(minutes=5)
    _write_broker_obs(tmp_path, {}, at=t4)
    notify.run_broker(cfg, root=tmp_path, now=t4, sender=sender)
    assert len(sent_texts) == 5
    msg_full = sent_texts[4]
    assert "전체 복구" in msg_full
    assert "[복구 확인 2건]" in msg_full
    assert "남은 문제" not in msg_full
    assert not any(bad in "\n".join(sent_texts) for bad in ("USD", "db_path", "@", "http", "synthetic_token"))


def test_independent_critical_backup_alert_preempts_pipeline_warning_and_unknown_group_never_retries(tmp_path):
    cfg = _notify_config()
    sent = []

    def sender(config, payload):
        sent.append(payload)
        return {"status": "ACCEPTED", "message_id": 500 + len(sent), "retry_seconds": None}

    _write_broker_obs(tmp_path, {
        "BROKER_MERITZ_COLLECTION_INCOMPLETE": "warning",
        "BROKER_BACKUP_UNVERIFIED": "critical",
    }, at=NOW_UTC)
    notify.run_broker(cfg, root=tmp_path, now=NOW_UTC, sender=sender)
    assert len(sent) == 1 and sent[0]["code"] == "BROKER_BACKUP_UNVERIFIED"
    # Second tick 61s later delivers the independent pipeline warning.
    t2 = NOW_UTC + timedelta(seconds=61)
    _write_broker_obs(tmp_path, {
        "BROKER_MERITZ_COLLECTION_INCOMPLETE": "warning",
        "BROKER_BACKUP_UNVERIFIED": "critical",
    }, at=t2)
    notify.run_broker(cfg, root=tmp_path, now=t2, sender=sender)
    assert len(sent) == 2 and sent[1]["code"] == "BROKER_MERITZ_COLLECTION_INCOMPLETE"

    # Unknown outcome on a grouped batch marks every entry UNKNOWN and never auto-retries.
    t3 = t2 + timedelta(seconds=61)
    _write_broker_obs(tmp_path, {
        "BROKER_MERITZ_COLLECTION_INCOMPLETE": "warning",
        "BROKER_MERITZ_HISTORY_GAP": "warning",
        "BROKER_INTRADAY_INCOMPLETE": "warning",
        "BROKER_BACKUP_UNVERIFIED": "critical",
    }, at=t3)
    res_unknown = notify.run_broker(cfg, root=tmp_path, now=t3, sender=lambda *_: None)
    assert res_unknown["counts"]["UNKNOWN"] == 2
    t4 = t3 + timedelta(seconds=61)
    _write_broker_obs(tmp_path, {
        "BROKER_MERITZ_COLLECTION_INCOMPLETE": "warning",
        "BROKER_MERITZ_HISTORY_GAP": "warning",
        "BROKER_INTRADAY_INCOMPLETE": "warning",
        "BROKER_BACKUP_UNVERIFIED": "critical",
    }, at=t4)
    res_after = notify.run_broker(cfg, root=tmp_path, now=t4,
                                  sender=lambda *_: pytest.fail("UNKNOWN grouped batch must never auto-retry"))
    assert res_after["counts"]["UNKNOWN"] == 2

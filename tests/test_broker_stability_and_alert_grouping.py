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


def test_aged_out_baseline_order_excluded_only_when_reconciled_in_ledger(temp_db, monkeypatch):
    """Counterexample test: aged-out baseline orders stay rejected unless verified in ledger."""
    import broker_trade_import as importer
    import broker_trade_import_schema as trade_schema
    import platform_api_core as core
    from command_receipt_schema import apply as apply_receipts

    base = meritz_sample_history()
    # Two aged-out baseline orders on 2026-11-05 (scope 11-01..11-06; retained recent starts 11-11):
    # - Order A: revised order (root 990 -> revised fill 999, event_key="2026-11-05:990")
    # - Order B: direct order (order_no 1005, event_key="2026-11-05:1005")
    parent_a = deepcopy(base["resources"]["orders"]["rows"][0])
    parent_a.update(
        oder_date="20261105", oder_no=990, orgl_oder_no=0, oder_rctf_cncl_cls_code="0",
        cntg_dqty="0", cntg_camt="0", cntg_crnc_prc="0",
        cntg_ymdh="", oder_exec_ymdh="2026-11-05 23:20:00",
    )
    order_a = deepcopy(base["resources"]["orders"]["rows"][0])
    order_a.update(
        oder_date="20261105", oder_no=999, orgl_oder_no=990, oder_rctf_cncl_cls_code="1",
        cntg_dqty="2", cntg_crnc_prc="100", cntg_camt="200",
        cntg_ymdh="2026-11-05 23:30:01", oder_exec_ymdh="2026-11-05 23:30:00",
    )
    order_b = deepcopy(base["resources"]["orders"]["rows"][0])
    order_b.update(
        oder_date="20261105", oder_no=1005, orgl_oder_no=0, oder_rctf_cncl_cls_code="0",
        cntg_dqty="3", cntg_crnc_prc="100", cntg_camt="300",
        cntg_ymdh="2026-11-05 23:35:01", oder_exec_ymdh="2026-11-05 23:35:00",
    )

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
    baseline_orders["rows"] = [parent_a, order_a, order_b]
    baseline_orders["row_count"] = 3
    baseline_orders["raw_pages"][0]["data"]["data"] = [parent_a, order_a, order_b]
    raw_ord = json.dumps(baseline_orders["raw_pages"][0]["data"], ensure_ascii=False)
    baseline_orders["raw_pages"][0].update(
        raw_body_utf8=raw_ord,
        source_sha256=hashlib.sha256(raw_ord.encode()).hexdigest(),
    )
    baseline_tx = deepcopy(recent_empty_tx)
    baseline_tx["raw_pages"][0]["read_at"] = "2026-11-06T03:50:00+00:00"

    source = {
        "contract": "chronos.meritz_settlement_sources.v1", "provider": "meritz",
        "scope": {"from_date": "2026-11-01", "to_day": "2026-11-17", "to_date": "2026-11-17"},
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

    # Counterexample 1: Neither aged-out baseline order is recorded in the ledger -> BOTH remain rejected.
    reviews, rejected = meritz_api.load_api_reviews(cfg)
    assert reviews == {} and rejected == 2

    # Helper to insert a genuine receipt-verified ledger head into temp_db.
    def _record_meritz(event_key, *, order_no, qty, gross, operation="BROKER_MERITZ_TRADE_IMPORT", req_suffix="1"):
        import database as db
        from command_receipt_schema import validate as validate_receipts
        con = db.get_connection()
        try:
            if validate_receipts(con):
                apply_receipts(con)
            if trade_schema.validate(con):
                trade_schema.apply(con)
            src = {
                "account_uuid": MERITZ_ACCOUNT, "account_scope_sha256": ACCOUNT_PIN,
                "event_key": event_key, "operation": operation,
                "order_day": "2026-11-05", "order_no": order_no,
                "ticker": "QQQ", "action": "BUY",
                "trade_day": "2026-11-06", "settlement_day": "2026-11-09",
                "currency": "USD", "quantity": qty, "price": "100",
                "gross_usd": gross, "fees_usd": "0", "net_cash_usd": gross,
                "cash_row_sha256": "f" * 64, "statement_sha256": None, "rp_row_sha256s": [],
                "settlement_basis": "BROKER_REPORTED_CASH_SETTLEMENT",
                "krw_basis": "UNVERIFIED", "amount_krw": None, "fill_ids": [order_no],
            }
            req_id = f"00000000-0000-4000-8000-00000000000{req_suffix}"
            con.execute("BEGIN IMMEDIATE")
            try:
                plan = importer.prepare(con, src, source_sha256="d" * 64, reason="baseline verified")
                facts = importer.apply(con, plan, principal=OWNER, request_id=req_id)
                req_obj = {"request_id": req_id, "command": operation, "target": {"kind": "NEW"}}
                req_sha = core.digest(req_obj)
                before_obj = plan["previous"] or {}
                after_obj = facts
                audit_obj = {
                    "object_type": "BROKER_MERITZ_TRADE", "object_key": event_key,
                    "before": before_obj, "after": after_obj, "reason": "baseline verified",
                }
                resp = {
                    "request_id": req_id, "command": operation, "request_sha256": req_sha,
                    "request": req_obj, "audit_sha256": core.digest(audit_obj), "facts": facts,
                }
                con.execute(
                    "INSERT INTO platform_command_receipt VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (OWNER, req_id, operation, req_sha, "2026-11-10T00:00:00+00:00",
                     core.canonical({"kind": "NEW"}), "0" * 64,
                     core.canonical(resp), core.digest(resp), "1" * 64),
                )
                con.execute(
                    "INSERT INTO platform_command_audit VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (OWNER, req_id, 0, "BROKER_MERITZ_TRADE", event_key,
                     core.canonical(before_obj), core.digest(before_obj),
                     core.canonical(after_obj), core.digest(after_obj), "baseline verified"),
                )
                importer.bind_receipt(con, plan, facts, principal=OWNER, request_id=req_id)
                con.commit()
            except Exception:
                con.rollback()
                raise
        finally:
            con.close()

    # Record ONLY Order A (revised order -> event_key resolves to root 2026-11-05:990).
    _record_meritz("2026-11-05:990", order_no=999, qty="2", gross="200", req_suffix="1")
    reviews1, rejected1 = meritz_api.load_api_reviews(cfg)
    assert reviews1 == {} and rejected1 == 1  # Order A excluded; unrecorded Order B stays rejected!

    # Record Order B too -> both reconciled -> rejected == 0 (outside AND inside readonly_snapshot).
    _record_meritz("2026-11-05:1005", order_no=1005, qty="3", gross="300", req_suffix="2")
    reviews2, rejected2 = meritz_api.load_api_reviews(cfg)
    assert reviews2 == {} and rejected2 == 0
    with core.readonly_snapshot():
        reviews_nested, rejected_nested = meritz_api.load_api_reviews(cfg)
        assert reviews_nested == {} and rejected_nested == 0

    # Counterexample 2: VOIDED ledger head must NOT be treated as an excluded active record.
    _record_meritz("2026-11-05:1005", order_no=1005, qty="3", gross="300",
                   operation="BROKER_MERITZ_TRADE_VOID", req_suffix="3")
    reviews_void, rejected_void = meritz_api.load_api_reviews(cfg)
    assert reviews_void == {} and rejected_void == 1

    # Counterexample 3: Economic mismatch between baseline order and recorded ledger head stays rejected.
    order_a["cntg_dqty"] = "9"
    baseline_orders["rows"] = [parent_a, order_a]
    baseline_orders["row_count"] = 2
    baseline_orders["raw_pages"][0]["data"]["data"] = [parent_a, order_a]
    raw_mismatch = json.dumps(baseline_orders["raw_pages"][0]["data"], ensure_ascii=False)
    baseline_orders["raw_pages"][0].update(
        raw_body_utf8=raw_mismatch, source_sha256=hashlib.sha256(raw_mismatch.encode()).hexdigest(),
    )
    reviews_mismatch, rejected_mismatch = meritz_api.load_api_reviews(cfg)
    assert reviews_mismatch == {} and rejected_mismatch == 1

    # Restore Order A and verify a recent unsettled order (2026-11-15) ALWAYS raises rejected >= 1.
    order_a["cntg_dqty"] = "2"
    baseline_orders["rows"] = [parent_a, order_a]
    baseline_orders["raw_pages"][0]["data"]["data"] = [parent_a, order_a]
    raw_ok = json.dumps(baseline_orders["raw_pages"][0]["data"], ensure_ascii=False)
    baseline_orders["raw_pages"][0].update(
        raw_body_utf8=raw_ok, source_sha256=hashlib.sha256(raw_ok.encode()).hexdigest(),
    )
    recent_order = deepcopy(order_b)
    recent_order.update(oder_date="20261115", oder_no=1001, cntg_ymdh="2026-11-15 23:30:01", oder_exec_ymdh="2026-11-15 23:30:00")
    recent_orders_res = deepcopy(baseline_orders)
    recent_orders_res["rows"] = [recent_order]
    recent_orders_res["row_count"] = 1
    recent_orders_res["raw_pages"][0]["data"]["data"] = [recent_order]
    raw_ro = json.dumps(recent_orders_res["raw_pages"][0]["data"], ensure_ascii=False)
    recent_orders_res["raw_pages"][0].update(
        raw_body_utf8=raw_ro, source_sha256=hashlib.sha256(raw_ro.encode()).hexdigest(),
        read_at="2026-11-18T01:20:00+00:00",
    )
    source["resources"]["orders"].append({"from_day": "2026-11-11", "to_day": "2026-11-17", "resource": recent_orders_res})
    reviews_recent, rejected_recent = meritz_api.load_api_reviews(cfg)
    assert reviews_recent == {} and rejected_recent == 1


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


# ---------------------------------------------------------------------------
# 6. 12/21 in-flight STALE / NOT_REPORTED false recovery prevention
# ---------------------------------------------------------------------------

def _write_broker_obs_with_checking(root, issues_map, *, at, pipeline_checking=False):
    broker = {
        "issues": [{"code": code, "severity": sev, "label": notify.BROKER_LABELS[code]}
                   for code, sev in sorted(issues_map.items())],
    }
    if pipeline_checking:
        broker["pipeline_checking"] = True
    value = {
        "contract": monitor.CONTRACT, "observed_at": at.isoformat(),
        "issues": {}, "counts": {}, "active": {}, "pending": [], "status": "OBSERVED_OK", "events": [],
        "broker": broker,
    }
    notify.atomic_json(root / "logs/server_monitor/state.json", value)


def test_dec21_inflight_stale_and_not_reported_pipeline_never_misreports_recovery(tmp_path, monkeypatch):
    from broker_pipeline_status import CONTRACT as PIPELINE_CONTRACT, NAME as PIPELINE_NAME
    from tests.test_broker_monitor import DUE, TASK, YESTERDAY, _run, _write
    import broker_review_store

    # Build real broker_monitor state root and evidence root.
    state_dir, evidence_dir = tmp_path / "state", tmp_path / "evidence"
    state_dir.mkdir()
    evidence_dir.mkdir()
    monkeypatch.setattr(collection_state, "_acl", lambda *a, **k: None)
    monkeypatch.setattr(broker_review_store, "_acl", lambda *a, **k: None)
    requests = []
    for resource in ("meritz.transactions", "toss.fx", "meritz.cash", "toss.cash"):
        scope = {"resource": resource, "account_scope_sha256": "a" * 64, "source_sha256": "b" * 64}
        cp = None
        if not resource.endswith(".cash"):
            cp = {"contract": CHECKPOINT, "scope": scope, "coverage_start": "2026-10-01",
                  "last_covered_day": "2026-10-20", "evidence_sha256": "c" * 64,
                  "previous_checkpoint_sha256": None, "plan_sha256": None, "completion_sha256": None}
        requests.append({"scope": scope, "checkpoint": cp,
                         "expected_checkpoint_sha256": None if cp is None else digest(cp)})
    seed_pin = _write(state_dir / "seed.json", {
        "contract": collection_state.SEED_CONTRACT, "requests": requests,
        "credential_envelope_sha256": "d" * 64,
    })
    private = (state_dir, evidence_dir, seed_pin)
    _run(private, name="run1", planned=YESTERDAY)
    head1 = collection_state._hash(collection_state._read_pointer(state_dir))
    _write(state_dir / PIPELINE_NAME, {
        "contract": PIPELINE_CONTRACT, "collection_pointer_sha256": head1,
        "finished_at": (YESTERDAY + timedelta(seconds=30)).isoformat(),
        "collection": "COMPLETE", "publication": "PUBLISHED", "ledger": "REVIEW_REQUIRED",
        "intraday_attempted": 6, "intraday_failed": 0, "needs_review": 2, "unknown_rows": 0,
    })

    app_root = tmp_path / "app"
    cfg = _notify_config()
    sent = []

    def sender(config, payload):
        text = notify.render(payload, sent_at=payload["observed_at"])
        sent.append((payload, text))
        return {"status": "ACCEPTED", "message_id": 600 + len(sent), "retry_seconds": None}

    # Step 1 (10:19): CURRENT REVIEW_REQUIRED -> OPEN alert once.
    t0 = DUE - timedelta(minutes=16)
    obs0 = broker_monitor.observe_broker(state_root=state_dir, evidence_root=evidence_dir, now=t0, task=TASK)
    assert obs0 == {"BROKER_LEDGER_REVIEW_REQUIRED": "warning"}
    assert broker_monitor.pipeline_in_flight(state_root=state_dir, now=t0, task=TASK) is False
    _write_broker_obs_with_checking(app_root, obs0, at=t0, pipeline_checking=False)
    notify.run_broker(cfg, root=app_root, now=t0, sender=sender)
    assert len(sent) == 1 and sent[0][0]["event"] == "OPEN"

    # Step 2 (12/21 10:20:38 STALE): run2 swaps current.json while task is still Running
    # and pipeline-status.json still points to run1 (STALE).
    t1 = DUE - timedelta(minutes=14)
    _run(private, name="run2", planned=t1 - timedelta(seconds=30))
    running_task = {**TASK, "state": "Running", "last_result": 267009,
                    "last_run_at": (t1 - timedelta(seconds=38)).isoformat(), "include_current_day": True}
    obs1 = broker_monitor.observe_broker(state_root=state_dir, evidence_root=evidence_dir, now=t1, task=running_task)
    checking1 = broker_monitor.pipeline_in_flight(state_root=state_dir, now=t1, task=running_task)
    assert obs1 == {"BROKER_LEDGER_REVIEW_REQUIRED": "warning"} and checking1 is True
    _write_broker_obs_with_checking(app_root, obs1, at=t1, pipeline_checking=checking1)
    notify.run_broker(cfg, root=app_root, now=t1, sender=sender)
    assert len(sent) == 1  # NO false RECOVERED!

    # Step 3 (NOT_REPORTED while Running): even if pipeline-status.json is absent during an
    # in-flight run, observe_broker keeps its grace return {} while pipeline_in_flight=True
    # prevents server_notifications from fabricating a false RECOVERED transition.
    t2 = t1 + timedelta(seconds=61)
    (state_dir / PIPELINE_NAME).unlink()
    obs2 = broker_monitor.observe_broker(state_root=state_dir, evidence_root=evidence_dir, now=t2, task=running_task)
    checking2 = broker_monitor.pipeline_in_flight(state_root=state_dir, now=t2, task=running_task)
    assert obs2 == {} and checking2 is True
    _write_broker_obs_with_checking(app_root, obs2, at=t2, pipeline_checking=checking2)
    status2 = monitor.read_broker_status(app_root, now=t2)
    assert status2["state"] == "OBSERVED_OK" and status2.get("pipeline_checking") is True
    notify.run_broker(cfg, root=app_root, now=t2, sender=sender)
    assert len(sent) == 1  # STILL no false RECOVERED!

    # Step 4 (10:21:38 CURRENT REVIEW_REQUIRED returns): zero duplicate re-OPEN!
    t3 = t2 + timedelta(seconds=61)
    head2 = collection_state._hash(collection_state._read_pointer(state_dir))
    _write(state_dir / PIPELINE_NAME, {
        "contract": PIPELINE_CONTRACT, "collection_pointer_sha256": head2,
        "finished_at": (t3 - timedelta(seconds=10)).isoformat(),
        "collection": "COMPLETE", "publication": "PUBLISHED", "ledger": "REVIEW_REQUIRED",
        "intraday_attempted": 6, "intraday_failed": 0, "needs_review": 2, "unknown_rows": 0,
    })
    obs3 = broker_monitor.observe_broker(state_root=state_dir, evidence_root=evidence_dir, now=t3, task=TASK)
    checking3 = broker_monitor.pipeline_in_flight(state_root=state_dir, now=t3, task=TASK)
    assert obs3 == {"BROKER_LEDGER_REVIEW_REQUIRED": "warning"} and checking3 is False
    _write_broker_obs_with_checking(app_root, obs3, at=t3, pipeline_checking=checking3)
    notify.run_broker(cfg, root=app_root, now=t3, sender=sender)
    assert len(sent) == 1

    # Step 5 (Genuine recovery after CURRENT COMPLETE): now sends real RECOVERED.
    t4 = t3 + timedelta(seconds=61)
    _write(state_dir / PIPELINE_NAME, {
        "contract": PIPELINE_CONTRACT, "collection_pointer_sha256": head2,
        "finished_at": (t4 - timedelta(seconds=5)).isoformat(),
        "collection": "COMPLETE", "publication": "PUBLISHED", "ledger": "COMPLETE",
        "intraday_attempted": 6, "intraday_failed": 0, "needs_review": 0, "unknown_rows": 0,
    })
    obs4 = broker_monitor.observe_broker(state_root=state_dir, evidence_root=evidence_dir, now=t4, task=TASK)
    checking4 = broker_monitor.pipeline_in_flight(state_root=state_dir, now=t4, task=TASK)
    assert obs4 == {} and checking4 is False
    _write_broker_obs_with_checking(app_root, obs4, at=t4, pipeline_checking=checking4)
    notify.run_broker(cfg, root=app_root, now=t4, sender=sender)
    assert len(sent) == 2 and sent[1][0]["event"] == "RECOVERED" and "복구" in sent[1][1]

    # Step 6 (Healthy in-flight STALE produces zero daily alert noise):
    t5 = t4 + timedelta(seconds=61)
    _run(private, name="run3", planned=t5 - timedelta(seconds=20))
    running_healthy = {**running_task, "last_run_at": (t5 - timedelta(seconds=25)).isoformat()}
    obs5 = broker_monitor.observe_broker(state_root=state_dir, evidence_root=evidence_dir, now=t5, task=running_healthy)
    assert obs5 == {}
    assert broker_monitor.pipeline_in_flight(state_root=state_dir, now=t5, task=running_healthy) is True
    _write_broker_obs_with_checking(app_root, obs5, at=t5, pipeline_checking=True)
    notify.run_broker(cfg, root=app_root, now=t5, sender=sender)
    assert len(sent) == 2  # Zero spam on healthy daily run!


def test_broker_clear_unverified_renders_checking_not_recovered_when_pipeline_checking():
    assert notify._broker_clear_unverified("BROKER_LEDGER_REVIEW_REQUIRED", set(), pipeline_checking=False) is False
    assert notify._broker_clear_unverified("BROKER_LEDGER_REVIEW_REQUIRED", set(), pipeline_checking=True) is True
    assert notify._broker_clear_unverified("BROKER_LEDGER_PENDING", set(), pipeline_checking=True) is True
    assert notify._broker_clear_unverified("BROKER_UNCLASSIFIED_ACTIVITY", {"BROKER_PIPELINE_UNVERIFIED"}) is True

    # Even with empty active_codes, a RECOVERED entry evaluated during pipeline_checking=True
    # must render as "확인 중 (복구 미확인)", never as "복구 확인" or "전체 복구".
    t0 = NOW_UTC
    t1 = NOW_UTC + timedelta(minutes=1)
    ev_open = {"event_id": "11111111-1111-4111-8111-111111111111", "code": "BROKER_LEDGER_REVIEW_REQUIRED",
               "severity": "warning", "event": "OPEN", "observed_at": t0.isoformat()}
    ev_clr = {"event_id": "22222222-2222-4222-8222-222222222222", "code": "BROKER_LEDGER_REVIEW_REQUIRED",
              "severity": "warning", "event": "RECOVERED", "observed_at": t1.isoformat()}
    st = {"entries": {ev_open["event_id"]: notify._entry(ev_open, 0, "ACCEPTED"),
                      ev_clr["event_id"]: notify._entry(ev_clr, 1, "WAITING")}}
    payload = notify._build_broker_payload(st, [st["entries"][ev_clr["event_id"]]], "broker_pipeline",
                                           pipeline_checking=True)
    assert payload["kind"] == notify.BROKER_GROUP_KIND
    assert payload["event"] == "STATE_CHANGED"
    assert payload["unverified_cleared"] == ["BROKER_LEDGER_REVIEW_REQUIRED"]
    rendered = notify.render(payload, sent_at=t1.isoformat())
    assert "확인 중 (복구 미확인)" in rendered
    assert "[확인 중 · 복구 아님 1건]" in rendered
    assert "수집·원장 확인서 갱신 확인 중" in rendered
    assert "복구 확인" not in rendered and "전체 복구" not in rendered


# ---------------------------------------------------------------------------
# 7. PC / PWA / Advisor consumer compatibility with cash & action error returns
# ---------------------------------------------------------------------------

def test_cash_and_action_error_return_values_compatible_with_pc_pwa_and_advisor_consumers(temp_db, monkeypatch):
    from pathlib import Path
    import database as db
    import analyzers.operations_console as ops_console
    import advisor.context_builder as ctx_builder
    import advisor.evaluation as advisor_eval
    import advisor.provider_projection as projection
    import platform_api_core as api_core
    import platform_ui_data as ui_data
    from tests.conftest import snap_rows

    _d, _h = snap_rows({"QLD": 100.0})
    _d[0]["market_value_usd"] = 10_000.0
    db.publish_portfolio_snapshot("2026-12-23", _d, _h)

    # Inject cash and action_log DB read failures (without breaking unrelated indicator queries).
    monkeypatch.setattr(exposure, "get_connection", lambda: (_ for _ in ()).throw(RuntimeError("cash read failed")))
    orig_pa_conn = period_analytics.get_connection

    class _FailActionLogConn:
        def __init__(self, inner):
            self._inner = inner

        def execute(self, sql, *args, **kwargs):
            if "action_log" in sql:
                raise RuntimeError("action_log read failed")
            return self._inner.execute(sql, *args, **kwargs)

        def close(self):
            self._inner.close()

    monkeypatch.setattr(period_analytics, "get_connection", lambda: _FailActionLogConn(orig_pa_conn()))

    exp_err = exposure.compute_exposure()
    rb_err = risk_budget.load_current_risk_budget()
    action_items = [{"action": "BUY", "ticker": "QLD", "target_pct": 50.0, "reason": "test"}]
    ef_err = feasibility.evaluate_action_items(
        action_items,
        data_quality={"level": "ok"},
        portfolio_status={"usable_for_actions": True},
    )
    weekly = period_analytics.get_weekly_summary(2026, 52, prev_compare=False)
    monthly = period_analytics.get_monthly_summary(2026, 12, prev_compare=False)

    assert exp_err["available"] is False and exp_err["cash_status"] == "UNAVAILABLE" and exp_err["cash_usd"] is None
    assert rb_err["available"] is False and rb_err["cash_status"] == "UNAVAILABLE"
    assert ef_err["cash_usd"] is None and ef_err["cash_status"] == "UNAVAILABLE"
    assert action_items[0]["execution"]["state"] == "REVIEW_REQUIRED"
    assert action_items[0]["execution"]["cash_available_usd"] is None
    assert weekly["action_count"] is None and weekly["action_count_status"] == "UNAVAILABLE"
    assert monthly["action_count"] is None and monthly["action_count_status"] == "UNAVAILABLE"

    # 1. PC dashboard formatting compatibility (never renders "None건" or crashes on None USD).
    dash_src = (Path(__file__).resolve().parents[1] / "pages" / "01_dashboard.py").read_text(encoding="utf-8")
    assert 'f"{weekly[\'action_count\']}건"' not in dash_src
    assert 'f"{monthly[\'action_count\']}건"' not in dash_src
    assert '/ 현금 ${_cash:,.0f}' not in dash_src
    assert 'if _weekly_actions is None else' in dash_src
    assert 'if _monthly_actions is None else' in dash_src
    assert 'if _cash is not None else' in dash_src

    # 2. Operations Console (feeds PC current_status / portfolio / strategy / health + Advisor).
    rows = ops_console._actual_action_rows({"action_items": action_items}, [])
    assert len(rows) == 1 and rows[0]["execution_state"] == "REVIEW_REQUIRED" and rows[0]["cash_available_usd"] is None
    fake_regime = {
        "date": "2026-12-23", "label": "평시", "active_rule": "기본", "priority": 9,
        "vix": 15.0, "qqq_mdd": -0.02, "macro_light": "green", "vix_weather": "cruise",
        "gear_state": "standby", "action_items": action_items, "execution_feasibility": ef_err,
        "data_quality": {"level": "ok", "label": "정상"}, "portfolio_status": {"usable_for_actions": True},
        "annex_d_4tier": {"tier": "Green"}, "layer0": {"score": 0}, "layer1": {"score": 0},
    }
    snap = ops_console.build_operations_snapshot(
        regime=fake_regime,
        policy_snapshot={
            "as_of_date": "2026-12-23", "policy_version": "adaptive_growth_v2",
            "market_state": "Green", "migration_phase": "M1",
            "holdings": [], "band_rows": [], "structure_readiness": {},
        },
        risk_budget=rb_err,
        include_collection_health=False,
    )
    assert snap["portfolio"]["risk_budget"]["available"] is False
    assert snap["portfolio"]["risk_budget"]["cash_status"] == "UNAVAILABLE"
    assert api_core.canonical(snap)  # valid JSON, no NaN/crash

    # 3. Advisor packet, provider projection, deterministic facts, and PWA briefing_view compatibility.
    packet = ctx_builder.assemble_decision_packet(
        question="지금 상태는?",
        regime=fake_regime,
        planning_context={
            "portfolio_asof": "2026-12-23", "portfolio_revision": 1,
            "total_value_usd": None, "cash_usd": None, "cash_accounting_usd": None,
            "cash_reconciliation": {"status": "UNAVAILABLE"}, "holdings": [], "bands": {},
            "data_quality": {"level": "ok"}, "actions_usable": False,
        },
        operations_snapshot=snap,
    )
    assert packet["portfolio"]["risk_budget"]["available"] is False
    assert packet["portfolio"]["cash"]["settled_available_usd"] is None
    brief = projection.build_provider_decision_brief(packet)
    facts = advisor_eval.build_deterministic_facts(packet)
    assert brief["portfolio"]["cash"]["settled_available_usd"] is None
    assert facts["settled_cash_usd"] is None
    assert api_core.canonical(brief) and api_core.canonical(facts)

    # PWA briefing_view projection consumes the same packet cleanly with cash_usd=None.
    pwa_snapshot = {
        "portfolio": {"found": False, "daily_rows": [], "date": "2026-12-23", "price_asof": "2026-12-23"},
        "policy": {},
        "record_state": {"trade_revision": 1},
        "packet": packet,
    }
    pwa_view = ui_data.briefing_view(pwa_snapshot)
    assert pwa_view["cash_usd"] is None and pwa_view["state"] == "PENDING"
    assert api_core.canonical(pwa_view)

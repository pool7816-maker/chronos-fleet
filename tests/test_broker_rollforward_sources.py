"""Pinned source archives for the incremental broker history review."""
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import PureWindowsPath

import pytest

from broker_collection_execution import execute_plan
from broker_collection_plan import CHECKPOINT
import broker_collection_state as state
import broker_review_store
import broker_rollforward_baseline as baseline
from broker_rollforward_baseline import _toss_history
from broker_rollforward_sources import load_daily_windows
import installation_paths
from research_observations import digest
from run_broker_collection import account_scope_pin, source_scope_pin


_NOW = datetime(2026, 1, 8, 4, tzinfo=timezone.utc)
_RESOURCE = "toss.transactions"
_ACCOUNT, _CREDENTIAL_PIN = "24", "d" * 64
_SCOPE = {"resource": _RESOURCE, "account_scope_sha256": account_scope_pin("toss", _CREDENTIAL_PIN, account_seq=_ACCOUNT),
          "source_sha256": source_scope_pin(_RESOURCE)}


def _write(path, value):
    data = (json.dumps(value, sort_keys=True) + "\n").encode("utf-8")
    path.write_bytes(data)
    return state._hash(data)


def _manifest(folder):
    return {item.name: {"bytes": item.stat().st_size, "sha256": state._hash(item.read_bytes())}
            for item in folder.iterdir()}


@pytest.fixture
def private_archive(tmp_path, monkeypatch):
    root, evidence = tmp_path / "state", tmp_path / "evidence"
    root.mkdir()
    evidence.mkdir()
    monkeypatch.setattr(state, "_acl", lambda path, **kwargs: None)
    monkeypatch.setattr(broker_review_store, "_acl", lambda path, **kwargs: None)
    checkpoint = {
        "contract": CHECKPOINT, "scope": _SCOPE, "coverage_start": "2026-01-01",
        "last_covered_day": "2026-01-05", "evidence_sha256": "c" * 64,
        "previous_checkpoint_sha256": None, "plan_sha256": None, "completion_sha256": None,
    }
    seed = root / "seed.json"
    seed_pin = _write(seed, {"contract": state.SEED_CONTRACT, "credential_envelope_sha256": _CREDENTIAL_PIN,
        "requests": [{"scope": _SCOPE, "checkpoint": checkpoint, "expected_checkpoint_sha256": digest(checkpoint)}]})
    return root, evidence, seed, seed_pin


def _transaction(day):
    return {
        "transactionType": "BUY", "marketCountry": "US", "currency": "USD", "symbol": "ABC",
        "assetClass": "STOCK", "isinCode": None, "settled": True, "settlementDate": day,
        "transactionTime": None, "quantity": "0.01234", "filledPrice": "10", "amount": "0.1234",
        "netAmount": "0.1234", "commission": "0", "tax": "0", "exchangeRate": None, "isCancellation": False,
    }


def _reply(window, count, status, account):
    first, last = window["from_day"], window["to_day"]
    return {"status": status, "window": window, "result": {
        "broker": "TOSS", "read_only": True,
        "private_scope": {"account_seq": account, "from_date": first, "to_date": last},
        "summary": {"status": status, "row_count": count, "financial_import_allowed": False,
                    "pagination_complete": status == "COMPLETE", "transaction_type_filter": None,
                    "date_basis": "KST_SETTLEMENT_DATE"},
        "rows": [_transaction(last)] * count,
    }}


def _commit(private_archive, name, *, at=_NOW, count=2, status="COMPLETE", account=_ACCOUNT, partition=False):
    root, evidence, seed, seed_pin = private_archive
    previous = state.load_state(seed, seed_pin, state_root=root, evidence_root=evidence)
    folder = evidence / name
    folder.mkdir()

    def store(window, reply):
        return _write(folder / "window_01.json",
                      {"scope_window": window, "source_reply": reply, "recorded_at": at.isoformat(), "run_id": name})

    def fetch(window):
        reply = _reply(window, count, status, account)
        if partition:
            middle = (date.fromisoformat(window["to_day"]) - timedelta(days=1)).isoformat()
            slices = [(window["from_day"], middle), (window["to_day"], window["to_day"])]
            parts = [{"from_day": first, "to_day": last,
                      "result": _reply({**window, "from_day": first, "to_day": last}, count, status, account)["result"]}
                     for first, last in slices]
            reply["result"] = {"contract": "chronos.broker_collection_partition.v1", "segments": parts,
                "summary": {"status": status, "row_count": 2 * count, "reason_codes": []},
                "attempts": [{"from_day": window["from_day"], "to_day": window["to_day"],
                              "status": "PARTIAL", "reason_codes": ["TOSS_PAGE_LIMIT"]},
                             *[{"from_day": first, "to_day": last, "status": "COMPLETE", "reason_codes": []}
                               for first, last in slices]]}
        return reply

    result = execute_plan(previous.requests, now=at, fetch=fetch, store=store, max_window_days=7)
    result.update(seed_sha256=seed_pin, prior_pointer_sha256=previous.pointer_sha256, finished_at=at.isoformat())
    _write(folder / state.RESULT_NAME, result)
    if previous.pointer_raw is not None:
        (folder / state.PREVIOUS_NAME).write_bytes(previous.pointer_raw)
    manifest_pin = _write(folder / state.MANIFEST_NAME, {
        "contract": state.MANIFEST_CONTRACT, "seed_sha256": seed_pin,
        "financial_import_allowed": False, "files": _manifest(folder),
    })
    return _write(root / state.POINTER_NAME,
                  {"seed_sha256": seed_pin, "run_folder": name, "manifest_sha256": manifest_pin})


def _read(private_archive, **kwargs):
    return load_daily_windows(state_root=private_archive[0], evidence_root=private_archive[1],
                              now=_NOW + timedelta(days=2), **kwargs)


def test_partition_reads_all_rows_and_preserves_duplicate_multiplicity(private_archive):
    _commit(private_archive, "partition", count=151, partition=True)
    result = _read(private_archive)
    window, = result["windows"]
    assert result["reached_prior"] and not result["chain_limited"]
    assert result["latest_through"] == {_RESOURCE: "2026-01-07"}
    assert window["row_count"] == 302 == len(window["rows"])
    assert len({row["evidence_ref"] for row in window["rows"]}) == 302
    assert {row["day_candidates"][0] for row in window["rows"]} == {"2026-01-06", "2026-01-07"}
    assert all(row["quantity"] == "0.01234" for row in window["rows"])


def test_chain_reaches_prior_at_limit_and_partial_has_no_candidate_rows(private_archive):
    old = _commit(private_archive, "older")
    new = _commit(private_archive, "latest", at=_NOW + timedelta(days=1), status="PARTIAL")
    limited = _read(private_archive, max_runs=1)
    assert not limited["reached_prior"] and limited["chain_limited"]
    result = _read(private_archive, prior_pointer_sha256=old, max_runs=1)
    window, = result["windows"]
    assert result["current_pointer_sha256"] == new
    assert result["reached_prior"] and not result["chain_limited"]
    assert window["status"] == "PARTIAL" and window["row_count"] == 2 and not window["rows"]


@pytest.mark.parametrize("wrong_account", [False, True])
def test_tampered_member_or_wrong_account_blocks_chain(private_archive, wrong_account):
    _commit(private_archive, "older")
    _commit(private_archive, "latest", at=_NOW + timedelta(days=1), account="25" if wrong_account else _ACCOUNT)
    if not wrong_account:
        (private_archive[1] / "latest" / "window_01.json").write_bytes(b"{}\n")
    with pytest.raises(ValueError, match="ROLLFORWARD_EVIDENCE_UNAVAILABLE"):
        _read(private_archive)


@pytest.mark.windows_only
def test_pinned_archive_path_is_read_at_relocated_root_without_rewriting_config(private_archive, tmp_path, monkeypatch):
    legacy_parent = PureWindowsPath(tmp_path)
    system_root = legacy_parent / "chronos-system"
    legacy_folder = tmp_path / "chronos-data" / "record-rehearsals" / "fx_archive"
    output_root = tmp_path / "chronos-system" / "chronos-data" / "record-rehearsals"
    legacy_folder.mkdir(parents=True)
    output_root.mkdir(parents=True)
    monkeypatch.setattr(installation_paths, "_LEGACY_PARENT", legacy_parent)
    monkeypatch.setattr(installation_paths, "_SYSTEM_ROOT", system_root)
    monkeypatch.setattr(installation_paths, "_GROUPED", True)
    monkeypatch.setattr(baseline, "OUTPUT_ROOT", output_root)
    _write(legacy_folder / "source.json", {"rows": []})
    contract = "chronos.test.relocated_archive.v1"
    manifest = {"contract": contract, "financial_import_allowed": False, "files": _manifest(legacy_folder)}
    pin = _write(legacy_folder / "fx_manifest.json", manifest)
    entry = {"folder": str(legacy_folder), "sha256": pin, "account_scope_sha256": "b" * 64}
    before = dict(entry)

    with pytest.raises(ValueError, match="COLLECTION_SHA_REQUIRED"):
        baseline._folder({**entry, "sha256": "invalid"})
    with pytest.raises(FileNotFoundError):
        baseline._folder(entry)
    relocated = output_root / legacy_folder.name
    relocated.mkdir()
    for path in legacy_folder.iterdir():
        (relocated / path.name).write_bytes(path.read_bytes())
    assert baseline._folder(entry) == (relocated, pin)
    checked, files = baseline._pinned_archive(relocated, "fx_manifest.json", pin, contract)
    assert checked == manifest
    assert files == {"source.json": (legacy_folder / "source.json").read_bytes()}
    assert entry == before
    for unrelated in (str(tmp_path / "unrelated" / legacy_folder.name), str(legacy_folder / ".." / "fx_archive")):
        with pytest.raises(ValueError, match="ROLLFORWARD_ARCHIVE_PATH"):
            baseline._folder({**entry, "folder": unrelated})


def test_baseline_toss_transactions_bind_to_terminal_pages_and_preserve_closed_orders(private_archive, tmp_path):
    folder = tmp_path / "history"
    folder.mkdir()
    start, through, end = date(2021, 1, 1), date(2026, 1, 7), date(2026, 1, 8)
    envelope = {"contract": "chronos.private_period_history_probe.v1", "provider": "toss",
                "read_only": True, "db_writes": False, "financial_import_allowed": False,
                "from_date": start.isoformat(), "to_date": end.isoformat()}
    execution = {"filledQuantity": "1", "averageFilledPrice": "10", "filledAmount": "10",
                 "commission": "0", "tax": "0", "filledAt": None, "settlementDate": None}
    order = {"orderId": "1", "symbol": "ABC", "side": "BUY", "orderType": "LIMIT", "timeInForce": "DAY",
             "status": "FILLED", "quantity": "1", "currency": "USD", "orderedAt": "2026-01-08T00:00:00+09:00",
             "execution": execution}
    expected = {"transactions": [_transaction(through.isoformat())] * 2 + [_transaction(end.isoformat())],
                "OPEN": [], "CLOSED": [order]}
    raw_responses = []
    for name, rows in expected.items():
        field = "transactions" if name == "transactions" else "orders"
        params = {"from": start.isoformat(), "to": end.isoformat()}
        if field == "orders":
            params["status"] = name
        raw_responses.append({"path": "/api/v1/" + field, "http_status": 200, "params": params,
                              "data": {"result": {field: rows, "hasNext": False, "nextCursor": None}}})
    snapshot = {"broker": "TOSS", "read_only": True, "private_scope": {"account_seq": _ACCOUNT},
                "raw_responses": raw_responses, "summary": {
                    "pagination_complete": True, "financial_import_allowed": False,
                    "history_complete": dict.fromkeys(expected, True),
                    "scope": {"from": start.isoformat(), "to": end.isoformat(),
                              "orders_date_basis": "KST_ORDERED_AT", "transactions_date_basis": "KST_SETTLEMENT_DATE"},
                }}
    _write(folder / "history_result.json", {**envelope, "finished_at": _NOW.isoformat(),
          "resources": {name: {"status": "COMPLETE", "row_count": len(rows)} for name, rows in expected.items()}})
    _write(folder / "toss_snapshot.json", {**envelope, "snapshot": snapshot})
    manifest = {"contract": "chronos.private_period_history_manifest.v1", "financial_import_allowed": False,
                "provider": "toss", "from_date": start.isoformat(), "to_date": end.isoformat()}
    pin = _write(folder / "history_manifest.json", {**manifest, "files": _manifest(folder)})
    windows, orders = _toss_history(folder, pin, {_RESOURCE: _SCOPE}, start, through, _CREDENTIAL_PIN)
    assert windows["to_day"] == through.isoformat()
    assert windows["row_count"] == 2 and len({row["evidence_ref"] for row in windows["rows"]}) == 2
    assert [row["day_candidates"][0] for row in orders] == [end.isoformat()]

    raw_responses[-1]["data"]["result"].update(hasNext=True, nextCursor="not-exhausted")
    _write(folder / "toss_snapshot.json", {**envelope, "snapshot": snapshot})
    files = _manifest(folder)
    del files["history_manifest.json"]
    pin = _write(folder / "history_manifest.json", {**manifest, "files": files})
    with pytest.raises(ValueError, match="ROLLFORWARD_ARCHIVE_COVERAGE"):
        _toss_history(folder, pin, {_RESOURCE: _SCOPE}, start, through, _CREDENTIAL_PIN)

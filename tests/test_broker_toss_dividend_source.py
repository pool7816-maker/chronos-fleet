"""Synthetic closed-day Toss evidence, including full stored pagination."""
from datetime import datetime, timedelta, timezone
import json

import pytest

from broker_collection_execution import execute_plan
from broker_collection_plan import CHECKPOINT
from broker_collection_sources import fetch_window
import broker_collection_state as state
import broker_review_store
from broker_toss_dividend_source import load_dividend_day
from research_observations import digest
from run_broker_collection import account_scope_pin, source_scope_pin


_DAY = "2026-01-07"
_FIRST = datetime(2026, 1, 8, 3, tzinfo=timezone.utc)
_SECOND = _FIRST + timedelta(days=1)
_CREDENTIAL, _ACCOUNT = "d" * 64, "24"
_SCOPE = {"resource": "toss.transactions", "source_sha256": source_scope_pin("toss.transactions"),
          "account_scope_sha256": account_scope_pin("toss", _CREDENTIAL, account_seq=_ACCOUNT)}


def _write(path, body):
    raw = (json.dumps(body, sort_keys=True) + "\n").encode("utf-8")
    path.write_bytes(raw)
    return state._hash(raw)


@pytest.fixture
def archive(tmp_path, monkeypatch):
    root, evidence = tmp_path / "state", tmp_path / "evidence"
    root.mkdir()
    evidence.mkdir()
    monkeypatch.setattr(state, "_acl", lambda path, **kwargs: None)
    monkeypatch.setattr(broker_review_store, "_acl", lambda path, **kwargs: None)
    checkpoint = {"contract": CHECKPOINT, "scope": _SCOPE, "coverage_start": "2026-01-01",
                  "last_covered_day": "2026-01-05", "evidence_sha256": "c" * 64,
                  "previous_checkpoint_sha256": None, "plan_sha256": None, "completion_sha256": None}
    seed = root / "seed.json"
    pin = _write(seed, {"contract": state.SEED_CONTRACT, "credential_envelope_sha256": _CREDENTIAL,
                        "requests": [{"scope": _SCOPE, "checkpoint": checkpoint,
                                      "expected_checkpoint_sha256": digest(checkpoint)}]})
    return root, evidence, seed, pin


def _row(**changes):
    return {"transactionType": "DIVIDEND", "marketCountry": "US", "currency": "USD",
            "symbol": "ABC", "assetClass": "STOCK", "isinCode": None, "quantity": None,
            "filledPrice": None, "amount": "1.2", "commission": "0", "tax": "0.2",
            "netAmount": "1", "exchangeRate": "1312.50", "settlementDate": _DAY,
            "settled": True, "transactionTime": "2026-01-07T08:00:00+09:00",
            "isCancellation": False, **changes}


def _commit(archive, name, at, pages, *, mutate=None, account=_ACCOUNT):
    root, evidence, seed, seed_pin = archive
    prior = state.load_state(seed, seed_pin, state_root=root, evidence_root=evidence)
    folder = evidence / name
    folder.mkdir()

    def fetch(window):
        items = iter(enumerate(pages))

        def call(path, params, *, headers):
            assert path == "/api/v1/transactions" and headers == {"X-Tossinvest-Account": account}
            index, rows = next(items)
            if index:
                assert params["cursor"] == str(index)
            more = index + 1 < len(pages)
            return {"data": {"result": {"transactions": rows, "hasNext": more,
                                       "nextCursor": str(index + 1) if more else None}},
                    "headers": {}, "http_status": 200, "read_at": at.isoformat()}

        reply = fetch_window(window, call=call, account_seq=account, max_pages=5)
        if mutate:
            mutate(reply)
        return {key: reply[key] for key in ("window", "status", "result")}

    def store(window, reply):
        return _write(folder / "window_01.json", {"scope_window": window, "source_reply": reply,
                                                  "recorded_at": at.isoformat(), "run_id": name})

    result = execute_plan(prior.requests, now=at, fetch=fetch, store=store, max_window_days=7)
    result.update(seed_sha256=seed_pin, prior_pointer_sha256=prior.pointer_sha256, finished_at=at.isoformat())
    _write(folder / state.RESULT_NAME, result)
    if prior.pointer_raw is not None:
        (folder / state.PREVIOUS_NAME).write_bytes(prior.pointer_raw)
    files = {file.name: {"bytes": file.stat().st_size, "sha256": state._hash(file.read_bytes())}
             for file in folder.iterdir()}
    manifest = _write(folder / state.MANIFEST_NAME, {"contract": state.MANIFEST_CONTRACT,
                      "seed_sha256": seed_pin, "financial_import_allowed": False, "files": files})
    _write(root / state.POINTER_NAME, {"seed_sha256": seed_pin, "run_folder": name, "manifest_sha256": manifest})
    return folder


def _read(archive, *, day=_DAY, now=_SECOND):
    return load_dividend_day(day, now=now, state_root=archive[0], evidence_root=archive[1])


def test_explicit_api_settlement_policy_can_use_one_complete_closed_day(archive):
    _commit(archive,'single',_FIRST,[[_row(),_row()]])
    value=load_dividend_day(_DAY,now=_FIRST,state_root=archive[0],evidence_root=archive[1],minimum_observations=1)
    assert value['status']=='READY_FOR_REVIEW' and value['observation_count']==1 and len(value['rows'])==2
    assert _read(archive,now=_FIRST)['status']=='UNAVAILABLE'


def test_two_complete_runs_bind_pages_and_preserve_multiplicity(archive):
    original = [_row(), _row(), _row(symbol="DEF"), _row(settlementDate="2026-01-06")]
    _commit(archive, "older", _FIRST, [original[:2], original[2:]])
    formatted = _row(netAmount="1.000", exchangeRate="1312.5", transactionTime="2026-01-06T23:00:00+00:00")
    _commit(archive, "latest", _SECOND, [[_row(symbol="DEF")], [formatted, formatted]])
    evidence = _read(archive)
    assert evidence["status"] == "READY_FOR_REVIEW" and evidence["observation_count"] == 2
    assert evidence["account_scope_sha256"] == _SCOPE["account_scope_sha256"]
    assert evidence["collection_pointer_sha256"] == state._hash(state._read_pointer(archive[0]))
    assert evidence["content_sha256"] != digest(evidence["rows"])
    assert evidence["rows"].count({"ticker": "ABC", "net_cash_usd": "1", "reported_fx_rate": "1312.5"}) == 2
    assert "private_scope" not in evidence and len(evidence["rows"]) == 3


def test_empty_day_is_evidence_but_one_run_or_stale_pointer_is_not(archive):
    _commit(archive, "older", _FIRST, [[]])
    assert _read(archive, now=_FIRST)["status"] == "UNAVAILABLE"
    _commit(archive, "latest", _SECOND, [[]])
    assert _read(archive)["status"] == "READY_FOR_REVIEW"
    assert _read(archive)["rows"] == []
    assert _read(archive, now=_SECOND + timedelta(days=1))["status"] == "UNAVAILABLE"
    with pytest.raises(ValueError, match="TOSS_DIVIDEND_DAY_INVALID"):
        _read(archive, day="2026-01-09")


@pytest.mark.parametrize("change", [dict(netAmount="2"), dict(tax="0.1"), dict(isCancellation=True),
                                    dict(settled=False), dict(symbol=None)])
def test_changed_or_unresolved_day_never_exposes_rows(archive, change):
    _commit(archive, "older", _FIRST, [[_row()]])
    _commit(archive, "latest", _SECOND, [[_row(**change)]])
    result = _read(archive)
    assert result["status"] == "CHANGED_OR_INCOMPLETE"
    assert result["rows"] == [] and result["evidence_sha256"] is None


def test_same_kst_day_observations_do_not_corroborate(archive):
    _commit(archive, "first", _FIRST, [[_row()]])
    later = _FIRST + timedelta(hours=1)
    _commit(archive, "later", later, [[_row()]])
    assert _read(archive, now=later)["status"] == "UNAVAILABLE"


def test_corroborated_tax_change_changes_content_even_when_write_projection_is_equal(archive):
    _commit(archive, "older", _FIRST, [[_row()]])
    _commit(archive, "latest", _SECOND, [[_row()]])
    first = _read(archive)
    later = _SECOND + timedelta(days=1)
    revised = _row(tax="0.3", amount="1.3")
    _commit(archive, "revised", later, [[revised]])
    _commit(archive, "repeated", later + timedelta(days=1), [[revised]])
    second = _read(archive, now=later + timedelta(days=1))
    assert first["status"] == second["status"] == "READY_FOR_REVIEW"
    assert first["rows"] == second["rows"]
    assert first["content_sha256"] != second["content_sha256"]


def test_pointer_changed_during_read_is_unavailable(archive, monkeypatch):
    _commit(archive, "older", _FIRST, [[_row()]])
    _commit(archive, "latest", _SECOND, [[_row()]])
    raw = state._read_pointer(archive[0])
    pointers = iter((raw, None))
    monkeypatch.setattr(state, "_read_pointer", lambda _: next(pointers))
    result = _read(archive)
    assert result["status"] == "UNAVAILABLE" and result["collection_pointer_sha256"] is None


@pytest.mark.parametrize("problem", ["account", "pagination", "projection", "manifest"])
def test_fail_closed_on_invalid_protected_source(archive, problem):
    _commit(archive, "older", _FIRST, [[_row()]])

    def mutate(reply):
        if problem == "pagination":
            reply["result"]["raw_responses"][-1]["data"]["result"].update(hasNext=True, nextCursor="extra")
        if problem == "projection":
            reply["result"]["rows"][0]["netAmount"] = "2"

    folder = _commit(archive, "latest", _SECOND, [[_row()]], mutate=mutate,
                     account="25" if problem == "account" else _ACCOUNT)
    if problem == "manifest":
        (folder / "window_01.json").write_bytes(b"{}\n")
    result = _read(archive)
    assert result["status"] in {"UNAVAILABLE", "CHANGED_OR_INCOMPLETE"}
    assert result["rows"] == [] and result["evidence_sha256"] is None

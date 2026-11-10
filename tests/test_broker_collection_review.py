"""Read-only daily evidence review using synthetic committed bundles."""
from datetime import date, datetime, timedelta, timezone
import json

import pytest
from streamlit.testing.v1 import AppTest

from broker_collection_execution import execute_plan
from broker_collection_plan import CHECKPOINT
from broker_collection_review import load_broker_collection_review
import broker_collection_state as state
import broker_review_store
from research_observations import digest


_NOW = datetime(2026, 1, 8, 4, tzinfo=timezone.utc)
_TRANSACTIONS = "toss.transactions"
_CASH = "toss.cash"


def _write(path, body):
    raw = (json.dumps(body, sort_keys=True) + "\n").encode("utf-8")
    path.write_bytes(raw)
    return state._hash(raw)


def _scope(resource):
    return {"resource": resource, "account_scope_sha256": "a" * 64, "source_sha256": "b" * 64}


@pytest.fixture
def archive(tmp_path, monkeypatch):
    root, evidence = tmp_path / "state", tmp_path / "evidence"
    root.mkdir()
    evidence.mkdir()
    monkeypatch.setattr(state, "_acl", lambda path, **kwargs: None)
    monkeypatch.setattr(broker_review_store, "_acl", lambda path, **kwargs: None)
    scope = _scope(_TRANSACTIONS)
    checkpoint = {
        "contract": CHECKPOINT, "scope": scope, "coverage_start": "2026-01-01",
        "last_covered_day": "2026-01-05", "evidence_sha256": "c" * 64,
        "previous_checkpoint_sha256": None, "plan_sha256": None, "completion_sha256": None,
    }
    requests = [
        {"scope": scope, "checkpoint": checkpoint, "expected_checkpoint_sha256": digest(checkpoint)},
        {"scope": _scope(_CASH), "checkpoint": None, "expected_checkpoint_sha256": None},
    ]
    seed = root / "seed.json"
    pin = _write(seed, {"contract": state.SEED_CONTRACT, "credential_envelope_sha256": "d" * 64,
                        "requests": requests})
    return root, evidence, seed, pin


def _reply(window, status):
    if window["scope"]["resource"] == _TRANSACTIONS:
        row = {
            "transactionType": "BUY", "marketCountry": "US", "currency": "USD", "symbol": "ABC",
            "settled": True, "settlementDate": window["to_day"], "transactionTime": None,
            "quantity": "0.01234", "filledPrice": "10", "amount": "0.1234", "netAmount": "0.1234",
            "commission": "0", "tax": "0", "isCancellation": False,
        }
        rows = [row, row]
    else:
        rows = [{"currency": "KRW", "cashBuyingPower": "100"}, {"currency": "USD", "cashBuyingPower": "23.456"}]
    return {"status": status, "window": window,
            "result": {"summary": {"status": status, "row_count": len(rows)},
                       "rows": rows, "private_scope": {"account_seq": "PRIVATE-ACCOUNT"}}}


def _commit(archive, name, *, at=_NOW, status="COMPLETE", reply_fn=_reply):
    root, evidence, seed, seed_pin = archive
    previous = state.load_state(seed, seed_pin, state_root=root, evidence_root=evidence)
    folder = evidence / name
    folder.mkdir()
    count = 0

    def store(window, reply):
        nonlocal count
        count += 1
        return _write(folder / f"window_{count:02d}.json", {
            "scope_window": window, "source_reply": reply, "recorded_at": at.isoformat(), "run_id": name,
        })

    result = execute_plan(previous.requests, now=at, fetch=lambda window: reply_fn(window, status),
                          store=store, max_window_days=7)
    result.update(seed_sha256=seed_pin, prior_pointer_sha256=previous.pointer_sha256, finished_at=at.isoformat())
    _write(folder / state.RESULT_NAME, result)
    if previous.pointer_raw is not None:
        (folder / state.PREVIOUS_NAME).write_bytes(previous.pointer_raw)
    files = {file.name: {"bytes": file.stat().st_size, "sha256": state._hash(file.read_bytes())}
             for file in folder.iterdir()}
    manifest_pin = _write(folder / state.MANIFEST_NAME, {
        "contract": state.MANIFEST_CONTRACT, "seed_sha256": seed_pin,
        "financial_import_allowed": False, "files": files,
    })
    # The synthetic current pointer represents the collector's CAS commit.
    _write(root / state.POINTER_NAME,
           {"seed_sha256": seed_pin, "run_folder": name, "manifest_sha256": manifest_pin})
    return folder


def _review(archive, *, now=_NOW + timedelta(days=2)):
    return load_broker_collection_review(state_root=archive[0], evidence_root=archive[1], now=now)


def test_partial_latest_keeps_last_complete_rows_and_reports_the_gap(archive):
    _commit(archive, "first")
    _commit(archive, "second", at=_NOW + timedelta(days=1), status="PARTIAL")
    review = _review(archive)
    resources = review["resources"]
    history = resources[_TRANSACTIONS]
    assert history["attempt"]["status"] == "PARTIAL"
    assert history["last_day"] == "2026-01-07" and history["gap_days"] == 2
    assert history["complete"]["row_count"] == 2
    assert history["complete"]["rows"][0] == history["complete"]["rows"][1]
    cash = resources[_CASH]
    assert cash["attempt"]["status"] == "PARTIAL"
    assert cash["complete"]["rows"][-1] == {"currency": "USD", "buying_power": "23.456"}
    assert cash["attempt"]["run_evidence"] != cash["complete"]["run_evidence"]
    assert cash["attempt"]["evidence_sha256"] != cash["complete"]["evidence_sha256"]
    assert cash["attempt"]["account_scope_sha256"] == cash["complete"]["account_scope_sha256"]
    assert "PRIVATE-ACCOUNT" not in json.dumps(review)
    assert sorted(path.name for path in archive[0].iterdir()) == ["current.json", "seed.json"]


def test_tampered_latest_is_rejected_without_returning_older_data(archive):
    _commit(archive, "first")
    folder = _commit(archive, "second", at=_NOW + timedelta(days=1))
    (folder / "window_01.json").write_bytes(b"{}\n")
    with pytest.raises(ValueError, match="COLLECTION_REVIEW_UNAVAILABLE"):
        _review(archive)


def _partition_reply(window, status):
    reply = _reply(window, status)
    if window["scope"]["resource"] == _TRANSACTIONS:
        segments = []
        middle = (date.fromisoformat(window["to_day"]) - timedelta(days=1)).isoformat()
        for start, end in ((window["from_day"], middle), (window["to_day"], window["to_day"])):
            segment = {**window, "from_day": start, "to_day": end}
            segments.append({"from_day": start, "to_day": end, "result": _reply(segment, status)["result"]})
        reply["result"] = {
            "contract": "chronos.broker_collection_partition.v1", "segments": segments,
            "summary": {"status": status, "row_count": 4, "reason_codes": []},
            "attempts": [{"from_day": window["from_day"], "to_day": window["to_day"],
                          "status": "PARTIAL", "reason_codes": ["TOSS_PAGE_LIMIT"]},
                         *[{"from_day": item["from_day"], "to_day": item["to_day"],
                            "status": status, "reason_codes": []} for item in segments]],
        }
    return reply


def test_split_contiguous_windows_keep_same_amount_rows_as_distinct_observations(archive):
    _commit(archive, "split", reply_fn=_partition_reply)
    history = _review(archive)["resources"][_TRANSACTIONS]["complete"]
    assert history["row_count"] == 4
    assert [row["day"] for row in history["rows"]] == ["2026-01-06", "2026-01-06", "2026-01-07", "2026-01-07"]


def _app():
    import streamlit as st
    from ui.broker_collection_panel import render_broker_collection_panel

    def load():
        st.session_state["loads"] = st.session_state.get("loads", 0) + 1
        return st.session_state["review"]

    render_broker_collection_panel(load_review=load)


def test_streamlit_loads_only_on_click_and_labels_previous_cash(archive):
    _commit(archive, "first")
    _commit(archive, "second", at=_NOW + timedelta(days=1), status="PARTIAL")
    app = AppTest.from_function(_app)
    app.session_state["review"] = _review(archive)
    app.run()
    assert not app.exception and "loads" not in app.session_state
    app.button(key="broker_collection_load").click().run()
    assert not app.exception and app.session_state["loads"] == 1
    app.selectbox(key="broker_collection_resource").set_value(_CASH).run()
    assert not app.exception and app.session_state["loads"] == 1
    assert app.dataframe[1].value["주문 가능 금액"].tolist() == ["100.00", "23.46"]
    assert any("이전에 검증한 자료" in warning.value for warning in app.warning)

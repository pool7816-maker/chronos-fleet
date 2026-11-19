"""Bind native Toss settlement rows to the complete published day selection."""

from copy import deepcopy
from datetime import timedelta

import pytest

import broker_meritz_native_history as source
from broker_history_projection import project_toss
from tests.test_broker_toss_dividend_source import (
    _CREDENTIAL, _DAY, _FIRST, _SCOPE, _commit, _row, archive as toss_archive,
)


def _publication(monkeypatch, *, seed, manifest, evidence, rows, pointer=None):
    scope = deepcopy(_SCOPE)
    config = {"from_day": _DAY, "baseline_through": _DAY, "seed_sha256": seed,
              "archives": {"toss_history": {"account_scope_sha256": scope["account_scope_sha256"]}}}
    selected = {"manifest_sha256": manifest, "evidence_ref": evidence,
                "rows": project_toss(rows, [], source_pin=evidence)}
    cell = {"resource": "toss.transactions", "day": _DAY, "selected": selected,
            "latest_attempt": {"status": "COMPLETE", "manifest_sha256": manifest,
                               "evidence_ref": evidence}}
    generation = {"published_at": _FIRST.isoformat(),
                  "collection_pointer_sha256": None if pointer is None else source.state._hash(pointer),
                  "merged": {"to_day": _DAY, "scopes": [scope], "days": [cell]}}
    monkeypatch.setattr(source, "load_published", lambda **_: (config, generation, True))
    return cell, generation


def _load(root, **kwargs):
    return source.load_toss_native_days(event_kinds={"DEPOSIT", "WITHDRAWAL", "TRANSFER"},
                                        now=_FIRST + timedelta(minutes=1), state_root=root, **kwargs)


@pytest.fixture
def published_baseline(monkeypatch, tmp_path):
    rows = [_row(transactionType="DEPOSIT"), _row(transactionType="SECURITIES_TRANSFER_OUT")]
    archive_pin, evidence_pin = "a" * 64, "e" * 64
    cell, generation = _publication(monkeypatch, seed="c" * 64, manifest=archive_pin,
                                    evidence=evidence_pin, rows=rows)
    monkeypatch.setattr(source.state, "_root", lambda path, **_: path)
    monkeypatch.setattr(source.state, "_read_pointer", lambda _: None)
    monkeypatch.setattr(source.state, "_load_seed", lambda *args: (_CREDENTIAL, [{"scope": _SCOPE}]))
    monkeypatch.setattr(source, "_folder", lambda _: (tmp_path, archive_pin))

    def archive(*_, native_transactions):
        native_transactions[evidence_pin] = rows

    monkeypatch.setattr(source, "_toss_history", archive)
    return cell, generation, rows


def test_toss_legacy_direction_comes_from_exact_native_source(published_baseline, tmp_path):
    cell, _, rows = published_baseline
    assert _load(tmp_path) == ({_DAY: rows}, _DAY, 0)
    projected = cell["selected"]["rows"]
    for item in projected:
        item.pop("source_flow")
    assert _load(tmp_path) == ({_DAY: rows}, _DAY, 0)
    projected[0]["source_flow"] = "IN"
    with pytest.raises(ValueError, match="TOSS_NATIVE_HISTORY_PUBLISHED_ROWS"):
        _load(tmp_path)
    projected[1]["source_flow"] = "IN"
    with pytest.raises(ValueError, match="TOSS_NATIVE_HISTORY_PUBLISHED_ROWS"):
        _load(tmp_path)
    projected[1]["source_flow"] = "OUT"
    assert _load(tmp_path) == ({_DAY: rows}, _DAY, 0)
    cell["latest_attempt"]["status"] = "PARTIAL"
    assert _load(tmp_path) == ({}, _DAY, 1)


def test_toss_published_account_scope_must_match_protected_seed(published_baseline, tmp_path):
    _, generation, _ = published_baseline
    generation["merged"]["scopes"][0]["account_scope_sha256"] = "b" * 64
    with pytest.raises(ValueError, match="TOSS_NATIVE_HISTORY_ACCOUNT_SCOPE"):
        _load(tmp_path)


def test_toss_must_still_be_current_after_replaying_native_rows(published_baseline, tmp_path, monkeypatch):
    config, generation, _ = source.load_published()
    snapshots = iter([(config, generation, True), (config, generation, False)])
    monkeypatch.setattr(source, "load_published", lambda **_: next(snapshots))
    with pytest.raises(ValueError, match="TOSS_NATIVE_HISTORY_SOURCE_CHANGED"):
        _load(tmp_path)


def test_toss_recent_complete_window_replays_all_same_day_rows(toss_archive, monkeypatch):
    root, evidence_root, _, seed_pin = toss_archive
    rows = [_row(transactionType="DEPOSIT"), _row(transactionType="DIVIDEND")]
    _commit(toss_archive, "cash-proof", _FIRST, [[rows[0]], [rows[1]]])
    pointer = source.state._read_pointer(root)
    metadata = source.state._parse_pointer(pointer, seed_pin)
    manifest = metadata["manifest_sha256"]
    result, _, files = source.state._bundle(evidence_root / "cash-proof", evidence_root, manifest, seed_pin)
    (resource, _, _, _, window_pin), = source._run_windows(
        result, files, "cash-proof", {"toss.transactions": _SCOPE}, _FIRST)
    assert resource == "toss.transactions"
    _publication(monkeypatch, seed=seed_pin, manifest=manifest, evidence=window_pin, rows=rows, pointer=pointer)
    monkeypatch.setattr(source, "_folder", lambda _: (root, "a" * 64))
    monkeypatch.setattr(source, "_toss_history", lambda *_, native_transactions: None)
    assert _load(root, evidence_root=evidence_root) == ({_DAY: rows}, _DAY, 0)

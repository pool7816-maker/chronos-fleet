"""Disposable, captured period generation and independent note edits with immutable history."""
import base64
from datetime import timedelta
import hashlib
import json
from pathlib import Path
import secrets
import sqlite3
import uuid
import zlib

import pytest
import database
import platform_api_core as core
import platform_commands as commands
import platform_period_commands as periods
import platform_portfolio_commands as manage
from period_document_store import pack, unpack, period_range
from tests.test_platform_api import OWNER, ORIGIN, asgi, write_headers
from platform_api import AccessPolicy, create_app


@pytest.fixture(autouse=True)
def no_financial_effect(monkeypatch):
    import analyzers.mutation_sync as sync
    monkeypatch.setattr(sync, "synchronize_policy_dependents", lambda *a, **k: pytest.fail("no policy mutation"))
    monkeypatch.setattr(sync, "synchronize_portfolio_dependents", lambda *a, **k: pytest.fail("no financial mutation"))


def target(kind="monthly", note=False):
    today = database.kst_today()
    y, w, _ = today.isocalendar()
    keys = {"weekly": f"{y}-W{w:02d}", "monthly": today.strftime("%Y-%m"),
            "quarterly": f"{today.year}-Q{(today.month-1)//3+1}", "yearly": str(today.year)}
    return {"kind": "PERIOD_NOTE" if note else "PERIOD", "period_type": kind, "period_key": keys[kind]}


def request(kind="monthly", note=None):
    t = target(kind, note is not None)
    read = manage.read_target(t)
    body = {"period_type": t["period_type"], "period_key": t["period_key"]}
    if note is not None:
        command = "COMMANDER_NOTE_SET"; body["note"] = note
    else:
        command = "PERIOD_DOCUMENT_BUILD"
        body.update(regenerate=read["value"]["id"] is not None, expected_input_revision=read["generation"]["input_revision"],
                    expected_document_sha256=read["generation"]["content_sha256"])
    return {"contract_version": 1, "command": command, "request_id": str(uuid.uuid4()), "target": t,
            "expected_state_token": read["record_state"]["state_token"], "expected_target_sha256": read["target_sha256"],
            "confirmed": True, "body": body}


def save(value, guard=lambda _: {"test": True}):
    return commands.execute(OWNER, value, writes_enabled=True, new_record_guard=guard)


def preview(value):
    return manage.preview({k: v for k, v in value.items() if k not in {"contract_version", "request_id", "confirmed"}})


@pytest.mark.parametrize("kind", ["weekly", "monthly", "quarterly", "yearly"])
def test_same_snapshot_build_preview_atomic_history_and_replay(temp_db, kind):
    value = request(kind)
    before = Path(temp_db.path).read_bytes()
    p = preview(value)
    assert p["scope"] == "NONE" and p["after"]["coverage"]["snapshot_count"] == 0
    assert Path(temp_db.path).read_bytes() == before
    result = save(value)
    assert result["refresh"]["status"] == "complete" and result["receipt"]["facts"]["note_preserved"]
    assert not result["receipt"]["facts"]["execution_authority"]
    stored = database.load_period_document(value["target"]["period_type"], value["target"]["period_key"])
    assert stored["end_date"] <= database.kst_today().isoformat()
    after = Path(temp_db.path).read_bytes()
    assert save(value, lambda _: pytest.fail("no replay generation or guard"))["replayed"]
    assert Path(temp_db.path).read_bytes() == after
    q = {k: value["target"][k] for k in ("period_type", "period_key")}
    h = periods.history(OWNER, q)
    assert h["matched_count"] == 1
    history = periods.history_entry(OWNER, {**q, "request_id": value["request_id"]})
    assert history["integrity_verified"] and history["before"]["document"] is None
    assert history["after"]["document"]["summary"] == stored["summary"]


def test_independent_cas_preserves_concurrent_note_and_auto_changes(temp_db):
    save(request())
    build = request()
    note = request(note="  원문 메모\n두 번째 줄  ")
    save(note)
    save(build)  # Current note does not invalidate or get overwritten by an automatic rebuild.
    t = target()
    assert database.load_period_document(t["period_type"], t["period_key"])["commander_note"] == note["body"]["note"]
    next_note = request(note="다음 메모")
    save(request())
    save(next_note)  # Automatic fields do not invalidate a note-only selection.
    current = database.load_period_document(t["period_type"], t["period_key"])
    assert current["commander_note"] == "다음 메모"
    stale = request(note="낡은 메모")
    save(request(note="새 메모"))
    with pytest.raises(core.APIError) as error:
        save(stale)
    assert error.value.code == "STALE_TARGET"


@pytest.mark.parametrize("command", ["build", "note"])
@pytest.mark.parametrize("failure", ["admission", "audit", "receipt"])
def test_entire_document_note_history_and_receipt_roll_back(temp_db, command, failure):
    save(request())
    value = request(note="다른 메모") if command == "note" else request()
    if failure != "admission":
        with database.db_session(write=True) as con:
            con.execute("CREATE TRIGGER fail_period BEFORE INSERT ON platform_command_" + failure + " BEGIN SELECT RAISE(ABORT,'fixture'); END")
    before = Path(temp_db.path).read_bytes(); calls = []
    def guard(con):
        calls.append(1)
        if failure == "admission" and len(calls) == 2:
            raise core.APIError("BACKUP_NOT_READY", "expired", 503)
        return {"test": True}
    with pytest.raises((core.APIError, sqlite3.IntegrityError)):
        save(value, guard)
    assert len(calls) == (2 if failure == "admission" else 1)
    assert Path(temp_db.path).read_bytes() == before
    with pytest.raises(core.APIError) as missing:
        core.get_receipt(OWNER, value["request_id"])
    assert missing.value.code == "RECEIPT_NOT_FOUND"


def test_source_changes_and_candidate_changes_are_rejected_before_overwrite(temp_db):
    value = request()
    with database.db_session(write=True) as con:
        con.execute("INSERT INTO period_snapshot(date,growth_score) VALUES (?,?)", (database.kst_today().isoformat(), 1.0))
    for action in (preview, save):
        with pytest.raises(core.APIError) as error:
            action(value)
        assert error.value.code == "STALE_PERIOD_INPUTS"
    value = request()
    value["body"]["expected_document_sha256"] = "0" * 64
    with pytest.raises(core.APIError) as error:
        preview(value)
    assert error.value.code == "STALE_PERIOD_INPUTS"


def test_note_empty_is_explicit_missing_document_is_not_success(temp_db):
    with pytest.raises(core.APIError) as missing:
        save(request(note="메모"))
    assert missing.value.code == "TARGET_NOT_FOUND"
    assert not database.update_commander_note("monthly", target()["period_key"], "missing")
    save(request());save(request(note="과거 원문"));save(request(note=""))
    t = target()
    assert database.load_period_document(t["period_type"], t["period_key"])["commander_note"] == ""
    latest = periods.history(OWNER, {"period_type": t["period_type"], "period_key": t["period_key"]})["items"][0]
    h = periods.history_entry(OWNER, {"period_type": t["period_type"], "period_key": t["period_key"], "request_id": latest["request_id"]})
    assert h["before"]["note"] == "과거 원문" and h["after"]["note"] == ""


def test_large_legacy_document_survives_losslessly_in_before_history(temp_db):
    t = target()
    original = "이전 자동 결산 원문\n" * 30000
    start, end = period_range(t["period_type"], t["period_key"])
    assert database.save_period_document(t["period_type"], t["period_key"], {
        "start_date": start.isoformat(), "end_date": end.isoformat(), "summary": original, "commander_note": "보존할 메모"}, True)
    value = request()
    save(value)
    h = periods.history_entry(OWNER, {k: t[k] for k in ("period_type", "period_key")} | {"request_id": value["request_id"]})
    assert h["before"]["document"]["summary"] == original
    assert database.load_period_document(t["period_type"], t["period_key"])["commander_note"] == "보존할 메모"


def test_codec_size_hash_noncanonical_and_compression_bomb_checks():
    text = {"summary": "자료" * 100000}
    archive = pack(text)
    assert unpack(archive) == text
    for change in ({"sha256": "0"*64}, {"size_bytes": archive["size_bytes"]+1}, {"data": "not base64!"}):
        with pytest.raises(ValueError):
            unpack({**archive, **change})
    raw = b"a" * 2100000
    bomb = {**archive, "size_bytes": 1, "data": base64.b64encode(zlib.compress(raw)).decode(), "sha256": hashlib.sha256(raw).hexdigest()}
    with pytest.raises(ValueError):
        unpack(bomb)
    with pytest.raises(ValueError):
        pack({"raw": secrets.token_hex(180000)})


@pytest.mark.parametrize("kind,key", [("weekly", "2025-W53"), ("weekly", "2026-W00"), ("monthly", "2026-13"),
    ("quarterly", "2026-Q5"), ("yearly", "2026.0"), ("MONTHLY", "2026-10"), ("daily", "2026-10-01")])
def test_invalid_periods_have_no_alias_or_rollover(kind, key):
    with pytest.raises(ValueError):
        period_range(kind, key)


def test_current_period_is_asof_bounded_and_future_rows_are_not_backdated(temp_db):
    today = database.kst_today()
    with database.db_session(write=True) as con:
        con.execute("INSERT INTO period_snapshot(date,growth_score) VALUES (?,?)", ((today+timedelta(days=1)).isoformat(), 4.0))
    read = manage.read_target(target("yearly"))
    evidence = read["generation"]["input_evidence"]
    assert evidence["read_through"] == today.isoformat() and evidence["snapshot_count"] == 0
    assert read["generation"]["document"]["snapshot_count"] == 0


def test_caught_write_attempt_inside_legacy_generator_still_fails_snapshot(temp_db, monkeypatch):
    from analyzers import snapshot_engine as engine
    def bad(*a, **k):
        try:
            database.get_connection().execute("DELETE FROM period_snapshot")
        except sqlite3.DatabaseError:
            pass
        return {"summary": "wrong"}
    monkeypatch.setattr(engine, "build_monthly_document", bad)
    before = Path(temp_db.path).read_bytes()
    with pytest.raises(Exception, match="CAPTURE_READ_FAILED_OR_FORBIDDEN"):
        manage.read_target(target())
    assert Path(temp_db.path).read_bytes() == before


def test_asgi_preview_disabled_write_and_owner_boundary(temp_db):
    app = create_app(AccessPolicy(OWNER, ORIGIN))
    value = request()
    p = {k: v for k, v in value.items() if k not in {"contract_version", "request_id", "confirmed"}}
    assert asgi(app, "/api/v1/command-preview", method="POST", body=json.dumps(p).encode(), headers=write_headers())[0] == 200
    assert asgi(app, "/api/v1/commands", method="POST", body=json.dumps(value).encode(), headers=write_headers())[0] == 403
    assert asgi(app, "/api/v1/manage/period-history", headers=[])[0] == 401


def test_history_paging_owner_and_period_binding(temp_db):
    value = request();save(value)
    for n in range(21):
        save(request(note=f"메모 {n}"))
    q = {k: value["target"][k] for k in ("period_type", "period_key")}
    first = periods.history(OWNER, q)
    second = periods.history(OWNER, {**q, "offset": "20"})
    assert len(first["items"]) == 20 and first["next_offset"] == 20
    assert len(second["items"]) == 2 and second["next_offset"] is None
    assert not ({x["request_id"] for x in first["items"]} & {x["request_id"] for x in second["items"]})
    assert periods.history("another@example.com", q)["matched_count"] == 0
    with pytest.raises(core.APIError):
        periods.history_entry("another@example.com", {**q, "request_id": value["request_id"]})
    with pytest.raises(core.APIError):
        periods.history_entry(OWNER, {**q, "period_key": "2026-01", "request_id": value["request_id"]})
    app = create_app(AccessPolicy(OWNER, ORIGIN))
    from urllib.parse import urlencode
    async def with_query(scope, receive, send):
        await app({**scope, "query_string": urlencode(q).encode()}, receive, send)
    status, headers, raw = asgi(with_query, "/api/v1/manage/period-history")
    assert status == 200 and json.loads(raw)["matched_count"] == 22
    assert headers[b"cache-control"] == b"no-store"


def test_incompressible_previous_document_refuses_overwrite(temp_db):
    t = target();start, end = period_range(t["period_type"], t["period_key"])
    assert database.save_period_document(t["period_type"], t["period_key"],
        {"start_date": start.isoformat(), "end_date": end.isoformat(), "summary": secrets.token_hex(180000)})
    value = request();before = Path(temp_db.path).read_bytes()
    with pytest.raises(core.APIError, match="보존|한도"):
        save(value)
    assert Path(temp_db.path).read_bytes() == before


def test_unexpected_trigger_cannot_overwrite_note_on_regeneration(temp_db):
    save(request());save(request(note="메모 원본"));value = request()
    with database.db_session(write=True) as con:
        con.execute("CREATE TRIGGER corrupt_note AFTER UPDATE OF summary ON period_document "
                    "BEGIN UPDATE period_document SET commander_note='changed' WHERE id=NEW.id; END")
    before = Path(temp_db.path).read_bytes()
    with pytest.raises(core.APIError, match="메모 보존"):
        save(value)
    assert Path(temp_db.path).read_bytes() == before

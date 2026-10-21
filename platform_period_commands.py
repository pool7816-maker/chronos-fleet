"""Same-snapshot period documents, independent note CAS, and lossless v13 history."""
import hashlib
import json
from pathlib import Path
import platform
import re

import platform_api_core as core
from period_document_store import period_range, pack, unpack

COMMANDS = frozenset({"PERIOD_DOCUMENT_BUILD", "COMMANDER_NOTE_SET"})
TARGETS = {"PERIOD", "PERIOD_NOTE"}
SOURCE_FILES = ("analyzers/snapshot_engine.py", "analyzers/period_analytics.py", "database.py",
                "analyzers/ai_context.py", "analyzers/shadow_portfolio.py", "numeric_utils.py", "config.py", "requirements.txt",
                "platform_period_commands.py", "period_document_store.py", "decision_snapshot.py", "platform_api_core.py")


def validate_target(target):
    from database import kst_today
    core._fields(target, ("kind", "period_type", "period_key"))
    if target["kind"] not in TARGETS:
        raise ValueError("결산 또는 사용자 메모를 선택하세요.")
    start, end = period_range(target["period_type"], target["period_key"])
    if start > kst_today():
        raise ValueError("아직 시작하지 않은 기간입니다.")
    return target["kind"]


def _raw(con, target):
    from database import _DOC_AUTO_FIELDS
    columns = ("id", "period_type", "period_key", *_DOC_AUTO_FIELDS, "commander_note")
    row = con.execute("SELECT " + ",".join(columns) + " FROM period_document WHERE period_type=? AND period_key=?",
                      (target["period_type"], target["period_key"])).fetchone()
    return dict(zip(columns, row)) if row else None


def _head(con, target):
    if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='platform_command_audit'").fetchone():
        return (0, None)
    command = "PERIOD_DOCUMENT_BUILD" if target["kind"] == "PERIOD" else "COMMANDER_NOTE_SET"
    return con.execute("SELECT COUNT(*),MAX(rowid) FROM platform_command_audit WHERE object_type=? AND object_key=?",
                       (command, core.canonical(target))).fetchone()


def snapshot(con, target):
    from database import _DOC_AUTO_FIELDS
    kind = validate_target(target)
    row = _raw(con, target)
    state = {"id": row["id"] if row else None, "history_head": _head(con, target)}
    if kind == "PERIOD":
        state["auto"] = {k: row[k] for k in _DOC_AUTO_FIELDS} if row else None
    else:
        state["note"] = row["commander_note"] if row else None
    return state


def _display(auto):
    from database import _row_to_document
    if auto is None:
        return None
    return _row_to_document(tuple(auto.values()), list(auto))


def generation(con, target):
    """Legacy arithmetic, bounded to KST today, read entirely through one captured transaction."""
    from database import _DOC_AUTO_FIELDS, kst_today, get_connection
    from decision_snapshot import capture_read_segment
    from analyzers import snapshot_engine as engine
    day = kst_today().isoformat()
    start, end = period_range(target["period_type"], target["period_key"])
    observed_end = min(day, end.isoformat())
    year = int(target["period_key"][:4])
    kind = target["period_type"]
    with capture_read_segment(con) as queries:
        count, first, last = get_connection().execute("SELECT COUNT(*),MIN(date),MAX(date) FROM period_snapshot WHERE date>=? AND date<=?",
                                         (start.isoformat(), observed_end)).fetchone()
        if kind == "weekly":
            doc = engine.build_weekly_document(year, int(target["period_key"][-2:]), save=False, as_of_date=day)
        elif kind == "monthly":
            doc = engine.build_monthly_document(year, int(target["period_key"][-2:]), save=False, as_of_date=day)
        elif kind == "quarterly":
            doc = engine.build_quarterly_document(year, int(target["period_key"][-1:]), save=False, as_of_date=day)
        else:
            doc = engine.build_yearly_document(year, save=False, as_of_date=day)
    candidate = {key: doc.get(key) for key in _DOC_AUTO_FIELDS if key != "generated_at"}
    root = Path(__file__).resolve().parent
    source_hashes = {name: hashlib.sha256((root / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest() for name in SOURCE_FILES}
    evidence = {"contract": "chronos.period_inputs.v1", "as_of_date": day, "period_start": start.isoformat(),
                "period_end": end.isoformat(), "read_through": observed_end, "in_progress": end.isoformat() > day,
                "snapshot_count": count, "first_snapshot_date": first, "last_snapshot_date": last,
                "python": platform.python_version(), "source_files_sha256": source_hashes,
                "queries": [{"sql": q["sql"], "parameters": q["parameters"], "columns": q["columns"],
                            "row_count": len(q["rows"]), "rows_sha256": core.digest(q["rows"])} for q in queries]}
    # Original rows remain DB inputs; this is a consumed-input identity, not a frozen research capsule.
    return {"document": candidate, "content_sha256": core.digest(candidate),
            "input_revision": core.digest(evidence), "input_evidence": evidence}


def read_context(con, target):
    row = _raw(con, target)
    current = _display({k: v for k, v in row.items() if k != "id"}) if row else None
    result = {"current_document": current}
    if target["kind"] == "PERIOD":
        result["generation"] = generation(con, target)
    return result


def _audit_auto(state):
    return {"id": state["id"], "history_head": state["history_head"],
            "auto_sha256": core.digest(state["auto"]), "archive": pack(state["auto"]) if state["auto"] is not None else None}


def prepare(con, command, target, body):
    kind = validate_target(target)
    if command not in COMMANDS or kind != ("PERIOD" if command == "PERIOD_DOCUMENT_BUILD" else "PERIOD_NOTE"):
        raise ValueError("결산 처리와 대상이 다릅니다.")
    state = snapshot(con, target)
    if command == "COMMANDER_NOTE_SET":
        core._fields(body, ("period_type", "period_key", "note"))
        core._memo(body["note"])  # validate type/size; preserve exact whitespace in the user's original note
        if state["id"] is None:
            raise core.APIError("TARGET_NOT_FOUND", "메모를 쓸 결산이 없습니다. 먼저 결산을 생성하세요.", 404)
        before = state
        after = {**state, "note": body["note"]}
        extra = {}
    else:
        core._fields(body, ("period_type", "period_key", "expected_input_revision", "expected_document_sha256", "regenerate"))
        if type(body["regenerate"]) is not bool or body["regenerate"] != (state["id"] is not None):
            raise ValueError("기존 자동 결산의 재생성 여부를 명시적으로 확인하세요.")
        for key in ("expected_input_revision", "expected_document_sha256"):
            if not isinstance(body[key], str) or not re.fullmatch("[0-9a-f]{64}", body[key]):
                raise ValueError("먼저 결산 입력과 생성 후보를 조회하세요.")
        generated = generation(con, target)
        if body["expected_input_revision"] != generated["input_revision"]:
            raise core.APIError("STALE_PERIOD_INPUTS", "결산 원천 자료가 변경됐습니다. 다시 조회·확인하세요.")
        if body["expected_document_sha256"] != generated["content_sha256"]:
            raise core.APIError("STALE_PERIOD_INPUTS", "결산 생성 내용이 달라졌습니다. 다시 조회·확인하세요.")
        # Both archives must fit before any overwrite. No truncation, filesystem staging or new DDL.
        before = _audit_auto(state)
        after = {"archive": pack(generated["document"]), "input_evidence": generated["input_evidence"]}
        if len(core.canonical(after)) > 245000:
            raise ValueError("결산과 입력 근거가 감사 한도를 넘습니다. 원문을 보존한 별도 검토가 필요합니다.")
        extra = {"generation": generated, "preview_before": {"document": _display(state["auto"])},
                 "preview_after": {"document": generated["document"], "coverage": generated["input_evidence"]}}
    if body["period_type"] != target["period_type"] or body["period_key"] != target["period_key"]:
        raise ValueError("결산 기간과 입력이 다릅니다.")
    if len(core.canonical(before)) > 245000:
        raise ValueError("기존 결산·메모가 감사 보존 한도를 넘습니다. 내용을 잘라 저장하지 않습니다.")
    return {"before": before, "after": after, "body": body, "scope": "NONE", "day": None, "prices": None,
            "reason": "사용자 메모 변경" if kind == "PERIOD_NOTE" else "기존 메모를 보존한 자동 결산 생성", **extra}


def apply(con, command, target, plan):
    from database import save_period_document_in_transaction, update_commander_note_in_transaction
    if command == "COMMANDER_NOTE_SET":
        update_commander_note_in_transaction(con, target["period_type"], target["period_key"], plan["body"]["note"])
        return {"target": target, "execution_authority": False}, snapshot(con, target)
    previous_note = (_raw(con, target) or {}).get("commander_note")
    generated = plan["generation"]
    doc = dict(generated["document"])
    save_period_document_in_transaction(con, target["period_type"], target["period_key"], doc, False)
    if _raw(con, target)["commander_note"] != previous_note:
        raise ValueError("사용자 메모 보존 확인에 실패했습니다.")
    after = {**_audit_auto(snapshot(con, target)), "input_evidence": generated["input_evidence"],
             "content_sha256": generated["content_sha256"]}
    if len(core.canonical(after)) > 262144:
        raise ValueError("결산 이력 보존 한도를 넘었습니다.")
    return {"target": target, "content_sha256": generated["content_sha256"], "input_revision": generated["input_revision"],
            "note_preserved": True, "execution_authority": False}, after


def history(principal, query):
    from platform_commands import available
    core._fields(query, ("period_type", "period_key"), ("offset",))
    target = {"kind": "PERIOD", **{k: query[k] for k in ("period_type", "period_key")}}
    validate_target(target)
    offset = query.get("offset", "0")
    if not isinstance(offset, str) or not offset.isdecimal() or int(offset) > 200000:
        raise ValueError("결산 이력 페이지를 확인하세요.")
    keys = [core.canonical({**target, "kind": k}) for k in ("PERIOD", "PERIOD_NOTE")]
    with core.readonly_snapshot() as scope:
        con = scope.connection
        core._capability(con)
        if not available(con):
            return {"items": [], "offset": 0, "next_offset": None, "matched_count": 0}
        where = "a.principal=? AND a.object_key IN (?,?) AND a.object_type IN ('PERIOD_DOCUMENT_BUILD','COMMANDER_NOTE_SET')"
        args = (core._principal(principal), *keys)
        count = con.execute("SELECT COUNT(*) FROM platform_command_audit a WHERE " + where, args).fetchone()[0]
        rows = con.execute("SELECT a.request_id,a.object_type,r.recorded_at,json_extract(a.after_json,'$.archive.size_bytes') "
                           "FROM platform_command_audit a JOIN platform_command_receipt r USING(principal,request_id) WHERE "
                           + where + " ORDER BY a.rowid DESC LIMIT 20 OFFSET ?", (*args, int(offset))).fetchall()
        return {"items": [dict(zip(("request_id", "command", "recorded_at", "size_bytes"), row)) for row in rows],
                "matched_count": count, "offset": int(offset), "next_offset": int(offset)+20 if count > int(offset)+20 else None}


def history_entry(principal, query):
    from platform_commands import find
    core._fields(query, ("period_type", "period_key", "request_id"))
    target = {"kind": "PERIOD", **{k: query[k] for k in ("period_type", "period_key")}}
    validate_target(target)
    key = core._request_id(query["request_id"])
    with core.readonly_snapshot() as scope:
        con = scope.connection
        core._capability(con)
        record = find(con, core._principal(principal), key)
        if not record or record[0] not in COMMANDS:
            raise core.APIError("TARGET_NOT_FOUND", "선택한 결산 이력이 없습니다.", 404)
        receipt = record[2]
        original = receipt["request"]["target"]
        if any(original[k] != target[k] for k in ("period_type", "period_key")):
            raise core.APIError("TARGET_NOT_FOUND", "선택한 기간의 이력이 아닙니다.", 404)
        raw = con.execute("SELECT before_json,after_json FROM platform_command_audit WHERE principal=? AND request_id=?",
                          (principal, key)).fetchone()
        before, after = map(json.loads, raw)
        if record[0] == "PERIOD_DOCUMENT_BUILD":
            try:
                before = {"document": _display(unpack(before["archive"])) if before["archive"] else None}
                after = {"document": _display(unpack(after["archive"])), "coverage": after["input_evidence"]}
            except (ValueError, TypeError, KeyError) as exc:
                raise core.APIError("RECEIPT_INTEGRITY", "보관 결산의 무결성 확인이 필요합니다.", 503) from exc
        return {"command": record[0], "recorded_at": receipt["recorded_at"], "before": before, "after": after,
                "integrity_verified": True, "notice": "보관 당시의 결산·메모입니다. 현재 전략 판단이나 계좌 전체 성과 인증이 아닙니다."}

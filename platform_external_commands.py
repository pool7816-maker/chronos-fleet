"""Explicit pasted-text archive; immutable originals in existing v13 receipts, no network."""
from datetime import datetime, timezone
import hashlib
import re

import platform_api_core as core
from external_intelligence import REPORT_SOURCES, REPORT_TYPES, MAX_REPORT_CHARS, ARCHIVE_PAGE_SIZE

COMMANDS = frozenset({"EXTERNAL_TEXT_ARCHIVE"})
ARCHIVE_VIEWS = {"CURRENT": "현재 보관함", "ORIGINAL": "보관 당시 원문"}
MAX_REQUEST_BYTES = 1_048_576
MAX_BODY_JSON_CHARS = 220_000  # headroom for the unchanged v13 262144-character receipt
NOTICE = "붙여넣은 원문 보관입니다. AI 분석·링크 조회·현재 시장 대조를 실행하지 않으며 출처 진위·당시 공개 정보·투자 판단을 인증하지 않습니다."
ROW_FIELDS = ("date", "source", "report_type", "raw_text", "claude_summary", "conflict_flag", "conflict_reason", "regime_snapshot")


def _body(value):
    from database import validate_kst_iso_date
    core._fields(value, ("stored_date", "source", "report_type", "raw_text"), ("publication_at", "source_ref"))
    validate_kst_iso_date(value["stored_date"], field_name="external stored date")
    if not isinstance(value["source"], str) or value["source"] not in REPORT_SOURCES:
        raise ValueError("정본 출처를 선택하세요. 과거 출처의 별칭은 새 기록에 사용하지 않습니다.")
    if not isinstance(value["report_type"], str) or value["report_type"] not in REPORT_TYPES:
        raise ValueError("정본 자료 유형을 선택하세요.")
    raw = value["raw_text"]
    if not isinstance(raw, str) or not raw.strip() or len(raw) > MAX_REPORT_CHARS:
        raise ValueError(f"원문은 공백을 제외한 내용이 필요하며 최대 {MAX_REPORT_CHARS:,}자입니다. 일부만 저장하지 않습니다.")
    encoded = raw.encode("utf-8", errors="strict")
    publication = value.get("publication_at")
    if publication is not None:
        if not isinstance(publication, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d{1,6})?)?(Z|[+-]\d{2}:\d{2})", publication):
            raise ValueError("발행 시각은 시간대가 있는 ISO 시각 또는 미확인 값이어야 합니다.")
        instant = datetime.fromisoformat(publication.replace("Z", "+00:00"))
        if instant.utcoffset() is None or instant > datetime.now(timezone.utc):
            raise ValueError("발행 시각을 확인하세요. 미래 시각은 저장할 수 없습니다.")
        publication = instant.astimezone(timezone.utc).isoformat()
    reference = value.get("source_ref")
    if reference is not None:
        reference = core._memo(reference) or None
    if len(core.canonical(value)) > MAX_BODY_JSON_CHARS:
        raise ValueError("원문의 제어문자 등을 포함한 확인서 크기가 한도를 넘습니다. 내용을 자르지 않고 저장을 거절합니다.")
    return {"stored_date": value["stored_date"], "source": value["source"], "report_type": value["report_type"],
            "raw_sha256": hashlib.sha256(encoded).hexdigest(), "raw_chars": len(raw), "raw_bytes": len(encoded),
            "publication_at": publication, "source_ref": reference, "source_verified": False}


def _expected_row(body):
    return dict(zip(ROW_FIELDS, (body["stored_date"], body["source"], body["report_type"], body["raw_text"], "", 0, None, "")))


def _row(con, record_id):
    sizes = "+".join("length(CAST(COALESCE("+key+",'') AS BLOB))" for key in ROW_FIELDS)
    size = con.execute("SELECT "+sizes+" FROM external_intelligence WHERE id=?", (record_id,)).fetchone()
    if size and size[0] > 8_000_000:
        return {"oversized": True}
    row = con.execute("SELECT " + ",".join(ROW_FIELDS) + " FROM external_intelligence WHERE id=?", (record_id,)).fetchone()
    if row and sum(len(str(value)) for value in row if value is not None) > 2_000_000:
        # SQLite length(TEXT) stops at NUL; do not let an old embedded NUL bypass the character bound.
        return {"oversized": True}
    return dict(zip(ROW_FIELDS, row)) if row else None


def prepare(con, command, target, body):
    if command not in COMMANDS or target != {"kind": "NEW"}:
        raise ValueError("외부 원문은 새 보관 기록으로만 추가합니다.")
    evidence = _body(body)
    return {"before": None, "after": evidence, "body": body, "scope": "NONE", "day": None, "prices": None,
            "reason": "AI 없이 외부 원문 보관", "preview_before": {"record": None},
            "preview_after": {"record": {**evidence, "raw_text": body["raw_text"]}}}


def apply(con, command, target, plan):
    from database import save_external_intelligence_in_transaction
    body = plan["body"]
    record_id = save_external_intelligence_in_transaction(con, body["stored_date"], body["source"],
                        body["report_type"], body["raw_text"], "", 0, "")
    expected = _expected_row(body)
    if _row(con, record_id) != expected:
        raise ValueError("저장 원문·빈 요약의 일치 확인에 실패했습니다.")
    after = {**plan["after"], "record_id": record_id, "row_sha256": core.digest(expected)}
    return {**after, "execution_authority": False}, after


def listing(principal, query):
    from database import validate_kst_iso_date
    from platform_commands import available
    core._fields(query, ("view",), ("source", "report_type", "start", "end", "offset"))
    view = query["view"]
    if not isinstance(view, str) or view not in ARCHIVE_VIEWS:
        raise ValueError("보관함 범위를 선택하세요.")
    offset = query.get("offset", "0")
    if not isinstance(offset, str) or not offset.isdecimal() or len(offset) > 6 or int(offset) > 200000:
        raise ValueError("보관함 페이지를 확인하세요.")
    clauses, args = [], []
    original = view == "ORIGINAL"
    fields = ({"source": "json_extract(a.after_json,'$.source')", "report_type": "json_extract(a.after_json,'$.report_type')",
               "date": "json_extract(a.after_json,'$.stored_date')"} if original else {k: "e."+k for k in ("source", "report_type", "date")})
    for key, vocab in (("source", REPORT_SOURCES), ("report_type", REPORT_TYPES)):
        selected = query.get(key)
        if selected:
            if selected not in vocab:
                raise ValueError("정본 출처·유형 필터를 선택하세요.")
            if not original and key == "source" and selected == "OTHER":
                clauses.append(fields[key] + " IN (?,?)"); args.extend(("OTHER", "기타"))
            else:
                clauses.append(fields[key] + "=?"); args.append(selected)
    for name, sign in (("start", ">="), ("end", "<=")):
        if query.get(name):
            day = validate_kst_iso_date(query[name], field_name="archive stored date")
            clauses.append(fields["date"] + sign + "?"); args.append(day)
    if query.get("start") and query.get("end") and query["start"] > query["end"]:
        raise ValueError("보관일의 시작과 종료를 확인하세요.")
    with core.readonly_snapshot() as scope:
        con = scope.connection
        core._capability(con)
        if original:
            if not available(con):
                return {"items": [], "matched_count": 0, "offset": 0, "next_offset": None, "view": view}
            clauses.extend(("a.principal=?", "a.object_type='EXTERNAL_TEXT_ARCHIVE'")); args.append(core._principal(principal))
            table = "platform_command_audit a JOIN platform_command_receipt r USING(principal,request_id)"
            columns = "json_extract(a.after_json,'$.record_id')," + ",".join(fields[k] for k in ("date", "source", "report_type")) + ",a.request_id,r.recorded_at"
            order = "a.rowid DESC"
        else:
            table = "external_intelligence e"
            columns = "e.id,e.date,e.source,e.report_type,NULL,e.created_at"
            order = "e.date DESC,e.id DESC"
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        count = con.execute("SELECT COUNT(*) FROM " + table + where, args).fetchone()[0]
        rows = con.execute("SELECT " + columns + " FROM " + table + where + " ORDER BY " + order + " LIMIT ? OFFSET ?",
                           (*args, ARCHIVE_PAGE_SIZE, int(offset))).fetchall()
        return {"items": [dict(zip(("record_id", "stored_date", "source", "report_type", "request_id", "recorded_at"), row)) for row in rows],
                "matched_count": count, "offset": int(offset), "limit": ARCHIVE_PAGE_SIZE, "view": view,
                "next_offset": int(offset)+ARCHIVE_PAGE_SIZE if count > int(offset)+ARCHIVE_PAGE_SIZE else None}


def _original(con, principal, request_id):
    from platform_commands import find
    record = find(con, core._principal(principal), core._request_id(request_id))
    if not record or record[0] != "EXTERNAL_TEXT_ARCHIVE":
        raise core.APIError("TARGET_NOT_FOUND", "이 원문의 보관 확인서가 없습니다.", 404)
    receipt = record[2]
    body, facts = receipt["request"]["body"], receipt["facts"]
    # Receipt/audit hashes are checked by find; also bind the original bytes to the stored row identity.
    expected = _expected_row(body)
    if (hashlib.sha256(body["raw_text"].encode("utf-8")).hexdigest() != facts["raw_sha256"]
            or core.digest(expected) != facts["row_sha256"]):
        raise core.APIError("RECEIPT_INTEGRITY", "보관 원문 대조가 필요합니다.", 503)
    current = _row(con, facts["record_id"])
    state = "CURRENT_ROW_MISSING" if current is None else "CURRENT_ROW_MATCH" if current == expected else "CURRENT_ROW_CHANGED"
    return {"record_id": facts["record_id"], "request_id": request_id, "recorded_at": receipt["recorded_at"],
            "record": {**facts, "raw_text": body["raw_text"]}, "current_row_state": state,
            "integrity_verified": True, "notice": NOTICE}


def detail(principal, query):
    core._fields(query, (), ("record_id", "request_id"))
    if len(query) != 1:
        raise ValueError("조회할 원문 한 건을 선택하세요.")
    with core.readonly_snapshot() as scope:
        con = scope.connection
        core._capability(con)
        if "request_id" in query:
            return _original(con, principal, query["request_id"])
        key = query["record_id"]
        if not isinstance(key, str) or not re.fullmatch(r"[1-9][0-9]{0,17}", key):
            raise ValueError("보관 원문 ID를 선택하세요.")
        # Guard large legacy rows before reading the full body. No excerpts pretending to be complete.
        size = con.execute("SELECT length(COALESCE(raw_text,''))+length(COALESCE(claude_summary,''))+length(COALESCE(regime_snapshot,'')) "
                           "FROM external_intelligence WHERE id=?", (int(key),)).fetchone()
        if size is None:
            raise core.APIError("TARGET_NOT_FOUND", "선택한 보관 원문이 없습니다.", 404)
        if size[0] > 2_000_000:
            raise ValueError("과거 원문이 조회 한도를 넘습니다. 전문인 것처럼 일부만 표시하지 않습니다.")
        row = _row(con, int(key))
        if row == {"oversized": True}:
            raise ValueError("과거 원문의 크기가 조회 한도를 넘습니다.")
        original = None
        from platform_commands import available
        if available(con):
            found = con.execute("SELECT request_id FROM platform_command_audit WHERE principal=? AND object_type='EXTERNAL_TEXT_ARCHIVE' "
                                "AND json_extract(after_json,'$.record_id')=? ORDER BY rowid DESC LIMIT 1",
                                (core._principal(principal), int(key))).fetchone()
            if found:
                original = _original(con, principal, found[0])
        return {"record_id": int(key), "current": row, "original": original,
                "provenance_state": original["current_row_state"] if original else "UNVERIFIED_LEGACY",
                "notice": "과거 요약·충돌 표시는 저장 당시 참고 기록이며 현재 검증 결과가 아닙니다. " + NOTICE}

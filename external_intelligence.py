"""Shared external-report vocabulary, storage limits, and read-only archive access."""
REPORT_SOURCES = {"Bloomberg": "블룸버그", "MacroCompass": "매크로컴퍼스",
                  "Chartstorm": "차트스톰", "WSJ": "월스트리트저널", "FT": "파이낸셜타임스",
                  "OTHER": "기타"}
REPORT_TYPES = {"daily": "일간", "weekly": "주간", "monthly": "월간",
                "quarterly": "분기", "yearly": "연간", "adhoc": "비정기"}
MAX_REPORT_CHARS = 100_000
MAX_CONTEXT_CHARS = 100_000
ARCHIVE_PAGE_SIZE = 50


def source_label(code):
    return REPORT_SOURCES.get("OTHER" if code == "기타" else code, str(code or "미표기"))


def report_type_label(code):
    return REPORT_TYPES.get(code, str(code or "미표기"))


def list_reports(page=1):
    if type(page) is not int or page < 1:
        raise ValueError("invalid archive page")
    from database import db_session
    with db_session(write=False) as con:
        total = con.execute("SELECT COUNT(*) FROM external_intelligence").fetchone()[0]
        rows = con.execute(
            "SELECT id,date,source,report_type FROM external_intelligence "
            "ORDER BY date DESC,id DESC LIMIT ? OFFSET ?",
            (ARCHIVE_PAGE_SIZE, (page - 1) * ARCHIVE_PAGE_SIZE)).fetchall()
    return {"total": total, "page": page, "page_count": max(1, (total + ARCHIVE_PAGE_SIZE - 1) // ARCHIVE_PAGE_SIZE),
            "rows": [dict(zip(("id", "date", "source", "report_type"), row)) for row in rows]}


def read_report(record_id):
    if type(record_id) is not int or record_id < 1:
        raise ValueError("invalid report id")
    from database import db_session
    with db_session(write=False) as con:
        # Bound old/externally written rows without silently returning an excerpt.
        row = con.execute(
            "SELECT id,date,source,report_type,"
            "CASE WHEN length(COALESCE(raw_text,''))+length(COALESCE(claude_summary,''))<=2000000 "
            "THEN raw_text END,"
            "CASE WHEN length(COALESCE(raw_text,''))+length(COALESCE(claude_summary,''))<=2000000 "
            "THEN COALESCE(claude_summary,'') END,conflict_flag FROM external_intelligence WHERE id=?",
            (record_id,)).fetchone()
    if row is None:
        return None
    if row[5] is None:
        raise ValueError("archive body size limit exceeded")
    return {"id": row[0], "date": row[1], "source": row[2], "report_type": row[3],
            "raw_text": row[4] or "", "summary": row[5], "historical_conflict_flag": row[6]}

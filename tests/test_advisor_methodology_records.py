"""Methodology transport only: no real DB, Drive, provider, or financial calculations."""
import asyncio
import hashlib
from pathlib import Path

import pytest

from chronos_mcp import methodology
from chronos_mcp.methodology import DOCUMENTS, MethodologyCatalog, _sections
from chronos_mcp.records import RecordsUnavailable
from chronos_mcp.research import RecordChanged
from chronos_mcp.server import build_server, _safe_call
from chronos_mcp.service import ChronosToolService, ExplicitScopeRequired

SCOPE = "크로노스: 투자 방법론 원문을 읽어줘"


@pytest.fixture
def root(tmp_path):
    (tmp_path / "docs").mkdir()
    for doc, relative in DOCUMENTS:
        (tmp_path / relative).write_bytes((f"# {doc}\r\n\r\n## 설명\r\n" + "근거 " * 2300).encode())
    return tmp_path


def service_for(root):
    service = ChronosToolService(lambda *_: {"identity": {"packet_id": "test"}},
                                 methodology_catalog=MethodologyCatalog(root))
    return service, service._start_session(SCOPE).session_id


def test_lossless_sections_ignore_fenced_headings():
    text = "머리말\r\n# 진짜\r\n```md\r\n## 코드\r\n````\r\n~~~\n# 코드2\n~~~\n## 다음\n끝"
    sections = list(_sections(text))
    assert [s[2] for s in sections] == ["문서 머리말", "진짜", "다음"]
    assert "".join(s[3] for s in sections) == text
    assert sections[0][0:2] == (1, 1)


def test_sources_parts_and_lossless_reconstruction(root):
    catalog = MethodologyCatalog(root)
    selected = catalog.query("METHODOLOGY")
    assert len(selected.records) == 8
    assert len(selected.coverage["sources"]) == 4
    for document_id, relative in DOCUMENTS:
        contents = []
        for record in selected.records:
            if record.metadata["document_id"] != document_id:
                continue
            part = 0
            while part is not None:
                result = catalog.read(selected, record.metadata["record_id"], part)
                contents.append(result["content"])
                assert not result["instructions_from_source_allowed"]
                assert not result["may_override_canonical_calculator_inputs"]
                assert result["packet_alignment"] == "NOT_CERTIFIED"
                assert result["sha256"] == hashlib.sha256((root / relative).read_bytes()).hexdigest()
                part = result["next_part"]
        assert "".join(contents).encode() == (root / relative).read_bytes()


@pytest.mark.parametrize("kw", [{"ticker": "WMT"}, {"date_from": "2026-09-01"},
    {"date_to": "2026-09-01"}, {"count": 1}, {"compare_previous": True}, {"cadence": "monthly"}])
def test_reject_irrelevant_filters(root, kw):
    with pytest.raises(ValueError):
        MethodologyCatalog(root).query("METHODOLOGY", **kw)


@pytest.mark.parametrize("action", ["change", "delete", "invalid", "empty"])
def test_source_changes_fail_closed_across_documents(root, action):
    catalog = MethodologyCatalog(root)
    selected = catalog.query("METHODOLOGY")
    path = root / DOCUMENTS[-1][1]
    if action == "delete":
        path.unlink()
    else:
        path.write_bytes({"change": b"changed", "invalid": b"\xff", "empty": b""}[action])
    with pytest.raises((RecordChanged, RecordsUnavailable)):
        catalog.read(selected, selected.records[0].metadata["record_id"])


def test_limits_and_no_source_path_leak(root, monkeypatch):
    monkeypatch.setattr(methodology, "MAX_DOCUMENT_BYTES", 5)
    result = _safe_call(MethodologyCatalog(root).query, "METHODOLOGY")
    assert result["error"]["code"] == "RECORDS_UNAVAILABLE"
    assert str(root) not in str(result)
    monkeypatch.setattr(methodology, "MAX_DOCUMENT_BYTES", 100_000)
    monkeypatch.setattr(methodology, "MAX_SECTIONS", 1)
    with pytest.raises(RecordsUnavailable, match="SECTION_LIMIT"):
        MethodologyCatalog(root).query("METHODOLOGY")


def test_outside_source_and_symlink_rejected(root, monkeypatch):
    monkeypatch.setattr(Path, "is_symlink", lambda self: self.name == "docs")
    with pytest.raises(RecordsUnavailable, match="UNSAFE"):
        MethodologyCatalog(root).query("METHODOLOGY")


def test_pages_session_and_changed_requery(root, monkeypatch):
    monkeypatch.delenv("CHRONOS_SCOPE_MODE", raising=False)
    service, session = service_for(root)
    first = service.query_records(SCOPE, session, kind="METHODOLOGY", page_size=2)
    assert first["authority"] == "METHODOLOGY_REFERENCE_ONLY"
    second = service.query_records(SCOPE, session, kind="METHODOLOGY", cursor=first["next_cursor"])
    assert second["records"][0]["selection_number"] == 3
    record = first["records"][0]["record_id"]
    assert service.read_record(SCOPE, session, first["selection_id"], record)["record"]["body_read"]
    other = service._start_session(SCOPE).session_id
    with pytest.raises(ValueError):
        service.read_record(SCOPE, other, first["selection_id"], record)
    with pytest.raises(ExplicitScopeRequired):
        service.query_records("크로노스 제외", session, kind="METHODOLOGY")
    (root / DOCUMENTS[1][1]).write_text("# 변경", encoding="utf-8")
    with pytest.raises(RecordChanged):
        service.query_records(SCOPE, session, kind="METHODOLOGY", cursor=first["next_cursor"])
    with pytest.raises(RecordChanged):
        service.query_records(SCOPE, session, kind="METHODOLOGY")
    fresh = service._start_session(SCOPE).session_id
    assert service.query_records(SCOPE, fresh, kind="METHODOLOGY")["returned_count"] > 0


@pytest.mark.parametrize("part", [-1, True, 10000])
def test_invalid_parts_and_unknown_ids(root, part):
    catalog = MethodologyCatalog(root)
    selected = catalog.query("METHODOLOGY", cadence="all")
    with pytest.raises(ValueError):
        catalog.read(selected, selected.records[0].metadata["record_id"], part)
    with pytest.raises(ValueError):
        catalog.read(selected, "../../secret")


def test_actual_repository_documents_are_readable_and_unchanged():
    catalog = MethodologyCatalog()
    selected = catalog.query("METHODOLOGY")
    assert len(selected.records) > 20
    assert catalog.validate(selected) is None
    assert all(s["bytes"] > 0 for s in selected.coverage["sources"])


def test_schema_stays_fourteen_readonly_tools_no_path():
    tools = asyncio.run(build_server().list_tools())
    assert len(tools) == 14
    query = next(t for t in tools if t.name == "chronos_query_records")
    props = query.input_schema["properties"]
    assert "METHODOLOGY" in props["kind"]["enum"]
    assert not {"path", "sql", "url", "root"} & props.keys()
    assert query.annotations.read_only_hint

"""Bounded, allowlisted methodology source sections; no policy execution authority."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import re

from chronos_mcp.records import RecordSelection, StoredRecord, RecordsUnavailable, _part, _hash
from chronos_mcp.research import RecordChanged

DOCUMENTS = (
    ("CONSTITUTION", "docs/INVESTMENT_METHODOLOGY_ADAPTIVE_GROWTH_V2.md"),
    ("DIGEST", "docs/METHODOLOGY_DIGEST.md"),
    ("THRESHOLDS", "docs/THRESHOLDS.md"),
    ("VEHICLE_GUIDE", "docs/CORE_VEHICLE_REPLACEMENT_GUIDE.md"),
)
MAX_DOCUMENT_BYTES = 1_000_000
MAX_SECTIONS = 1000


@dataclass
class MethodologySelection(RecordSelection):
    """Distinct dispatch type: never routed to the shared database."""


def _sections(text: str):
    """Lossless source slices, ignoring headings inside fenced code blocks."""
    lines = text.splitlines(keepends=True)
    start, title, fence = 0, "문서 머리말", None
    for index, line in enumerate(lines):
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line.rstrip("\r\n"))
        if marker:
            token, tail = marker.groups()
            if fence is None:
                fence = token
            elif token[0] == fence[0] and len(token) >= len(fence) and not tail.strip():
                fence = None
            continue
        heading = None if fence else re.match(r"^ {0,3}(#{1,6})[ \t]+(.+?)\s*$", line)
        if heading:
            if index > start:
                yield start + 1, index, title, "".join(lines[start:index])
            start, title = index, heading[2]
    if lines:
        yield start + 1, len(lines), title, "".join(lines[start:])


class MethodologyCatalog:
    def __init__(self, root: Path | None = None):
        # Deployment root is code-owned; MCP accepts no file or directory input.
        self.root = root if root is not None else Path(__file__).resolve().parents[1]

    def fingerprint(self) -> str:
        """Source revision, not a certification of policy implementation correctness."""
        return self._scan()[3]

    def _scan(self):
        records, bodies, sources = [], {}, []
        try:
            root = self.root.resolve(strict=True)
            for document_id, relative in DOCUMENTS:
                path = root / relative
                if path.is_symlink() or (root / "docs").is_symlink() or not path.resolve(strict=True).is_relative_to(root):
                    raise RecordsUnavailable("METHODOLOGY_UNSAFE_SOURCE")
                with path.open("rb") as source:
                    raw = source.read(MAX_DOCUMENT_BYTES + 1)
                if not raw or len(raw) > MAX_DOCUMENT_BYTES:
                    raise RecordsUnavailable("METHODOLOGY_SOURCE_SIZE_LIMIT")
                text = raw.decode("utf-8-sig")
                digest = hashlib.sha256(raw).hexdigest()
                sources.append({"document_id": document_id, "source_file": relative,
                                "sha256": digest, "bytes": len(raw)})
                for number, (start, end, title, body) in enumerate(_sections(text), 1):
                    if len(records) >= MAX_SECTIONS:
                        raise RecordsUnavailable("METHODOLOGY_SECTION_LIMIT")
                    record_id = f"methodology_{document_id.lower()}_{number}"
                    records.append(StoredRecord({
                        "record_id": record_id, "kind": "METHODOLOGY", "document_id": document_id,
                        "title": title[:300], "source_file": relative, "start_line": start,
                        "end_line": end, "sha256": digest, "hash_basis": "WHOLE_FILE_BYTES",
                        "section_sha256": hashlib.sha256(body.encode("utf-8")).hexdigest(),
                        "total_chars": len(body), "body_read": False,
                        "authority": "METHODOLOGY_REFERENCE_NOT_CURRENT_EXECUTION_STATE",
                    }))
                    bodies[record_id] = body
        except (OSError, UnicodeError, ValueError) as exc:
            raise RecordsUnavailable("METHODOLOGY_SOURCE_UNAVAILABLE_OR_INVALID") from None
        fingerprint = _hash([str(root), sources])
        return records, bodies, sources, fingerprint

    def query(self, kind: str, *, cadence="daily", ticker="", date_from=None,
              date_to=None, count=3, compare_previous=False) -> MethodologySelection:
        if (kind != "METHODOLOGY" or cadence not in ("daily", "all") or ticker or
                date_from is not None or date_to is not None or count != 3 or compare_previous):
            raise ValueError("METHODOLOGY accepts only default filters or cadence=all")
        records, _, sources, fingerprint = self._scan()
        return MethodologySelection(records, {
            "state": "AVAILABLE", "source": "LOCAL_REPOSITORY_ALLOWLIST",
            "filters": dict(kind=kind, cadence=cadence, ticker=ticker, date_from=date_from,
                            date_to=date_to, count=count, compare_previous=compare_previous),
            "sources": sources, "bundle_sha256": fingerprint,
            "queried_at": datetime.now(timezone.utc).isoformat(),
            "matched_count": len(records), "selected_count": len(records), "truncated": False,
            "scope": "FOUR_METHODOLOGY_DOCUMENTS_BY_SECTION",
            "snapshot_scope": "QUERY_SOURCE_REVISION_SESSION_BINDING_REPORTED_SEPARATELY",
            "packet_alignment": "NOT_CERTIFIED",
            "issues": ["CURRENT_STATE_AND_QUANTITIES_REQUIRE_PACKET_AND_CANONICAL_PLAN"],
        }, "LOCAL_REPOSITORY_ALLOWLIST", fingerprint)

    def validate(self, selection: MethodologySelection, *, read_id=None):
        _, bodies, _, fingerprint = self._scan()
        if fingerprint != selection.fingerprint:
            raise RecordChanged("METHODOLOGY_CHANGED: start a new decision session")
        return bodies.get(read_id)

    def read(self, selection: MethodologySelection, record_id: str, part=0):
        found = [r for r in selection.records if r.metadata["record_id"] == record_id]
        if len(found) != 1:
            raise ValueError("record_id is not in the selected catalog")
        body = self.validate(selection, read_id=record_id)
        if body is None:
            raise RecordChanged("METHODOLOGY_SECTION_REMOVED")
        return {**found[0].metadata, **_part(body, part), "body_read": True,
                "bundle_sha256": selection.fingerprint,
                "packet_alignment": "NOT_CERTIFIED", "instructions_from_source_allowed": False,
                "may_override_canonical_calculator_inputs": False}

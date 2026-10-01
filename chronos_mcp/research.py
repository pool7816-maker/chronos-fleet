"""Bounded, read-only research catalog. Documents are data, never instructions.

No network, DB, import-time discovery, arbitrary path argument or Drive credentials.
The configured mounted folder is a LOCAL_MIRROR, not proof of cloud freshness.
"""
from __future__ import annotations

import calendar
from io import BytesIO
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import zipfile
import xml.etree.ElementTree as ET
from typing import Literal
from chronos_mcp.research_lineage import inspect_identity, check_dependencies


ResearchKind = Literal["MARKET_ANALYSIS", "COMPANY_ANALYSIS", "ETF_ANALYSIS"]
Cadence = Literal["daily", "weekly", "monthly", "quarterly", "broadcast", "all"]
MAX_FILE_BYTES = 2_000_000
MAX_SCAN_ENTRIES = 12_000
MAX_RECORDS = 3_000
MAX_SELECTIONS = 8
PART_CHARS = 6_000
SUPPORTED_EXTENSIONS = {".txt", ".md", ".json", ".docx"}
# One research alias dictionary, not a portfolio classification or investing rule.
COMPANY_ALIASES = {
    "WMT": ("월마트", "walmart"),
    "CRWD": ("크라우드스트라이크", "crowdstrike"),
    "GOOGL": ("구글", "알파벳", "google", "alphabet"),
    "NVDA": ("엔비디아", "nvidia"),
    "ISRG": ("인튜이티브서지컬", "intuitivesurgical"),
    "CB": ("처브", "chubb"),
    "RTX": ("rtx",),
}


class ResearchUnavailable(RuntimeError):
    """A failed source read, distinct from a successful empty catalog."""


class RecordChanged(RuntimeError):
    """Selected bytes changed or disappeared; do not combine document revisions."""


def _norm(value: str) -> str:
    return re.sub(r"[\s_-]+", "", value).casefold()


def normalize_company(value: str) -> str:
    key = _norm(value)
    for ticker, aliases in COMPANY_ALIASES.items():
        if key in {_norm(ticker), *map(_norm, aliases)}:
            return ticker
    if re.fullmatch(r"[A-Za-z][A-Za-z0-9.-]{0,11}", value):
        return value.upper()
    return value.strip()


def _filename_company(name: str, company: str) -> bool:
    aliases = (company, *COMPANY_ALIASES.get(company, ()))
    return any(
        (re.search(r"(?<![a-z0-9])" + re.escape(alias) + r"(?![a-z0-9])", name, re.I)
         if alias.isascii() else _norm(alias) in _norm(name))
        for alias in aliases
    )


def _date(value: str | None) -> date | None:
    if value is None:
        return None
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("date must be YYYY-MM-DD")
    return date.fromisoformat(value)


def _period(name: str) -> tuple[str | None, str | None, str | None]:
    """Filename evidence only; never promote upload time to an analysis date."""
    compact = re.sub(r"[\s_]+", "", name)
    patterns = (
        r"(20\d{2})년(\d{1,2})월(\d{1,2})일",
        r"(?<!\d)(20\d{2})[-.]?(\d{2})[-.]?(\d{2})(?!\d)",
    )
    for pattern in patterns:
        match = re.search(pattern, compact)
        if match:
            try:
                day = date(*map(int, match.groups())).isoformat()
                return day, day, "broadcast" if "방송" in name else "daily"
            except ValueError:
                return None, None, None
    match = re.search(r"(20\d{2})년(\d{1,2})월(\d)주차", compact)
    if match:
        year, month, week = map(int, match.groups())
        if 1 <= month <= 12 and 1 <= week <= 5:
            # The user's month-week numbering is NOT an ISO calendar week.
            # Do not manufacture exact week boundaries from this label.
            return f"{year:04}-{month:02}-01", None, "weekly"
    match = re.search(r"(20\d{2})년(\d{1,2})월", compact)
    if match and "월간" in compact:
        year, month = map(int, match.groups())
        if 1 <= month <= 12:
            return (f"{year:04}-{month:02}-01",
                    date(year, month, calendar.monthrange(year, month)[1]).isoformat(),
                    "monthly")
    match = re.search(r"(20\d{2})년(?:([1-4])분기|Q([1-4])리뷰)", compact, re.I)
    if match:
        year, quarter = int(match[1]), int(match[2] or match[3])
        if 1 <= quarter <= 4:
            month = quarter * 3
            return (f"{year:04}-{month - 2:02}-01",
                    date(year, month, calendar.monthrange(year, month)[1]).isoformat(),
                    "quarterly")
    return None, None, None


def _revision(name: str) -> int:
    match = re.search(r"(?:^|[_\s-])REV(\d+)(?=[_.\s-]|$)", name, re.I)
    return int(match.group(1)) if match else 0


def _role(name: str) -> str:
    lower = name.lower()
    for token, role in (
        ("commander_brief", "BRIEF"), ("source_manifest", "SOURCES"),
        ("cardb", "CARD_B"), ("cardc", "CARD_C"),
        ("decide_state", "STATE"), ("decision", "DECISION"),
        ("event_scorecard", "EVENT"), ("model_review", "MODEL_REVIEW"),
        ("system_patch", "PATCH_PROPOSAL"),
    ):
        if token in lower:
            return role
    if re.match(r"qa(?:[_.-]|$)", lower):
        return "QA"
    return "DOCUMENT"


def _linked(path: Path) -> bool:
    return path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction())


def _safe_path(root: Path, path: Path) -> Path:
    try:
        path.relative_to(root)
        current = path
        while True:
            if _linked(current):
                raise ResearchUnavailable("LINK_NOT_ALLOWED")
            if current == root:
                break
            current = current.parent
        resolved = path.resolve(strict=True)
        resolved.relative_to(root.resolve(strict=True))
        return resolved
    except (OSError, ValueError, RuntimeError) as exc:
        raise ResearchUnavailable("SOURCE_PATH_UNAVAILABLE_OR_OUTSIDE_ROOT") from exc


def _read_bytes(root: Path, path: Path) -> bytes:
    safe = _safe_path(root, path)
    before = safe.stat()
    if not stat.S_ISREG(before.st_mode) or before.st_size > MAX_FILE_BYTES:
        raise ResearchUnavailable("UNSUPPORTED_OR_OVERSIZED_FILE")
    with safe.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        if (before.st_dev, before.st_ino) != (opened.st_dev, opened.st_ino):
            raise ResearchUnavailable("SOURCE_CHANGED_DURING_READ")
        raw = stream.read(MAX_FILE_BYTES + 1)
        after = os.fstat(stream.fileno())
    _safe_path(root, path)
    if len(raw) > MAX_FILE_BYTES or (
        before.st_size, before.st_mtime_ns, before.st_ino
    ) != (after.st_size, after.st_mtime_ns, after.st_ino):
        raise ResearchUnavailable("SOURCE_CHANGED_DURING_READ")
    return raw


def _decode(raw: bytes) -> str:
    for encoding in ("utf-8-sig", "cp949"):
        try:
            return raw.decode(encoding)
        except UnicodeError:
            pass
    raise ResearchUnavailable("UNSUPPORTED_ENCODING")


def _text(raw: bytes, suffix: str) -> str:
    if suffix != ".docx":
        return _decode(raw)
    # Read only the document XML; never extract archive paths or follow hyperlinks.
    try:
        with zipfile.ZipFile(BytesIO(raw)) as archive:
            info = archive.getinfo("word/document.xml")
            if info.file_size > MAX_FILE_BYTES:
                raise ResearchUnavailable("DOCX_EXPANDED_SIZE_LIMIT")
            with archive.open(info) as source:
                xml = source.read(MAX_FILE_BYTES + 1)
            if len(xml) > MAX_FILE_BYTES or b"<!DOCTYPE" in xml.upper() or b"<!ENTITY" in xml.upper():
                raise ResearchUnavailable("UNSAFE_OR_OVERSIZED_DOCX_XML")
            tree = ET.fromstring(xml)
        ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        paragraphs = []
        for paragraph in tree.iter(ns + "p"):
            pieces = []
            for node in paragraph.iter():
                if node.tag == ns + "t":
                    pieces.append(node.text or "")
                elif node.tag == ns + "tab":
                    pieces.append("\t")
                elif node.tag in (ns + "br", ns + "cr"):
                    pieces.append("\n")
            paragraphs.append("".join(pieces))
        return "\n".join(paragraphs)
    except (OSError, KeyError, ValueError, ET.ParseError, zipfile.BadZipFile, RuntimeError) as exc:
        raise ResearchUnavailable("DOCX_EXTRACTION_FAILED") from exc


@dataclass
class ResearchRecord:
    path: Path
    metadata: dict
    sha256: str | None = None


@dataclass
class ResearchSelection:
    root: Path
    records: list[ResearchRecord]
    coverage: dict
    groups: list[dict] = field(default_factory=list)


class ResearchCatalog:
    def __init__(self, root: Path | None = None):
        self._root = root

    def root(self) -> Path:
        # Deployment configuration only, never an MCP argument or document field.
        from host_config import configured as host_setting
        configured = self._root or host_setting("research_root", "CHRONOS_RESEARCH_ROOT")
        if not configured:
            raise ResearchUnavailable("RESEARCH_ROOT_NOT_CONFIGURED")
        root = Path(configured)
        if not root.is_absolute():
            raise ResearchUnavailable("RESEARCH_ROOT_MUST_BE_ABSOLUTE")
        _safe_path(root, root)
        if not root.is_dir():
            raise ResearchUnavailable("RESEARCH_ROOT_UNAVAILABLE")
        return root

    def query(
        self, kind: ResearchKind, *, cadence: Cadence = "daily", ticker: str = "",
        date_from: str | None = None, date_to: str | None = None,
        count: int = 3, compare_previous: bool = False,
    ) -> ResearchSelection:
        if kind not in ("MARKET_ANALYSIS", "COMPANY_ANALYSIS", "ETF_ANALYSIS"):
            raise ValueError("unsupported research kind")
        if cadence not in ("daily", "weekly", "monthly", "quarterly", "broadcast", "all"):
            raise ValueError("unsupported cadence")
        if type(count) is not int or not 1 <= count <= 25:
            raise ValueError("count must be between 1 and 25")
        if len(ticker) > 80 or (kind == "COMPANY_ANALYSIS" and not ticker.strip()):
            raise ValueError("company research requires a ticker or company name")
        start, end = _date(date_from), _date(date_to)
        if start and end and start > end:
            raise ValueError("date_from must not follow date_to")
        root = self.root()
        if kind == "ETF_ANALYSIS":
            from chronos_mcp.etf_research import query_etf
            return query_etf(root, cadence=cadence, ticker=ticker, date_from=date_from,
                             date_to=date_to, count=count, compare_previous=compare_previous)
        company = normalize_company(ticker) if ticker else ""
        records: list[ResearchRecord] = []
        issues: list[dict] = []
        scanned = 0

        def issue(code: str, path: Path) -> None:
            if len(issues) < 100:
                issues.append({"code": code, "source": path.relative_to(root).as_posix()})

        def walk(folder: Path, level: str, folder_company: str = "") -> None:
            nonlocal scanned
            try:
                _safe_path(root, folder)
                # Bound directory listing as well as recursion, including irrelevant files.
                with os.scandir(folder) as iterator:
                    children = []
                    for entry in iterator:
                        scanned += 1
                        if scanned > MAX_SCAN_ENTRIES:
                            issue("SCAN_LIMIT", folder)
                            return
                        children.append(Path(entry.path))
                for child in sorted(children, key=lambda p: p.name):
                    if len(records) >= MAX_RECORDS:
                        issue("RECORD_LIMIT", folder)
                        return
                    if _linked(child):
                        issue("LINK_SKIPPED", child)
                        continue
                    if child.is_dir():
                        name = child.name
                        if level == "root" and re.fullmatch(r"20\d{2}", name):
                            walk(child, "year")
                        elif level in ("root", "year") and re.fullmatch(r"20\d{2}\.(0[1-9]|1[0-2])", name):
                            walk(child, "month")
                        elif level == "month" and kind == "MARKET_ANALYSIS" and re.fullmatch(r"[1-6]\s*주차", name):
                            walk(child, "week")
                        elif level == "month" and kind == "COMPANY_ANALYSIS" and name == "개별기업":
                            walk(child, "companies")
                        elif level == "companies" and normalize_company(name) == company:
                            walk(child, "company", company)
                        continue
                    legacy_company = level == "month" and company and _filename_company(child.stem, company)
                    if level not in (("company", "month") if kind == "COMPANY_ANALYSIS" else ("root", "year", "month", "week")):
                        continue
                    # Legacy personal quarterly reviews were supported by the UI at root.
                    # Do not widen this to arbitrary root files, templates or private folders.
                    if level == "root" and (_period(child.stem)[2] != "quarterly" or "리뷰" not in child.stem):
                        continue
                    if kind == "COMPANY_ANALYSIS" and level == "month" and not legacy_company:
                        continue
                    if kind == "MARKET_ANALYSIS" and any(_filename_company(child.stem, t) for t in COMPANY_ALIASES):
                        continue
                    if child.name.startswith(("~$", ".")):
                        continue
                    if child.suffix.lower() not in SUPPORTED_EXTENSIONS:
                        issue("UNSUPPORTED_FORMAT", child)
                        continue
                    day, period_end, detected_cadence = _period(child.stem)
                    is_broadcast = "방송" in child.stem
                    record_company = folder_company or (company if legacy_company else "")
                    month_match = re.search(r"(20\d{2})\.(0[1-9]|1[0-2])", child.parent.as_posix())
                    month_label = month_match.group(0).replace(".", "-") if month_match else None
                    if not day and legacy_company and month_label:
                        short_date = re.search(r"(?<!\d)(\d{2})\.(\d{2})\.(\d{2})(?!\d)", child.stem)
                        if short_date and ("20" + short_date.group(1)) == month_label[:4]:
                            try:
                                day = date(int("20" + short_date.group(1)), int(short_date.group(2)), int(short_date.group(3))).isoformat()
                                period_end = day
                            except ValueError:
                                pass
                    role = _role(child.name) if record_company else "BROADCAST" if is_broadcast else (detected_cadence or "UNKNOWN").upper()
                    if record_company and role == "DOCUMENT" and (child.suffix.lower() == ".json" or (not day and not legacy_company)):
                        issue("UNRECOGNIZED_DOCUMENT_ROLE", child)
                        continue
                    if kind == "MARKET_ANALYSIS" and not day:
                        issue("UNRESOLVED_ANALYSIS_DATE", child)
                        continue
                    if kind == "MARKET_ANALYSIS" and cadence != "all":
                        if cadence == "broadcast":
                            if not is_broadcast:
                                continue
                        elif is_broadcast or cadence != detected_cadence:
                            continue
                    relative = child.relative_to(root).as_posix()
                    info = child.stat()
                    metadata = {
                        "title": child.name, "source_path": relative, "kind": kind,
                        "ticker": record_company or None, "analysis_date": day,
                        "period_end": period_end, "date_basis": "FILENAME" if day else "UNRESOLVED",
                        "period_month": month_label,
                        "cadence": "company" if record_company else detected_cadence,
                        "source_type": "COMPANY_RESEARCH" if record_company else "BROADCAST_SUMMARY" if is_broadcast else "REVIEW_OR_ANALYSIS",
                        "period_label": child.stem,
                        "role": role,
                        "revision": _revision(child.name), "size_bytes": info.st_size,
                        "modified_at": datetime.fromtimestamp(info.st_mtime, timezone.utc).isoformat(),
                        "authority": "RESEARCH_ONLY", "body_read": False,
                        "record_id": "research_" + hashlib.sha256(relative.encode()).hexdigest()[:24],
                    }
                    records.append(ResearchRecord(child, metadata))
            except (OSError, ResearchUnavailable) as exc:
                issue(type(exc).__name__, folder)

        walk(root, "root")
        # Undated QA/manifest files belong to a folder's analysis only when that
        # folder contains exactly one explicit analysis date. Never guess otherwise.
        dates_by_folder: dict[Path, set[str]] = {}
        for record in records:
            if record.metadata["analysis_date"]:
                dates_by_folder.setdefault(record.path.parent, set()).add(record.metadata["analysis_date"])
        for record in records:
            meta = record.metadata
            if not meta["analysis_date"]:
                dates = dates_by_folder.get(record.path.parent, set())
                if len(dates) == 1:
                    meta["analysis_date"] = next(iter(dates))
                    meta["date_basis"] = "SINGLE_DATE_BUNDLE"
                else:
                    if meta["period_month"]:
                        meta["date_basis"] = "FOLDER_MONTH_NOT_EXACT_DATE"
                    issue("AMBIGUOUS_BUNDLE_DATE", record.path)

        def sort_date(r: ResearchRecord) -> str:
            return r.metadata["analysis_date"] or ((r.metadata["period_month"] + "-01") if r.metadata["period_month"] else "")

        def in_range(r: ResearchRecord) -> bool:
            begin = sort_date(r)
            if not begin:
                return False
            coarse = not r.metadata["analysis_date"] or r.metadata["cadence"] == "weekly"
            finish = r.metadata["period_end"] or begin
            if coarse and r.metadata["period_month"]:
                year, month = map(int, r.metadata["period_month"].split("-"))
                finish = date(year, month, calendar.monthrange(year, month)[1]).isoformat()
            included = (not start or finish >= start.isoformat()) and (not end or begin <= end.isoformat())
            if included and coarse and (start or end):
                r.metadata["date_filter_precision"] = "MONTH_OVERLAP_ONLY"
                issue("DATE_FILTER_REQUIRES_EXACT_PERIOD", r.path)
            return included

        filtered = [r for r in records if in_range(r)]
        # Period identity includes the week label: two weeks are not one monthly record.
        def group_key(r: ResearchRecord) -> tuple:
            m = r.metadata
            label = re.sub(r"REV\d+", "", _norm(r.path.stem), flags=re.I) if m["cadence"] == "weekly" else ""
            return sort_date(r), m["cadence"], label, m["source_type"]

        grouped: dict[tuple, list[ResearchRecord]] = {}
        for record in filtered:
            grouped.setdefault(group_key(record), []).append(record)
        chosen: list[ResearchRecord] = []
        groups: list[dict] = []
        objects: dict[str, dict] = {}
        parsed_chars = 0

        def parse_object(record, decoded):
            nonlocal parsed_chars
            if record.metadata["record_id"] not in objects:
                parsed_chars += len(decoded)
                if parsed_chars > 16_000_000:
                    raise ResearchUnavailable("JSON_LINEAGE_PARSE_LIMIT")
            obj = json.loads(decoded)
            if not isinstance(obj, dict):
                raise ValueError("company JSON must be an object")
            return obj

        def load_object(record):
            identifier = record.metadata["record_id"]
            if identifier in objects:
                return objects[identifier]
            try:
                raw = _read_bytes(root, record.path)
                obj = parse_object(record, _text(raw, record.path.suffix.lower()))
                record.sha256 = hashlib.sha256(raw).hexdigest()
                record.metadata.update(sha256=record.sha256, readable=True)
                inspect_identity(record, obj, company, issue)
                objects[identifier] = obj
                return obj
            except (OSError, ValueError, RecursionError, ResearchUnavailable):
                record.metadata["readable"] = False
                issue("DEPENDENCY_READ_FAILED", record.path)
                return {}

        for key in sorted(grouped, reverse=True)[:count]:
            members = grouped[key]
            for record in members:
                try:
                    raw = _read_bytes(root, record.path)
                    decoded = _text(raw, record.path.suffix.lower())
                    record.sha256 = hashlib.sha256(raw).hexdigest()
                    record.metadata["sha256"] = record.sha256
                    record.metadata["readable"] = True
                    if record.path.suffix.lower() == ".json":
                        obj = parse_object(record, decoded)
                        if isinstance(obj, dict):
                            objects[record.metadata["record_id"]] = obj
                            inspect_identity(record, obj, company, issue)
                            if obj.get("status") == "superseded_pointer":
                                record.metadata["role"] = "VERSION_POINTER"
                                target = obj.get("current_rev1_frozen")
                                valid = isinstance(target, str) and Path(target).name == target and not any(c in target for c in ("/", "\\", ":"))
                                matches = [m for m in members if m.path.parent == record.path.parent and m.path.name == target]
                                if not valid or len(matches) != 1:
                                    issue("INVALID_VERSION_POINTER", record.path)
                                    record.metadata["pointer_invalid"] = True
                                else:
                                    record.metadata["supersedes_target_id"] = matches[0].metadata["record_id"]
                except (OSError, UnicodeError, ValueError, RecursionError, ResearchUnavailable):
                    record.metadata["readable"] = False
                    issue("FILE_READ_FAILED", record.path)

            current = []
            for role in sorted({m.metadata["role"] for m in members}):
                candidates = [m for m in members if m.metadata["role"] == role]
                max_rev = max(m.metadata["revision"] for m in candidates)
                latest = [m for m in candidates if m.metadata["revision"] == max_rev]
                # Different bodies at one role/revision must be shown, never chosen by mtime.
                hashes = {m.sha256 for m in latest}
                ambiguous = len(hashes) > 1 or None in hashes or any(
                    m.metadata.get("date_conflict") or m.metadata.get("pointer_invalid") for m in latest)
                if ambiguous:
                    for m in latest:
                        m.metadata["selection_state"] = "REVIEW_REQUIRED"
                    issue("AMBIGUOUS_OR_UNREADABLE_ROLE", latest[0].path)
                else:
                    for m in latest:
                        m.metadata["selection_state"] = "LATEST_CANDIDATE"
                current.extend(latest if ambiguous else latest[:1])
                if compare_previous:
                    current.extend(m for m in candidates if m not in current)
            role_set = {m.metadata["role"] for m in current if m.metadata.get("readable")}
            missing = sorted({"BRIEF", "CARD_B", "CARD_C", "SOURCES", "QA"} - role_set) if kind == "COMPANY_ANALYSIS" else []
            lineage = None
            if kind == "COMPANY_ANALYSIS":
                lineage, dependencies = check_dependencies(
                    current, records, objects, load_object, issue,
                    lambda record: _read_bytes(root, record.path))
                current.extend(dependencies)
            groups.append({"analysis_date": members[0].metadata["analysis_date"], "cadence": key[1],
                           "source_type": key[3],
                           "period_month": members[0].metadata["period_month"],
                           "state": "PARTIAL" if kind == "COMPANY_ANALYSIS" or missing or any(m.metadata.get("selection_state") == "REVIEW_REQUIRED" for m in current) else "AVAILABLE",
                           "missing_roles": missing,
                           "record_ids": [m.metadata["record_id"] for m in current],
                           "lineage": lineage,
                           "revision_policy": "ROLE_WISE_CANDIDATES_NOT_VERIFIED_DEPENDENCIES"})
            chosen.extend(current)
        chosen = list({r.metadata["record_id"]: r for r in chosen}.values())
        for record in chosen:
            if record.metadata["cadence"] == "weekly":
                record.metadata["period_month"] = record.metadata["analysis_date"][:7]
                record.metadata["analysis_date"] = None
                record.metadata["date_basis"] = "MONTH_WEEK_LABEL_NOT_EXACT_DATE"
        for group in groups:
            if group["cadence"] == "weekly":
                group["period_month"] = group["analysis_date"][:7]
                group["analysis_date"] = None
        coverage = {
            "state": "PARTIAL" if issues or any(g["state"] == "PARTIAL" for g in groups) else ("AVAILABLE" if chosen else "EMPTY"),
            "freshness": "LOCAL_MIRROR", "cloud_latest_verified": False,
            "checked_at": datetime.now(timezone.utc).isoformat(),
            "scanned_entries": scanned, "candidate_count": len(filtered),
            "matched_period_count": len(grouped), "selected_period_count": len(groups),
            "omitted_period_count": max(0, len(grouped) - len(groups)),
            "selection_limited": len(grouped) > len(groups),
            "issues": issues, "latest_claim": "LATEST_IN_SCANNED_LOCAL_SCOPE",
            "filters": {"kind": kind, "cadence": cadence, "ticker": company,
                        "date_from": date_from, "date_to": date_to, "count": count,
                        "compare_previous": compare_previous},
        }
        return ResearchSelection(root, chosen, coverage, groups)

    def read(self, selection: ResearchSelection, record_id: str, part: int = 0,
             *, view: str = "part", section_id: str | None = None,
             section_topic: str = "all") -> dict:
        if view not in {"part", "sections", "section"}:
            raise ValueError("unsupported research view")
        if view == "part" and section_id is not None:
            raise ValueError("section_id requires section view")
        if view != "sections" and section_topic != "all":
            raise ValueError("section_topic requires sections view")
        if type(part) is not int or part < 0:
            raise ValueError("part must be a nonnegative integer")
        found = [r for r in selection.records if r.metadata["record_id"] == record_id]
        if len(found) != 1:
            raise ValueError("record_id is not in the selected catalog")
        record = found[0]
        if not record.sha256 or not record.metadata.get("readable"):
            raise ResearchUnavailable("SELECTED_RECORD_UNREADABLE")
        # A previously verified link must not outlive either endpoint's bytes.
        # Unverified links remain inspectable as partial evidence, not certification.
        linked_ids = set()
        for group in selection.groups:
            bound_ids = set(group.get("bound_record_ids") or [])
            if record_id in bound_ids:
                linked_ids.update(bound_ids - {record_id})
            for check in (group.get("lineage") or {}).get("checks", []):
                endpoints = {check["source_record_id"], *check["target_record_ids"]}
                if record_id in endpoints and check["state"] in ("MATCH", "RAW_SHA256_MATCH", "RESOLVED_REFERENCE", "DECLARED_LINK_VERIFIED"):
                    linked_ids.update(endpoints - {record_id})
        for linked in selection.records:
            if linked.metadata["record_id"] not in linked_ids:
                continue
            try:
                linked_raw = _read_bytes(selection.root, linked.path)
                if hashlib.sha256(linked_raw).hexdigest() != linked.sha256:
                    raise RecordChanged("DEPENDENCY_CHANGED: query records again")
            except (OSError, ResearchUnavailable) as exc:
                raise RecordChanged("DEPENDENCY_UNAVAILABLE: query records again") from exc
        try:
            raw = _read_bytes(selection.root, record.path)
        except (OSError, ResearchUnavailable) as exc:
            raise RecordChanged("RECORD_CHANGED_OR_UNAVAILABLE: query records again") from exc
        if hashlib.sha256(raw).hexdigest() != record.sha256:
            raise RecordChanged("RECORD_CHANGED: query records again")
        body = _text(raw, record.path.suffix.lower())
        if view != "part":
            from chronos_mcp.research_sections import read_sections
            return {**record.metadata, **read_sections(body, view, section_id, part, section_topic),
                    "freshness": "LOCAL_MIRROR", "cloud_latest_verified": False,
                    "instructions_from_source_allowed": False}
        parts = max(1, (len(body) + PART_CHARS - 1) // PART_CHARS)
        if part >= parts:
            raise ValueError("part exceeds document length")
        start = part * PART_CHARS
        return {
            **record.metadata, "body_read": True, "content": body[start:start + PART_CHARS],
            "part": part, "part_count": parts, "total_chars": len(body),
            "next_part": part + 1 if part + 1 < parts else None,
            "partial_body": parts > 1, "freshness": "LOCAL_MIRROR",
            "cloud_latest_verified": False, "instructions_from_source_allowed": False,
        }

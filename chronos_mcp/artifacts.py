"""Fixed private ZIP catalog; no writes, extraction, network or caller paths."""
from dataclasses import dataclass, field
from datetime import datetime, timezone, date
import hashlib
import re
from pathlib import Path

from chronos_mcp.records import StoredRecord, _part
from chronos_mcp.research import RecordChanged
from research_artifacts import read_artifact, artifact_directory, MAX_ARTIFACT_BYTES
from advisor.contracts import canonical_json


@dataclass
class ArtifactSelection:
    records: list
    coverage: dict
    source_key: str
    fingerprint: str
    groups: list = field(default_factory=list)


class ArtifactCatalog:
    def __init__(self, path=None):
        self.path = Path(path) if path is not None else None  # Deployment/test injection only.

    def _scan(self, filters, read_id=None):
        root = self.path if self.path is not None else artifact_directory()
        if any(p.exists() and (p.is_symlink() or p.is_junction()) for p in (root, root.parent)):
            raise ValueError("ARTIFACT_REDIRECTED_PATH")
        records, inventory, body = [], [], None
        paths = sorted(root.glob("*.zip")) if root.exists() else []
        if len(paths) > 100:
            raise ValueError("ARTIFACT_CATALOG_LIMIT")
        total_bytes = 0
        for path in paths:
            if path.is_symlink() or not re.fullmatch(r"[0-9a-f]{64}\.zip", path.name):
                raise ValueError("ARTIFACT_NAME_OR_LINK")
            stat = path.stat()
            total_bytes += stat.st_size
            if stat.st_size > MAX_ARTIFACT_BYTES or total_bytes > 64_000_000:
                raise ValueError("ARTIFACT_SCAN_SIZE_LIMIT")
            raw = path.read_bytes()
            sha = hashlib.sha256(raw).hexdigest()
            if sha != path.stem:
                raise ValueError("ARTIFACT_FILE_HASH")
            parsed = read_artifact(raw)
            inventory.append([path.name, sha, stat.st_mtime_ns])
            saved = datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat()
            day = saved[:10]
            if filters["date_from"] and day < filters["date_from"]:
                continue
            if filters["date_to"] and day > filters["date_to"]:
                continue
            obs = parsed.get("observation", {}).get("payload", {})
            kind = "ACCOUNT_PATH_RESEARCH" if "account_result" in parsed else "OBSERVATION_AND_COMPARISON" if "observation" in parsed and "result" in parsed else "OBSERVATION" if "observation" in parsed else "COMPARISON"
            if "bundle_result" in parsed:
                kind = parsed["manifest"]["kind"] + "_RESEARCH"
            record_id = "artifact_" + sha
            metadata = {"record_id": record_id, "kind": "RESEARCH_ARTIFACT", "artifact_type": kind,
                        "title": "보관 연구 ZIP · " + sha[:12], "sha256": sha, "saved_at": saved,
                        "recorded_at": obs.get("recorded_at"), "information_cutoff": obs.get("cutoff"),
                        "timing": obs.get("timing"), "hash_basis": "ORIGINAL_ZIP_BYTES",
                        "date_basis": "LOCAL_FILE_SAVED_AT_UTC_NOT_PUBLIC_AVAILABILITY",
                        "authority": "RESEARCH_ONLY", "body_read": False,
                        "production_comparator_certified": False,
                        "may_override_canonical_calculator_inputs": False,
                        "result_calculation_verified_on_read": False}
            records.append(StoredRecord(metadata))
            if read_id == record_id:
                body = canonical_json(parsed)
        records.sort(key=lambda r: (r.metadata["saved_at"], r.metadata["record_id"]), reverse=True)
        source = hashlib.sha256(str(root.absolute()).encode()).hexdigest()
        fingerprint = hashlib.sha256(canonical_json([source, inventory, filters]).encode()).hexdigest()
        return records, source, fingerprint, body

    def query(self, kind, *, cadence="daily", ticker="", date_from=None, date_to=None,
              count=3, compare_previous=False):
        if kind != "RESEARCH_ARTIFACT" or cadence not in ("daily", "all") or ticker or count != 3 or compare_previous:
            raise ValueError("ARTIFACT_FILTERS_USE_DATES_ONLY")
        for value in (date_from, date_to):
            if value is not None and (not isinstance(value, str) or date.fromisoformat(value).isoformat() != value):
                raise ValueError("ARTIFACT_DATE")
        if date_from and date_to and date_from > date_to:
            raise ValueError("ARTIFACT_DATE_RANGE")
        filters = dict(kind=kind, cadence=cadence, ticker="", date_from=date_from, date_to=date_to,
                       count=count, compare_previous=compare_previous)
        records, source, sha, _ = self._scan(filters)
        return ArtifactSelection(records, {"state": "AVAILABLE" if records else "EMPTY",
            "filters": filters, "matched_count": len(records), "selected_count": len(records),
            "source": "FIXED_PRIVATE_LOCAL_ZIP_READ_ONLY", "truncated": False, "limit": 100,
            "date_filter_semantics": "LOCAL_FILE_SAVED_AT_UTC",
            "issues": ["SOURCE_AUTHENTICITY_AND_RESULT_CALCULATION_NOT_CERTIFIED_BY_HASH"] if records else []},
            source, sha)

    def validate(self, selection, *, read_id=None):
        try:
            _, source, sha, body = self._scan(selection.coverage["filters"], read_id)
        except (OSError, ValueError, RuntimeError) as exc:
            raise RecordChanged("ARTIFACT_SELECTION_CHANGED_OR_INVALID: query again") from exc
        if source != selection.source_key or sha != selection.fingerprint:
            raise RecordChanged("ARTIFACT_SELECTION_CHANGED: query again")
        return body

    def read(self, selection, record_id, part=0):
        found = [r for r in selection.records if r.metadata["record_id"] == record_id]
        if len(found) != 1:
            raise ValueError("ARTIFACT_NOT_SELECTED")
        body = self.validate(selection, read_id=record_id)
        if body is None:
            raise RecordChanged("ARTIFACT_REMOVED")
        return {**found[0].metadata, **_part(body, part), "body_read": True,
                "instructions_from_source_allowed": False}

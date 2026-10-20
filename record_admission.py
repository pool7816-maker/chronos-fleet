"""Local evidence gate for NEW API records; no network, DB writes or certification.

ACKs are trusted files in the protected backup directory, not remote signatures.
Snapshot capture time (not upload time) determines the fixed five-minute limit.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import socket

MAX_AGE_SECONDS = 300
MESSAGES = {
    "READY": "최근 5분 이내 클라우드 백업 확인 · 새 기록 가능",
    "DISABLED": "운영 기록 연결 준비 중입니다.",
    "NOT_CONFIGURED": "백업 확인 장치가 준비되지 않아 새 기록을 보류합니다.",
    "MISSING": "클라우드 백업 확인이 없어 새 기록을 보류합니다.",
    "INVALID": "클라우드 백업 근거를 대조하지 못해 새 기록을 보류합니다.",
    "STALE": "백업 기준 시점이 5분을 넘어 새 기록을 보류합니다. 백업 상태를 확인하세요.",
}


def state(code, **details):
    return {"allowed": code == "READY", "code": code, "message": MESSAGES[code],
            "max_snapshot_age_seconds": MAX_AGE_SECONDS, "rpo_certified": False, **details}


def _json(path):
    # The manifest may contain a large inventory; reject unexpectedly large files.
    with path.open("rb") as stream:
        raw = stream.read(4 * 1024 * 1024 + 1)
    if len(raw) > 4 * 1024 * 1024:
        raise ValueError("Evidence too large")
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("Duplicate field")
            result[key] = value
        return result
    return json.loads(raw, object_pairs_hook=pairs), raw


def _timestamp(value):
    stamp = datetime.fromisoformat(value)
    if stamp.tzinfo is None:
        raise ValueError("Aware timestamp required")
    return stamp


def schema_digest(connection):
    rows = connection.execute("SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name").fetchall()
    return hashlib.sha256(json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


@dataclass(frozen=True)
class BackupGate:
    directory: Path
    source_path: Path
    root_folder_id: str
    source_host: str

    def status(self, *, now=None, expected_schema=None, include_evidence=False):
        now = now or datetime.now(timezone.utc)
        try:
            paths = sorted(self.directory.glob("ack_chronos_*.json"), reverse=True)
            if not paths:
                return state("MISSING")
            ack_path = paths[0]
            ack, ack_raw = _json(ack_path)
            name = ack["manifest_file"]
            if (not isinstance(name, str) or Path(name).name != name
                    or not re.fullmatch(r"chronos_[A-Za-z0-9_-]+\.json", name)
                    or ack_path.name != "ack_" + Path(name).stem + ".json"):
                raise ValueError("Invalid manifest reference")
            manifest_path = self.directory / name
            for path in (ack_path, manifest_path):
                if path.is_symlink() or path.resolve().parent != self.directory.resolve():
                    raise ValueError("Evidence path escaped")
            manifest, raw = _json(manifest_path)
            if (ack["contract"] != "chronos.drive_backup.ack.v1" or ack["cloud_verified"] is not True
                    or ack["root_folder_id"] != self.root_folder_id
                    or ack["manifest_sha256"] != hashlib.sha256(raw).hexdigest()
                    or manifest["contract"] != "chronos.backup.v1"
                    or not re.fullmatch(r"[0-9a-f]{64}", manifest["database_sha256"])
                    or ack["database_sha256"] != manifest["database_sha256"]
                    or ack["captured_at"] != manifest["captured_at"]
                    or ack["source_path"] != manifest["source_path"]
                    or Path(manifest["source_path"]).resolve() != self.source_path.resolve()
                    or ack["source_host"] != self.source_host
                    or manifest["source_host"] != self.source_host):
                raise ValueError("Evidence binding differs")
            if expected_schema is not None and manifest["inventory"]["schema_sha256"] != expected_schema:
                raise ValueError("Snapshot schema differs from writer")
            captured = _timestamp(manifest["captured_at"])
            verified = _timestamp(manifest["verified_at"])
            acknowledged = _timestamp(ack["acknowledged_at"])
            if not captured <= verified <= acknowledged <= now:
                raise ValueError("Invalid evidence clock")
            objects = ack["provider_objects"]
            db_name = manifest["database_file"]
            if (not isinstance(db_name, str) or Path(db_name).name != db_name
                    or "/" in db_name or "\\" in db_name or ":" in db_name or not db_name.endswith(".db")
                    or not isinstance(objects, list) or len(objects) != 2
                    or {obj["name"] for obj in objects} != {name, db_name}
                    or len({obj["id"] for obj in objects}) != 2):
                raise ValueError("Invalid provider objects")
            for obj in objects:
                if (not isinstance(obj["id"], str) or not obj["id"] or type(obj["size"]) is not int
                        or obj["size"] <= 0 or not re.fullmatch(r"[0-9a-f]{32}", obj["md5"])):
                    raise ValueError("Invalid provider metadata")
                if obj["name"] == name and (obj["size"] != len(raw)
                        or obj["md5"] != hashlib.md5(raw).hexdigest()):
                    raise ValueError("Provider manifest differs")
            age = (now - captured).total_seconds()
            result = state("READY" if age <= MAX_AGE_SECONDS else "STALE",
                         snapshot_age_seconds=round(age, 3), captured_at=captured.isoformat(),
                         acknowledged_at=acknowledged.isoformat())
            if include_evidence:
                result["evidence"] = {"ack_sha256": hashlib.sha256(ack_raw).hexdigest(),
                    "manifest_sha256": ack["manifest_sha256"], "captured_at": captured.isoformat(),
                    "database_sha256": ack["database_sha256"], "schema_sha256": manifest["inventory"]["schema_sha256"]}
            return result
        except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError):
            return state("INVALID")

    def require_ready(self, connection):
        # Bind to the actual SQLite handle, not merely a cached process path.
        path = connection.execute("PRAGMA database_list").fetchone()[2]
        if Path(path).resolve() != self.source_path.resolve() or socket.gethostname() != self.source_host:
            deny_new_record(connection)
        import host_config
        installed = host_config.load()
        if (not installed or installed["schema_version"] != 3 or installed["write_policy"] != "API_ONLY"
                or installed["database_role"] != "PRODUCTION" or installed["host_role"] != "PRIMARY"
                or installed["writer_host"].casefold() != self.source_host.casefold()
                or Path(installed["db_path"]).resolve() != self.source_path.resolve()):
            deny_new_record(connection)
        result = self.status(expected_schema=schema_digest(connection), include_evidence=True)
        if not result["allowed"]:
            from platform_api_core import APIError
            raise APIError("BACKUP_NOT_READY", result["message"], 503)
        return result["evidence"]


def deny_new_record(_connection):
    from platform_api_core import APIError
    raise APIError("BACKUP_NOT_READY", MESSAGES["NOT_CONFIGURED"], 503)

"""Private, machine-local installation settings; no DB/network/write side effects."""
from __future__ import annotations

import json
import os
from pathlib import Path

from installation_paths import relocated_path, relocated_research_path

ROOT = Path(__file__).resolve().parent
FIELDS = {"schema_version", "advisor_root", "db_path", "research_root", "writer_host", "host_role"}
FIELDS_V2 = FIELDS | {"database_role"}
FIELDS_V3 = FIELDS_V2 | {"write_policy"}


class HostConfigurationError(RuntimeError):
    pass


def validate(value: dict) -> dict:
    if not isinstance(value, dict) or type(value.get("schema_version")) is not int:
        raise HostConfigurationError("chronos.local.json: unsupported settings schema")
    version = value["schema_version"]
    if version not in (1, 2, 3) or set(value) != {1: FIELDS, 2: FIELDS_V2, 3: FIELDS_V3}[version]:
        raise HostConfigurationError("chronos.local.json: unsupported settings schema")
    if version >= 2 and (not isinstance(value["database_role"], str)
                         or value["database_role"] not in {"PRODUCTION", "DEVELOPMENT"}):
        raise HostConfigurationError("Invalid database role")
    if version == 3 and (not isinstance(value["write_policy"], str)
                         or value["write_policy"] not in {"LEGACY", "FROZEN", "API_ONLY"}):
        raise HostConfigurationError("Invalid write policy")
    if not isinstance(value["host_role"], str) or value["host_role"] not in {"PRIMARY", "READ_ONLY"}:
        raise HostConfigurationError("Invalid host role")
    if not isinstance(value["writer_host"], str) or not value["writer_host"].strip():
        raise HostConfigurationError("Writer host is required")
    for name in ("advisor_root", "db_path", "research_root"):
        if not isinstance(value[name], str) or not Path(value[name]).is_absolute():
            raise HostConfigurationError(f"Absolute path required: {name}")
    return dict(value)


def load(root: Path | None = None) -> dict | None:
    # No arbitrary environment-selected settings file: each checkout owns its config.
    path = (root or ROOT) / "chronos.local.json"
    if not path.exists():
        return None  # existing installations retain their legacy contracts
    try:
        value = validate(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError) as exc:
        raise HostConfigurationError("Cannot read chronos.local.json") from exc
    for field in ("db_path", "advisor_root"):
        value[field] = str(relocated_path(value[field]))
    value["research_root"] = str(relocated_research_path(value["research_root"]))
    for env, field in (("CHRONOS_DB_PATH", "db_path"),
                       ("CHRONOS_RESEARCH_ROOT", "research_root"),
                       ("CHRONOS_WRITER_HOST", "writer_host")):
        supplied = os.environ.get(env, "").strip()
        expected = value[field]
        same = (supplied.casefold() == expected.casefold() if field == "writer_host"
                else os.path.normcase(os.path.abspath(supplied)) == os.path.normcase(expected))
        if supplied and not same:
            raise HostConfigurationError(f"Conflicting {env}; remove the obsolete override")
    return value


def configured(field: str, env: str, default: str = "") -> str:
    settings = load()
    return settings[field] if settings else os.environ.get(env, default).strip()

"""Private server runner. No registration, migration or app-load writes.

Financial writer cutover is a separate reviewed step. CLI defaults to preflight.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import socket
from urllib.parse import urlsplit
from installation_paths import relocated_path

ROOT = Path(__file__).resolve().parent
FIELDS = {"schema_version", "owner_login", "origin", "port", "db_path", "writes_enabled"}


def validate(value):
    if not isinstance(value, dict) or set(value) != FIELDS or type(value["schema_version"]) is not int or value["schema_version"] not in (1, 2):
        raise ValueError("Unsupported server configuration")
    if type(value["writes_enabled"]) is not bool or (value["schema_version"] == 1 and value["writes_enabled"] is not False):
        raise ValueError("Pilot must be read-only; writer cutover is not approved here")
    if type(value["port"]) is not int or not 1024 <= value["port"] <= 65535:
        raise ValueError("Invalid localhost port")
    if not isinstance(value["db_path"], str) or not Path(value["db_path"]).is_absolute():
        raise ValueError("Explicit absolute database path required")
    if not isinstance(value["owner_login"], str) or not isinstance(value["origin"], str):
        raise ValueError("Owner login and HTTPS origin required")
    from platform_api import AccessPolicy
    AccessPolicy(value["owner_login"], value["origin"])
    url = urlsplit(value["origin"])
    if not url.hostname.endswith(".ts.net") or url.netloc != url.hostname:
        raise ValueError("Exact lower-case Tailscale HTTPS origin required")
    return dict(value)


def load(path=None):
    path = path or ROOT / "chronos.server.local.json"
    value = validate(json.loads(Path(path).read_text(encoding="utf-8")))
    return {**value, "db_path": str(relocated_path(value["db_path"]))}


def writer_gate(value):
    """Explicit startup-only validation. Never grants host authority or migrates."""
    import ctypes
    import host_config
    from backup_cycle import load as load_cycle
    from drive_backup import load as load_delivery
    from record_admission import BackupGate
    from database import _env_truthy, _is_shared_path
    installed = host_config.load()
    path = Path(value["db_path"]).resolve()
    if (not installed or installed["schema_version"] != 3
            or installed["database_role"] != "PRODUCTION" or installed["host_role"] != "PRIMARY"
            or installed["write_policy"] != "API_ONLY"
            or installed["writer_host"].casefold() != socket.gethostname().casefold()
            or Path(installed["db_path"]).resolve() != path
            or _env_truthy("CHRONOS_FORCE_READ_ONLY")):
        raise ValueError("Installed PRIMARY/PRODUCTION/API_ONLY writer authority required")
    if (os.name != "nt" or ctypes.windll.kernel32.GetDriveTypeW(str(path.anchor)) != 3
            or path.is_relative_to(ROOT) or _is_shared_path(str(path))):
        raise ValueError("Separate local fixed operating storage required")
    cycle = load_cycle(path.parent / "backup-cycle.json")
    if Path(cycle["db_path"]).resolve() != path:
        raise ValueError("Backup source differs from server writer")
    delivery = load_delivery(cycle["delivery_config"])
    directory = Path(cycle["backup_directory"]).resolve()
    if directory.is_relative_to(ROOT) or directory == path.parent:
        raise ValueError("Separate protected backup directory required")
    return BackupGate(directory, path, delivery["root_folder_id"], socket.gethostname())


def preflight(value, *, enable_writes=False):
    value = validate(value)
    if enable_writes is not (value["writes_enabled"] is True):
        raise ValueError("Writer requires schema 2 writes_enabled=true AND explicit --enable-writes")
    from database import require_database_target
    from schema_migrations import inspect_schema
    from server_backup import readonly
    target = require_database_target()
    if Path(target.path).resolve() != Path(value["db_path"]).resolve():
        raise ValueError("Runtime engine database differs from reviewed server path")
    with readonly(target.path) as con:
        schema = inspect_schema(con)
        integrity = con.execute("PRAGMA quick_check").fetchall() == [("ok",)]
        from record_admission import schema_digest
        schema_hash = schema_digest(con) if enable_writes else None
    if not schema.compatible or not integrity or (enable_writes and schema.current_version < 12):
        raise ValueError("Database schema/integrity preflight failed")
    gate = writer_gate(value) if enable_writes else None
    from record_admission import state
    return {"ready_for_readonly_pilot": not enable_writes, "ready_for_writer_runtime": enable_writes,
            "host": socket.gethostname(),
            "db_path": target.path, "schema_version": schema.current_version,
            "optional_pending_versions": list(schema.pending_versions),
            "bind": "127.0.0.1", "port": value["port"], "workers": 1,
            "writes_enabled": enable_writes,
            "write_admission": gate.status(expected_schema=schema_hash) if gate else state("DISABLED"),
            "unattended_certified": False,
            "phone_certified": False, "rpo_certified": False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--serve", action="store_true")
    parser.add_argument("--enable-writes", action="store_true")
    parser.add_argument("--startup-wait-seconds", type=int, default=0)
    args = parser.parse_args(argv)
    status_path = ROOT / 'logs' / 'server_runtime_status.json'
    def report(value):
        from server_lifecycle import atomic_json
        atomic_json(status_path, value)
    try:
        value = load(args.config)
        if args.enable_writes is not value['writes_enabled']:
            raise ValueError('Writer requires reviewed configuration AND explicit --enable-writes')
        if args.startup_wait_seconds and not args.serve:
            raise ValueError('Startup waiting requires explicit --serve')
        if args.serve:
            from server_lifecycle import new_identity, wait_for_storage, now_iso
            identity = new_identity(ROOT, value)
            report({'phase': 'STARTING', 'recorded_at': now_iso(), 'instance': identity})
            wait_for_storage(value, args.startup_wait_seconds,
                             report=lambda status: report({**status, 'instance': identity}))
        evidence = preflight(value, enable_writes=args.enable_writes)
        if not args.serve:
            print(json.dumps(evidence, ensure_ascii=False, indent=2))
            return 0
        # Process-only safeguard; neither OS env nor host configuration is changed.
        if not args.enable_writes:
            os.environ["CHRONOS_FORCE_READ_ONLY"] = "1"
        import uvicorn
        from server_lifecycle import expected_identity
        expected = expected_identity(ROOT, value)
        if any(identity[key] != expected[key] for key in expected):
            raise ValueError('Runtime source changed during startup')
        from platform_api import AccessPolicy, create_app
        uvicorn.run(create_app(AccessPolicy(value["owner_login"], value["origin"]),
                              writes_enabled=args.enable_writes,
                              runtime_identity=identity,
                              backup_gate=writer_gate(value) if args.enable_writes else None),
                    host="127.0.0.1", port=value["port"], workers=1,
                    proxy_headers=False, access_log=False)
        report({'phase': 'STOPPED', 'recorded_at': now_iso(), 'instance': identity})
        return 0
    except (OSError, ValueError, RuntimeError, ImportError, SystemExit) as exc:
        if args.serve:
            from server_lifecycle import now_iso
            report({'phase': 'FAILED', 'recorded_at': now_iso(), 'reason': 'STORAGE_UNAVAILABLE' if isinstance(exc, TimeoutError) else 'STARTUP_FAILED'})
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

"""Fresh interpreter entry for a caller-approved archived v1 audit. Never an app entry."""
import hashlib
from importlib import metadata
import json
import os
from pathlib import Path
import platform
import re
import sqlite3
import sys
import time


def _digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False,
                                    separators=(",", ":")).encode("utf-8")).hexdigest()


def main():
    request = json.loads(sys.stdin.buffer.read(131073))
    root = Path(request["bundle"]).resolve(strict=True)
    pack = request["manifest"]
    deadline = time.monotonic()+request["timeout_seconds"]
    # -I -S avoids current checkout, user site and .pth startup imports.
    sys.path.insert(0, str(root))
    for path in request["site_paths"]:
        sys.path.append(path)
    def guard(event, args):
        if event == "open":
            mode, flags = args[1], args[2]
            if isinstance(mode, str) and any(c in mode for c in "wax+") or isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND):
                raise RuntimeError("ANNEX_RUNTIME_WRITE_DENIED")
        if event.startswith("subprocess.") or event in ("socket.connect", "socket.bind", "socket.sendto",
                "socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr") or event in (
                "os.system", "os.remove", "os.rename", "os.rmdir", "os.mkdir", "os.truncate", "os.link", "os.symlink"):
            raise RuntimeError("ANNEX_RUNTIME_DENIED_"+event.replace(".", "_").upper())
        if event == "sqlite3.connect":
            uri = Path(request["database"]).as_uri()+"?mode=ro"
            if args[0] != uri:
                raise RuntimeError("ANNEX_RUNTIME_CONNECTION_DENIED")
    sys.addaudithook(guard)

    def code_check():
        for name, expected in pack["payload"]["files"].items():
            path = root/name
            if path.is_symlink() or root not in path.resolve(strict=True).parents:
                raise RuntimeError("ANNEX_RUNTIME_SOURCE_PATH")
            data = path.read_text(encoding="utf-8").replace("\r\n", "\n").encode("utf-8")
            if hashlib.sha256(data).hexdigest() != expected:
                raise RuntimeError("ANNEX_RUNTIME_CODE_CHANGED")
    def environment():
        packages = {}
        for dist in metadata.distributions():
            name = re.sub(r"[-_.]+", "-", dist.metadata["Name"]).lower()
            if name in packages:
                raise RuntimeError("ANNEX_RUNTIME_DUPLICATE_PACKAGE")
            packages[name] = dist.version
        return {"python": platform.python_version(), "implementation": platform.python_implementation(),
                "platform": sys.platform, "machine": platform.machine(), "packages": dict(sorted(packages.items()))}
    code_check()
    if environment() != pack["payload"]["runtime"]:
        raise RuntimeError("ANNEX_RUNTIME_MANIFEST_OR_ENVIRONMENT")
    import annex_history as history
    import annex_sources as sources
    if sources.producer_identity() != pack["payload"]["producer_identity"]:
        raise RuntimeError("ANNEX_RUNTIME_PRODUCER_CHANGED")
    con = sqlite3.connect(Path(request["database"]).as_uri()+"?mode=ro", uri=True, timeout=.25)
    try:
        con.execute("PRAGMA query_only=ON")
        con.execute("BEGIN")
        allowed = {sqlite3.SQLITE_READ, sqlite3.SQLITE_SELECT, sqlite3.SQLITE_FUNCTION,
                   sqlite3.SQLITE_TRANSACTION, sqlite3.SQLITE_PRAGMA, sqlite3.SQLITE_RECURSIVE}
        def authorizer(action, one, two, _db, _trigger):
            if action not in allowed:
                return sqlite3.SQLITE_DENY
            if action == sqlite3.SQLITE_PRAGMA and (one not in ("table_info", "database_list", "data_version", "schema_version") or two is not None and one != "table_info"):
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK
        con.set_authorizer(authorizer)
        result = history.audit(con, request["pin"], deadline=deadline)
        code_check()
        if environment() != pack["payload"]["runtime"]:
            raise RuntimeError("ANNEX_RUNTIME_MANIFEST_OR_ENVIRONMENT")
        loaded = {}
        allowed_roots = [root, Path(sys.base_prefix).resolve(), *(Path(p).resolve() for p in request["site_paths"])]
        for module, value in tuple(sys.modules.items()):
            filename = getattr(value, "__file__", None)
            if filename and not any(Path(filename).resolve() == base or base in Path(filename).resolve().parents for base in allowed_roots):
                raise RuntimeError("ANNEX_RUNTIME_IMPORT_ORIGIN")
            if filename and root in Path(filename).resolve().parents:
                name = Path(filename).resolve().relative_to(root).as_posix()
                if name not in pack["payload"]["files"]:
                    raise RuntimeError("ANNEX_RUNTIME_UNREGISTERED_IMPORT")
                loaded[module] = name
        for module in ("annex_history", "annex_sources", "config", "analyzers.annex_state"):
            if module not in loaded:
                raise RuntimeError("ANNEX_RUNTIME_IMPORT_ORIGIN")
        body = {"contract": "chronos.annex_archived_audit.v1", "manifest_sha256": pack["sha256"],
                "producer_identity_sha256": _digest(sources.producer_identity()), "trusted_history_pin": request["pin"],
                "sequence": result["receipt"]["payload"]["sequence"], "audit_sha256": result["receipt"]["sha256"],
                "checkpoint_sha256": result["checkpoint"]["sha256"],
                "market_state": result["checkpoint"]["payload"]["market_state"],
                "loaded_source_count": len(loaded), "scope": "ARCHIVED_HISTORY_REPLAY_ONLY",
                "db_writes": False, "production_connected": False, "execution_authority": False,
                "package_binary_integrity_certified": False}
        print(json.dumps({"status": "VERIFIED_ARCHIVED_SHADOW", "payload": body, "sha256": _digest(body)}))
    finally:
        con.rollback()
        con.close()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        msg = str(exc)
        code = msg if re.fullmatch(r"[A-Z][A-Z0-9_]{1,99}", msg) else "ANNEX_RUNTIME_CHILD_UNAVAILABLE"
        print(json.dumps({"status": "UNAVAILABLE", "error_code": code, "db_writes": False}))
        raise SystemExit(1)

"""Explicit offline record rehearsal using a NEW private backup restore.

Default is a read-only plan. Never starts the operating writer or edits its
settings. The copied installation is a fixture for exercising the unchanged
PRIMARY/API_ONLY gates, not a production cutover or cloud/RPO certificate.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import threading
import uuid

ROOT = Path(__file__).resolve().parent
CONTRACT = "chronos.record_rehearsal.v1"
ORIGIN = "https://rehearsal.invalid.ts.net"
OWNER = "offline-rehearsal@example.invalid"


def save_new(path, value):
    with Path(path).open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)


def plain_path(value):
    path = Path(value)
    if not path.is_absolute():
        raise ValueError("Explicit absolute paths required")
    if any(p.is_symlink() or p.is_junction() for p in (path, *path.parents)):
        raise ValueError("Linked rehearsal paths are not supported")
    return path.resolve()


def source_files(root):
    result = subprocess.run(["git", "-C", str(root), "ls-files", "-z"],
                            check=True, capture_output=True)
    allowed = {".py", ".json", ".md", ".toml", ".txt", ".ini", ".html", ".js",
               ".mjs", ".cjs", ".css", ".svg", ".png", ".webmanifest"}
    files = []
    for raw in result.stdout.split(b"\0"):
        if not raw:
            continue
        path = root / os.fsdecode(raw)
        if (path.suffix.lower() not in allowed or path.name in
                {"chronos.local.json", "chronos.server.local.json", "secrets.json"}):
            continue
        if plain_path(path).is_relative_to(root) and path.is_file():
            files.append(path)
        else:
            raise ValueError("Tracked source escapes checkout or is missing")
    if root / Path(__file__).name not in files:
        # Newly authored source must be staged before making its fixture copy.
        raise ValueError("Stage rehearsal source before preparing a copy")
    return files


def plan(manifest, destination):
    from server_backup import verify
    manifest, destination = plain_path(manifest), plain_path(destination)
    value, database = verify(manifest)
    if (destination.exists() or not destination.parent.is_dir()
            or destination.is_relative_to(ROOT) or ROOT.is_relative_to(destination)
            or destination.is_relative_to(database.parent)
            or destination.is_relative_to(plain_path(value["source_path"]).parent)
            or destination.is_relative_to(manifest.parent)):
        raise ValueError("NEW storage outside checkout and backup directory required")
    return {"contract": CONTRACT, "backup_manifest": str(manifest),
            "destination": str(destination), "database_sha256": value["database_sha256"],
            "writes": False, "production_activation": False, "external_network": False,
            "cloud_evidence": "SIMULATED_LOCAL_FIXTURE_ONLY"}


def prepare(manifest, destination):
    reviewed = plan(manifest, destination)
    files = source_files(ROOT)
    destination = Path(reviewed["destination"])
    # Windows callers must choose already protected storage. Do not widen ACLs.
    if os.name == "nt":
        from setup_drive_credentials import private_directory
        private_directory(destination.parent)
    destination.mkdir()  # Exclusive; failed/incomplete evidence is retained.
    app = destination / "app"
    data = destination / "data"
    app.mkdir()
    data.mkdir()
    hashes = {}
    for path in files:
        relative = path.relative_to(ROOT)
        target = app / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
        hashes[relative.as_posix()] = hashlib.sha256(target.read_bytes()).hexdigest()
    from server_backup import restore
    restored = restore(manifest, data / "chronos.db")
    settings = {"schema_version": 3, "database_role": "PRODUCTION", "host_role": "PRIMARY",
                "writer_host": socket.gethostname(), "write_policy": "API_ONLY",
                "db_path": str(data / "chronos.db"), "advisor_root": str(destination / "advisor"),
                "research_root": str(destination / "research-unconnected")}
    save_new(app / "chronos.local.json", settings)
    marker = {**reviewed, "writes": "ISOLATED_COPY_ONLY", "fixture_profile_only": True,
              "app_root": str(app), "nonce": uuid.uuid4().hex, "source_sha256": hashes,
              "restore": restored, "production_activation": False,
              "phone_device_certified": False, "rpo_rto_certified": False}
    save_new(destination / "rehearsal.json", marker)
    return marker


def serve(marker_path):
    marker_path = plain_path(marker_path)
    marker = json.loads(marker_path.read_text(encoding="utf-8"))
    if (marker.get("contract") != CONTRACT or marker.get("fixture_profile_only") is not True
            or marker.get("production_activation") is not False
            or Path(marker.get("app_root", "")).resolve() != ROOT
            or marker_path != ROOT.parent / "rehearsal.json"):
        raise ValueError("Serve only from the newly prepared fixture checkout")
    destination = ROOT.parent
    for name, expected in marker["source_sha256"].items():
        path = plain_path(ROOT / name)
        if not path.is_relative_to(ROOT) or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError("Fixture source changed after preparation")
    import host_config
    settings = host_config.load()
    if Path(settings["db_path"]).resolve() != destination / "data" / "chronos.db":
        raise ValueError("Fixture database binding differs")
    from development_safety import SQLiteSandbox
    SQLiteSandbox(destination).install()

    def offline_audit(event, args):
        if event == "socket.connect":
            address = args[1]
            if (not isinstance(address, tuple) or not ipaddress.ip_address(address[0]).is_loopback
                    or address[1] in (8765, 8501)):
                raise RuntimeError("Rehearsal external connection blocked")
        if event == "subprocess.Popen":
            raise RuntimeError("Rehearsal child programs blocked")
    sys.addaudithook(offline_audit)
    # Exercise the process guards before accepting browser requests. None of
    # these forbidden targets is opened or contacted; audit rejects them first.
    import sqlite3
    from development_safety import IsolationError
    blocked = {}
    escape = destination.parent / ("blocked-" + marker["nonce"] + ".db")
    try:
        sqlite3.connect(escape)
    except IsolationError:
        blocked["sqlite_outside_fixture"] = True
    with sqlite3.connect(settings["db_path"]) as probe:
        try:
            probe.execute("ATTACH DATABASE '" + str(escape).replace("'", "''") + "' AS outside")
        except sqlite3.DatabaseError:
            blocked["sqlite_attach_outside_fixture"] = True
    if escape.exists():
        raise RuntimeError("Fixture SQLite isolation failed")
    with socket.socket() as probe:
        try:
            probe.connect(("192.0.2.1", 443))
        except RuntimeError as exc:
            if str(exc) == "Rehearsal external connection blocked":
                blocked["external_connection"] = True
    try:
        subprocess.run([sys.executable, "-c", "pass"], check=True)
    except RuntimeError as exc:
        if str(exc) == "Rehearsal child programs blocked":
            blocked["child_programs"] = True
    if len(blocked) != 4:
        raise RuntimeError("Fixture isolation self-check failed")
    from server_backup import create_backup, readonly, verify
    from drive_backup import upload
    from record_admission import BackupGate
    backups = destination / "fixture-backups"
    gate = BackupGate(backups, Path(settings["db_path"]), "OFFLINE_FIXTURE", socket.gethostname())

    def publish_backup(stale=False):
        manifest = create_backup(settings["db_path"], backups)
        value = json.loads(manifest.read_text(encoding="utf-8"))
        if stale:
            for key in ("captured_at", "verified_at"):
                value[key] = (datetime.fromisoformat(value[key]) - timedelta(minutes=10)).isoformat()
            # Only the new fixture's evidence is adjusted; retain original bytes.
            save_new(manifest.with_suffix(".original-evidence"), json.loads(manifest.read_text(encoding="utf-8")))
            manifest.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
        def provider(_config, args):
            if args[0] == "copyto":
                return ""
            path = backups / args[1].split(":", 1)[1]
            return json.dumps({"IsDir": False, "ID": "fixture-" + path.name, "Size": path.stat().st_size,
                               "Hashes": {"md5": hashlib.md5(path.read_bytes()).hexdigest()}})
        ack = upload(manifest, {"remote_name": "fixture", "root_folder_id": "OFFLINE_FIXTURE"}, runner=provider)
        save_new(backups / ("ack_" + manifest.stem + ".json"), ack)
        verify(manifest)
        return gate.status()

    publish_backup()
    from platform_api import AccessPolicy, create_app
    import analyzers.mutation_sync as sync
    original_refresh = sync.synchronize_portfolio_dependents
    faults = {"fail_refresh_once": False, "refresh_calls": 0}

    def refresh(*args, **kwargs):
        faults["refresh_calls"] += 1
        if faults["fail_refresh_once"]:
            faults["fail_refresh_once"] = False
            raise RuntimeError("Explicit isolated rehearsal fault")
        return original_refresh(*args, **kwargs)
    sync.synchronize_portfolio_dependents = refresh
    app = create_app(AccessPolicy(OWNER, ORIGIN), writes_enabled=True, backup_gate=gate,
                     runtime_identity={"contract": CONTRACT, "nonce": marker["nonce"]})
    import uvicorn
    from starlette.responses import JSONResponse
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    local_origin = f"http://127.0.0.1:{port}"
    server = None

    async def proxy(scope, receive, send):
        if scope["type"] != "http":
            return await app(scope, receive, send)
        headers = dict(scope["headers"])
        if headers.get(b"host") != f"127.0.0.1:{port}".encode():
            return await JSONResponse({"code": "FIXTURE_HOST_REQUIRED"}, 403)(scope, receive, send)
        if scope["path"].startswith("/__rehearsal/"):
            if headers.get(b"x-rehearsal-nonce") != marker["nonce"].encode():
                return await JSONResponse({"code": "FIXTURE_NONCE_REQUIRED"}, 403)(scope, receive, send)
            action = scope["path"].removeprefix("/__rehearsal/")
            if scope["method"] == "POST" and action in {"fresh", "stale"}:
                result = publish_backup(stale=action == "stale")
            elif scope["method"] == "POST" and action == "fail-refresh-once":
                faults["fail_refresh_once"] = True
                result = {"fault_armed": True}
            elif scope["method"] == "POST" and action == "stop":
                server.should_exit = True
                result = {"stopping": True}
            elif scope["method"] == "GET" and action == "proof":
                with readonly(settings["db_path"]) as con:
                    names = ("trades", "decision_event", "platform_record_receipt", "platform_record_effect",
                             "platform_command_receipt", "platform_command_audit", "platform_command_effect")
                    counts = {name: con.execute('SELECT count(*) FROM "'+name+'"').fetchone()[0] for name in names}
                    integrity = con.execute("PRAGMA integrity_check").fetchone()[0]
                result = {"contract": CONTRACT, "nonce": marker["nonce"], "counts": counts,
                          "integrity": integrity, "faults": dict(faults), "backup": gate.status(),
                          "cloud_simulated": True, "production_activation": False,
                          "isolation_blocks_verified": blocked}
            else:
                return await JSONResponse({"code": "UNKNOWN_FIXTURE_ACTION"}, 404)(scope, receive, send)
            return await JSONResponse(result)(scope, receive, send)
        # Loopback-only proxy emulates the identity/origin mapping of Serve.
        # The real API still checks its complete authorization/confirmation rules.
        if scope["method"] not in ("GET", "HEAD") and headers.get(b"origin") != local_origin.encode():
            return await JSONResponse({"code": "FIXTURE_ORIGIN_REQUIRED"}, 403)(scope, receive, send)
        mapped = [(k, v) for k, v in scope["headers"] if k not in
                  (b"host", b"origin", b"tailscale-user-login")]
        mapped += [(b"host", ORIGIN[8:].encode()), (b"tailscale-user-login", OWNER.encode())]
        if b"origin" in headers:
            mapped.append((b"origin", ORIGIN.encode()))
        await app({**scope, "headers": mapped}, receive, send)

    server = uvicorn.Server(uvicorn.Config(proxy, log_level="warning", access_log=False))
    timer = threading.Timer(1800, lambda: setattr(server, "should_exit", True))
    timer.daemon = True
    timer.start()
    save_new(destination / "ready.json", {"url": local_origin, "nonce": marker["nonce"],
              "pid": os.getpid(), "contract": CONTRACT, "production_activation": False})
    try:
        server.run(sockets=[listener])
    finally:
        timer.cancel()
        listener.close()
        save_new(destination / "stopped.json", {"stopped_at": datetime.now(timezone.utc).isoformat()})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backup-manifest", type=Path)
    parser.add_argument("--destination", type=Path)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--serve-fixture", type=Path)
    args = parser.parse_args(argv)
    if args.serve_fixture:
        if args.backup_manifest or args.destination or args.apply:
            parser.error("Fixture serve cannot be combined with preparation")
        serve(args.serve_fixture)
    else:
        if not args.backup_manifest or not args.destination:
            parser.error("Explicit verified backup and NEW destination required")
        result = (prepare if args.apply else plan)(args.backup_manifest, args.destination)
        # Never print private source lists, account contents or fixture nonce.
        print(json.dumps({k: v for k, v in result.items() if k not in
                          {"nonce", "source_sha256"}}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Single-owner Windows main-PC setup. Default: plan; --wizard: guided apply.

No AI calls, DB creation/migration, secret copying, global client configuration or
automatic collection. Drive synchronization and old-PC retirement are user attestations.
"""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import socket
import sqlite3
import subprocess
import sys
import tomllib
import uuid

from host_config import ROOT, HostConfigurationError, validate

MANAGED = ("AGENTS.md", "README.md", ".codex/config.toml")
RECEIPT = Path("logs/installation/receipt.json")
PENDING = Path("logs/installation/pending.json")
# Exact published Phase107 template bytes may be adopted once. User edits are not accepted.
LEGACY_TEMPLATE_HASHES = {
    "README.md": {"e966c2df9d4cd9b21f97aa49a87b8aa8af588244fc8d43f52e2fc13c0e528857"},
}


def digest(data: bytes | None) -> str | None:
    return hashlib.sha256(data).hexdigest() if data is not None else None


def read_optional(path: Path) -> bytes | None:
    if path.is_symlink() or path.resolve() != path.absolute():
        raise RuntimeError(f"Refusing linked managed file: {path}")
    return path.read_bytes() if path.exists() else None


def atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with temp.open("xb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def json_bytes(value) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def paths(db: str, research: str, advisor: str, root: Path = ROOT) -> dict:
    db_path, research_root, advisor_root = [Path(p).expanduser().resolve() for p in (db, research, advisor)]
    root = root.resolve()
    if not db_path.is_file() or "chronos-fleet-db" not in {p.casefold() for p in db_path.parts}:
        raise RuntimeError("Existing chronos-fleet-db/chronos.db required; no empty DB is created")
    if db_path.name != "chronos.db" or not research_root.is_dir():
        raise RuntimeError("Select the real chronos.db and research folder")
    # Advisor is intentionally a sibling, never the repo, Drive or a broad parent.
    if advisor_root.parent != root.parent or advisor_root == root or advisor_root.name != "chronos-advisor":
        raise RuntimeError("Advisor must be the sibling chronos-advisor folder")
    for target in (advisor_root, advisor_root / ".codex"):
        if target.is_symlink() or (hasattr(target, "is_junction") and target.is_junction()):
            raise RuntimeError(f"Linked advisor directory is not supported: {target}")
    return validate({"schema_version": 1, "advisor_root": str(advisor_root),
                     "db_path": str(db_path), "research_root": str(research_root),
                     "writer_host": socket.gethostname(), "host_role": "PRIMARY"})


def inspect_sources(settings: dict) -> dict:
    db = Path(settings["db_path"])
    # mode=ro prevents a typo or disappearing mount from creating a database.
    with sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=10) as con:
        if con.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise RuntimeError("DB integrity check failed; use the recovery procedure")
        count = con.execute("SELECT count(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
        if not count:
            raise RuntimeError("Empty DB is not a main-PC migration source")
    secret_path = db.parent / "secrets.json"
    try:
        secrets = json.loads(secret_path.read_text(encoding="utf-8-sig"))
        key_present = isinstance(secrets, dict) and bool(str(secrets.get("FRED_API_KEY") or "").strip())
    except (OSError, ValueError):
        key_present = False
    if not key_present:
        raise RuntimeError("FRED_API_KEY missing/unreadable in Drive secrets.json; key values are never printed")
    research = Path(settings["research_root"])
    if not research.is_dir():
        raise RuntimeError("Research folder is unavailable")
    return {"db_quick_check": "ok", "fred_key_present": True,
            "fred_authentication_tested": False, "cloud_freshness_verified": False}


def render_advisor(root: Path, settings: dict) -> dict[str, bytes]:
    source = root / "config/chronos-advisor"
    rendered = {}
    for name in MANAGED[:2]:
        text = (source / name).read_text(encoding="utf-8")
        replacements = {r"D:\chronos-fleet-worktrees": str(root.parent / "chronos-fleet-worktrees"),
                        r"D:\chronos-advisor": settings["advisor_root"], r"D:\chronos-fleet": str(root)}
        text = re.sub("|".join(map(re.escape, replacements)), lambda match: replacements[match[0]], text)
        rendered[name] = text.encode("utf-8")
    # Keep tool policy in the existing versioned template, change paths only.
    text = (source / MANAGED[2]).read_text(encoding="utf-8")
    original = tomllib.loads(text)["mcp_servers"]["chronos"]
    lines = ["# Generated by Chronos setup. Model selection remains client-managed.",
             "[mcp_servers.chronos]"]
    server = {**original, "command": str(root / "venv/Scripts/python.exe"),
              "args": ["-X", "utf8", str(root / "chronos_mcp_server.py")], "cwd": str(root)}
    for key, value in server.items():
        if key != "env":
            lines.append(f"{key} = {json.dumps(value, ensure_ascii=False)}")
    lines += ["", "[mcp_servers.chronos.env]", 'CHRONOS_SCOPE_MODE = "dedicated_project"',
              'CHRONOS_FORCE_READ_ONLY = "1"']
    result = "\n".join(lines) + "\n"
    tomllib.loads(result)
    rendered[MANAGED[2]] = result.encode("utf-8")
    return rendered


def make_plan(root: Path, settings: dict) -> list[dict]:
    root = root.resolve()
    validate(settings)
    receipt_path = root / RECEIPT
    previous = json.loads(receipt_path.read_text(encoding="utf-8")) if receipt_path.exists() else {}
    desired = {Path(settings["advisor_root"]) / name: data
               for name, data in render_advisor(root, settings).items()}
    desired[root / "chronos.local.json"] = json_bytes(settings)  # activate the writer last
    plan = []
    for target, data in desired.items():
        before = read_optional(target)
        name = target.relative_to(Path(settings["advisor_root"])).as_posix() if target != root / "chronos.local.json" else ""
        pristine = ((root / "config/chronos-advisor" / name).read_text(encoding="utf-8")
                    if name else None)
        source_matches = before is not None and pristine is not None and before.decode("utf-8").replace("\r\n", "\n") == pristine.replace("\r\n", "\n")
        known = (previous.get("managed") or {}).get(str(target))
        legacy_matches = digest(before) in LEGACY_TEMPLATE_HASHES.get(name, set())
        if before is not None and before != data and not source_matches and not legacy_matches and known != digest(before):
            raise RuntimeError(f"User-modified/unmanaged file; not overwritten: {target}")
        plan.append({"path": str(target), "before": digest(before), "after": digest(data),
                     "data": data, "original": before, "changed": before != data})
    return plan


def recover_pending(root: Path) -> None:
    pending = root / PENDING
    if not pending.exists():
        return
    value = json.loads(pending.read_text(encoding="utf-8"))
    allowed = {root / "chronos.local.json", root / RECEIPT,
               *(root.parent / "chronos-advisor" / n for n in MANAGED)}
    entries = value["files"]
    # Verify every target before restoring anything, including unchanged files.
    for item in entries:
        target = Path(item["path"])
        if target not in allowed or digest(read_optional(target)) not in {item["before"], item["after"]}:
            raise RuntimeError("Interrupted setup has a manual file change; automatic recovery stopped")
        original = base64.b64decode(item["original"]) if item["original"] is not None else None
        if digest(original) != item["before"]:
            raise RuntimeError("Damaged setup backup")
    for item in reversed(entries):
        target = Path(item["path"])
        if digest(read_optional(target)) == item["before"]:
            continue
        if item["original"] is None:
            target.unlink()  # exact newly created managed file, never recursive
        else:
            atomic_write(target, base64.b64decode(item["original"]))
    pending.unlink()


def apply_files(root: Path, plan: list[dict], settings: dict, *, confirmed: bool) -> None:
    if not confirmed:
        raise RuntimeError("Confirm old PC stopped, backup available and Drive synced before main-PC setup")
    if (root / PENDING).exists():
        raise RuntimeError("Interrupted setup; run --recover before applying")
    for item in plan:
        if digest(read_optional(Path(item["path"]))) != item["before"]:
            raise RuntimeError("Files changed after planning; run setup again")
    receipt = {"schema_version": 1, "installed_at": datetime.now(timezone.utc).isoformat(),
               "writer_host": settings["writer_host"], "requirements_sha256": dependency_fingerprint(root),
               "managed": {i["path"]: i["after"] for i in plan}}
    receipt_before = read_optional(root / RECEIPT)
    receipt_after = json_bytes(receipt)
    plan = [*plan, {"path": str(root / RECEIPT), "before": digest(receipt_before),
                   "after": digest(receipt_after), "original": receipt_before,
                   "data": receipt_after, "changed": True}]
    journal = {"files": [{**{k: item[k] for k in ("path", "before", "after")},
                            "original": base64.b64encode(item["original"]).decode() if item["original"] is not None else None}
                           for item in plan]}
    atomic_write(root / PENDING, json_bytes(journal))
    try:
        atomic_write(root / "logs/installation/last-backup.json", json_bytes(journal))
        for item in plan:
            if item["changed"]:
                atomic_write(Path(item["path"]), item["data"])
    except BaseException:
        recover_pending(root)
        raise
    # Keep a recovery copy; no keys or investment documents are part of this journal.
    (root / PENDING).unlink()


def dependency_fingerprint(root: Path) -> str:
    return digest(b"\n".join((root / name).read_bytes() for name in
                             ("requirements.txt", "requirements-windows.txt")))


def environment_matches(root: Path, python: Path) -> bool:
    if not python.is_file():
        return False
    code = ("import sys,json,importlib.metadata as m; print(json.dumps({'version':list(sys.version_info[:2]),"
            "'prefix':sys.prefix,'bits':64 if sys.maxsize > 2**32 else 32,"
            "'packages':{d.metadata['Name'].lower().replace('_','-'):d.version for d in m.distributions()}}))")
    result = subprocess.run([str(python), "-c", code], cwd=root, capture_output=True, text=True, check=True)
    installed = json.loads(result.stdout)
    if installed["version"] != [3, 14] or installed["bits"] != 64 or Path(installed["prefix"]).resolve() != (root / "venv").resolve():
        raise RuntimeError("Existing venv is not this PC's Python 3.14 x64 environment; do not reuse/move an old venv")
    required = {}
    for name in ("requirements.txt", "requirements-windows.txt"):
        for line in (root / name).read_text(encoding="utf-8").splitlines():
            match = re.match(r"([A-Za-z0-9_.-]+)==([^;\s]+)", line.strip())
            if match:
                required[match[1].lower().replace("_", "-")] = match[2]
    return installed["version"] == [3, 14] and all(installed["packages"].get(k) == v for k, v in required.items())


def child_env(settings: dict, *, readonly: bool = True) -> dict:
    env = dict(os.environ)
    for name, field in (("CHRONOS_DB_PATH", "db_path"), ("CHRONOS_RESEARCH_ROOT", "research_root"),
                        ("CHRONOS_WRITER_HOST", "writer_host")):
        supplied = env.get(name, "").strip()
        expected = settings[field]
        if supplied and os.path.normcase(supplied) != os.path.normcase(expected):
            raise RuntimeError(f"Remove conflicting {name} before setup")
        env[name] = expected
    if env.get("CHRONOS_ALLOW_LOCAL_DB", "").lower() in {"1", "true", "yes", "on"}:
        raise RuntimeError("Local-dev DB override must be removed before main-PC setup")
    if readonly:
        env["CHRONOS_FORCE_READ_ONLY"] = "1"
    elif env.get("CHRONOS_FORCE_READ_ONLY", "").lower() in {"1", "true", "yes", "on"}:
        raise RuntimeError("Read-only environment override blocks main-PC use")
    env["PYTHONUTF8"] = "1"
    return env


def run(command: list[str], root: Path, *, env=None) -> None:
    subprocess.run(command, cwd=root, env=env, check=True)


def prepare_environment(root: Path) -> Path:
    if os.name != "nt" or platform.machine().upper() not in {"AMD64", "X86_64"}:
        raise RuntimeError("Installer supports Windows x64 only")
    if sys.version_info[:2] != (3, 14):
        raise RuntimeError("Install Python 3.14 x64 (reference: 3.14.3), then run setup again")
    if sys.maxsize <= 2**32:
        raise RuntimeError("Python x64 is required")
    python = root / "venv/Scripts/python.exe"
    if not python.exists():
        run([sys.executable, "-m", "venv", str(root / "venv")], root)
    if environment_matches(root, python):
        run([str(python), "-m", "pip", "check"], root)
        return python
    # Never copy a venv from the old PC. Stop before pip if this environment is in use.
    run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
         str(root / "setup_windows.ps1"), "-Mode", "CheckProcesses"], root)
    run([str(python), "-m", "pip", "install", "--disable-pip-version-check", "-r",
         str(root / "requirements-windows.txt")], root)
    run([str(python), "-m", "pip", "check"], root)
    return python


def verify_runtime(root: Path, python: Path, settings: dict) -> None:
    env = child_env(settings)
    run([str(python), "-X", "utf8", str(root / "migrate_db.py"), "--status"], root, env=env)
    run([str(python), "-X", "utf8", str(root / "check_chronos_mcp.py"), "--connection-only"], root, env=env)


def choose_paths(root: Path, db: str | None, research: str | None, interactive: bool) -> dict:
    local = root / "chronos.local.json"
    previous = validate(json.loads(local.read_text(encoding="utf-8"))) if local.exists() else {}
    if previous.get("schema_version", 0) >= 2:
        # The legacy installer preserves server authority, including READ_ONLY.
        for supplied, field in ((db, "db_path"), (research, "research_root")):
            if supplied and Path(supplied).expanduser().resolve() != Path(previous[field]).resolve():
                raise RuntimeError("Server paths require an explicit reviewed transfer; settings were preserved")
        return previous
    if not db:
        candidates = [Path(f"{drive}:/{name}/chronos-fleet-db/chronos.db")
                      for drive in "GHI" for name in ("내 드라이브", "My Drive")]
        found = list(dict.fromkeys(str(p.resolve()) for p in candidates if p.is_file()))
        db = previous.get("db_path") or (found[0] if len(found) == 1 else None)
    if not db and interactive:
        db = input("공용 chronos.db 전체 경로: ").strip().strip('"')
    if not db:
        raise RuntimeError("Specify --db: no unique Drive DB found")
    research = research or previous.get("research_root") or str(Path(db).parent.parent / "시장 상황 분석")
    if interactive:
        print(f"DB: {db}\n자료: {research}")
        if input("이 경로가 맞습니까? [y/N]: ").strip().lower() != "y":
            raise RuntimeError("Cancelled; rerun with --db and --research")
    return paths(db, research, str(root.parent / "chronos-advisor"), root)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--wizard", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--recover", action="store_true")
    parser.add_argument("--db")
    parser.add_argument("--research")
    parser.add_argument("--confirm-main-pc-transfer", action="store_true")
    parser.add_argument("--schedule", action="store_true", help="Explicitly register/enable automatic collection")
    args = parser.parse_args()
    root = ROOT
    try:
        if args.recover:
            from collect_runtime import _file_lock
            with _file_lock(root / "logs/installation/setup.lock", wait=False):
                recover_pending(root)
            print("Managed-file recovery completed. Environment/scheduler/DB were not rolled back.")
            return 0
        if (root / PENDING).exists():
            raise RuntimeError("Interrupted setup; run setup_chronos.py --recover first")
        settings = choose_paths(root, args.db, args.research, args.wizard)
        source_status = inspect_sources(settings)
        child_env(settings, readonly=False)
        plan = make_plan(root, settings)
        print(json.dumps({"mode": "main-PC migration", "settings": settings,
                          "sources": source_status,
                          "files": [{k: i[k] for k in ("path", "changed")} for i in plan]}, ensure_ascii=False, indent=2))
        if args.check:
            if any(i["changed"] for i in plan):
                raise RuntimeError("Installed files differ from desired main-PC setup; review/apply first")
            verify_runtime(root, root / "venv/Scripts/python.exe", settings)
            if not environment_matches(root, root / "venv/Scripts/python.exe"):
                raise RuntimeError("Installed dependency versions differ; run setup again")
            print("Local connection checked. Client trust/cloud freshness/scheduler require separate confirmation.")
            return 0
        if not (args.apply or args.wizard):
            print("PLAN ONLY. No files, environment, DB or scheduler changed.")
            return 0
        confirmed = args.confirm_main_pc_transfer
        if args.wizard:
            print("기존 PC의 앱/수집 종료·예약 수집 중지, DB 백업 확보, Drive 동기화를 확인하세요.")
            print("이 PC를 유일한 주 PC로 설정하고 패키지 다운로드/상담 폴더 생성을 진행합니다.")
            confirmed = input("모두 확인했으면 MAIN 입력: ").strip() == "MAIN"
        if not confirmed:
            raise RuntimeError("Main-PC transfer not confirmed; nothing applied")
        from collect_runtime import _file_lock
        with _file_lock(root / "logs/installation/setup.lock", wait=False):
            if (root / PENDING).exists():
                raise RuntimeError("Interrupted setup; run --recover first")
            python = prepare_environment(root)
            verify_runtime(root, python, settings)
            apply_files(root, plan, settings, confirmed=True)
        schedule = args.schedule
        if args.wizard:
            schedule = input("09시·15시·로그온 자동 수집을 등록/활성화할까요? [y/N]: ").strip().lower() == "y"
        if schedule:
            run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                 str(root / "setup_windows.ps1"), "-Mode", "RegisterSchedule"], root)
        print(f"설치 완료. 본체: {root / 'START_CHRONOS.cmd'}\n상담: {settings['advisor_root']}")
        print("Codex에서 상담 폴더를 열고 프로젝트 신뢰/MCP 연결을 확인하세요. AI 전송은 하지 않았습니다.")
        print("자동 수집: " + ("등록 요청 성공" if schedule else "미등록 — SETUP_CHRONOS.cmd에서 다시 선택 가능"))
        return 0
    except (RuntimeError, OSError, ValueError, subprocess.CalledProcessError, sqlite3.Error) as exc:
        print(f"SETUP INCOMPLETE: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

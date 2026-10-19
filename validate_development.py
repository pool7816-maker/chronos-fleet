"""Scoped development checks and source/environment-bound local receipts.

No app/DB imports, collection, deployment or network. Full validation keeps the
AGENTS compile + non-live pytest contract. A receipt is diagnostic evidence,
never a credential for financial writes or production activation.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
from importlib import metadata
import json
import os
from pathlib import Path
import platform
import py_compile
import re
import subprocess
import sys
import tempfile
import time
import uuid
from development_safety import PROFILE, IsolationError, preflight

ROOT = Path(__file__).resolve().parent
CONTRACT = "chronos.development_validation.v2"
SOURCE_TEXT = {".py", ".md", ".toml", ".txt", ".ini", ".json", ".yml", ".yaml", ".ps1", ".cmd", ".bat",
               ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".css", ".html", ".svg", ".webmanifest"}


class ValidationEnvironmentError(RuntimeError):
    pass


def dependency_preflight(root: Path) -> dict:
    requirements = root / "requirements.txt"
    missing, mismatched = [], []
    for raw in requirements.read_text(encoding="utf-8-sig").splitlines() if requirements.exists() else []:
        value = raw.split("#", 1)[0].strip()
        if not value:
            continue
        if not re.fullmatch(r"[A-Za-z0-9_.-]+==[^\s;]+", value):
            raise ValidationEnvironmentError("UNSUPPORTED_REQUIREMENT: review the dependency preflight parser")
        name, expected = value.split("==", 1)
        try:
            actual = metadata.version(name)
        except metadata.PackageNotFoundError:
            missing.append(name)
            continue
        if actual != expected:
            mismatched.append(name)
    if missing or mismatched:
        raise ValidationEnvironmentError(f"DEPENDENCIES: missing={missing}; version_mismatch={mismatched}")
    return {"requirements_present": requirements.exists(), "pinned_dependencies_match": True}


def digest(value) -> str:
    data = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def workspace_snapshot(root: Path) -> dict:
    root = root.resolve(strict=True)
    result = subprocess.run(
        ["git", "-c", f"safe.directory={root.as_posix()}", "-C", str(root),
         "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        check=True, capture_output=True,
    )
    files = {}
    for name in sorted(set(os.fsdecode(raw) for raw in result.stdout.split(b"\0") if raw)):
        path = root / name
        if path.is_symlink() or (path.exists() and root not in path.resolve().parents):
            raise RuntimeError(f"Validation source escapes workspace: {name}")
        if path.is_file():
            data = path.read_bytes()
            # Git autocrlf changes checkout bytes without changing Python/text
            # source. Match the existing runtime's LF source identity; binary
            # assets and private installation settings stay byte-exact.
            if path.suffix.lower() in SOURCE_TEXT:
                data = data.replace(b"\r\n", b"\n")
            files[name] = hashlib.sha256(data).hexdigest()
        # Deleted tracked files are absent source, both before and after the
        # deletion is committed. Keeping a None entry would falsely invalidate
        # an unchanged validated tree on commit.
    # Ignored installation settings can change runtime authority without a Git
    # change. Bind their bytes without copying their contents into a receipt.
    private_hashes = {}
    for name in ("chronos.local.json", "chronos.server.local.json"):
        private = root / name
        if private.is_symlink() or (private.exists() and root not in private.resolve().parents):
            raise RuntimeError("Linked installation configuration")
        private_hashes[name] = hashlib.sha256(private.read_bytes()).hexdigest() if private.exists() else None
    body = {"files": files, "source_text_normalization": "CRLF_TO_LF",
            "installation_settings_sha256": private_hashes["chronos.local.json"],
            "server_settings_sha256": private_hashes["chronos.server.local.json"]}
    return {**body, "sha256": digest(body)}


def environment_snapshot() -> dict:
    packages = {}
    for dist in metadata.distributions():
        name = re.sub(r"[-_.]+", "-", dist.metadata["Name"]).lower()
        if name in packages:
            raise RuntimeError("Duplicate Python distribution")
        packages[name] = dist.version
    flags = {k: v for k, v in os.environ.items()
             if k.startswith(("CHRONOS_", "PYTHON", "PYTEST_")) or k in {"TZ", "CI"}}
    body = {"python": platform.python_version(), "implementation": platform.python_implementation(),
            "platform": sys.platform, "os_version": platform.version(), "machine": platform.machine(),
            "local_calendar_date": datetime.now().date().isoformat(), "executable": sys.executable,
            "packages": dict(sorted(packages.items())), "process_flags_sha256": digest(flags)}
    return {**body, "sha256": digest(body)}


def selectors(value: list[str], root: Path) -> list[str]:
    for node in value:
        name, *_ = node.split("::")
        path = root / name
        if (not name.startswith("tests/") or not name.endswith(".py") or "\\" in name
                or any(p in {".", ".."} for p in Path(name).parts)
                or not path.is_file() or root.resolve() not in path.resolve().parents
                or any(character in node for character in ("\n", "\r", "\0"))):
            raise ValueError(f"Expected a test file/node under tests/: {node}")
    return list(value)


def compile_all(root: Path, files: dict, output: Path) -> dict:
    compiled = 0
    errors = []
    output.mkdir()
    for name, sha in files.items():
        if sha is not None and name.endswith(".py"):
            try:
                py_compile.compile(str(root / name), cfile=str(output / f"{compiled}.pyc"), doraise=True)
                compiled += 1
            except py_compile.PyCompileError as exc:
                errors.append({"file": name, "error": str(exc)})
    return {"passed": not errors, "files": compiled, "errors": errors}


def _run_pytest(root: Path, command: list[str], log: Path) -> dict:
    preflight(root)
    environment = dict(os.environ)
    # Personal failure-cache/selection flags must not narrow a purported full
    # run. Project pytest configuration and installed plugins remain bound.
    environment.pop("PYTEST_ADDOPTS", None)
    # Research-only DB guards also use tempfile.gettempdir(). Keep that root
    # consistent with pytest's private basetemp, only in the child process.
    private_temp = Path(command[command.index("--basetemp") + 1]).parent
    private_temp.mkdir(exist_ok=True)
    environment["TMP"] = environment["TEMP"] = str(private_temp)
    with log.open("x", encoding="utf-8") as stream:
        process = subprocess.run(command, cwd=root, env=environment, stdout=stream, stderr=subprocess.STDOUT)
    tail = log.read_text(encoding="utf-8", errors="replace")[-16000:]
    counts = {kind: int(count) for count, kind in re.findall(
        r"(\d+) (passed|failed|deselected|skipped|errors?|xfailed|xpassed)\b", tail)}
    return {"exit_code": process.returncode, "counts": counts,
            "log_sha256": hashlib.sha256(log.read_bytes()).hexdigest()}


def write_receipt(path: Path, value: dict) -> None:
    staging = path.with_suffix(".tmp")
    with staging.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(staging, path)


def run_validation(root: Path, scope: str, tests: list[str] | None = None) -> tuple[dict, Path]:
    root = root.resolve(strict=True)
    tests = selectors(tests or [], root)
    if scope not in {"focused", "full"} or (scope == "full" and tests) or (scope == "focused" and not tests):
        raise ValueError("full takes no selectors; focused requires test selectors")
    isolation = preflight(root)
    dependencies = dependency_preflight(root)
    before = workspace_snapshot(root)
    environment = environment_snapshot()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
    output = root / "logs" / "validation" / stamp
    output.mkdir(parents=True)
    started = time.monotonic()
    # OS temp keeps research guards outside the checkout and avoids pytest's
    # shared stale/permission-limited pytest-of-user directory. Preserve on failure.
    private_temp = Path(tempfile.mkdtemp(prefix="chronos-validation-")).resolve()
    if private_temp.is_relative_to(root):
        raise ValueError("System temporary directory must be outside the checkout")
    compilation = compile_all(root, before["files"], output / "compiled") if scope == "full" else None
    command = [sys.executable, "-B", "-X", "utf8", "-m", "pytest", "-m", "not live_api",
               "-o", "addopts=-ra", "-q", "--maxfail=1", "--durations=10",
               "--basetemp", str(private_temp / "pytest"), *tests]
    result = _run_pytest(root, command, output / "pytest.log") if compilation is None or compilation["passed"] else None
    after = workspace_snapshot(root)
    environment_after = environment_snapshot()
    stable = before == after and environment == environment_after
    receipt = {"contract": CONTRACT, "scope": scope, "finished_at": datetime.now(timezone.utc).isoformat(),
               "workspace": before, "environment": environment, "isolation": isolation, "selectors": tests,
               "dependency_preflight": dependencies,
               "compile": compilation, "pytest": result, "command": command,
               "excluded_marker": "live_api", "stable_source_and_environment": stable,
               "passed": bool(stable and result and result["exit_code"] == 0
                              and (compilation is None or compilation["passed"])),
               "elapsed_seconds": round(time.monotonic() - started, 3)}
    if not stable:
        receipt["changed_files"] = sorted(name for name in before["files"].keys() | after["files"].keys()
                                          if before["files"].get(name) != after["files"].get(name))
    path = output / "receipt.json"
    write_receipt(path, receipt)
    return receipt, path


def check_receipt(path: Path, root: Path = ROOT) -> dict:
    receipt = json.loads(path.read_text(encoding="utf-8"))
    compilation, result = receipt.get("compile") or {}, receipt.get("pytest") or {}
    try:
        isolation_matches = receipt.get("isolation") == preflight(root)
    except IsolationError:
        isolation_matches = False
    valid = (receipt.get("contract") == CONTRACT and receipt.get("scope") == "full"
             and receipt.get("passed") is True and receipt.get("stable_source_and_environment") is True
             and compilation.get("passed") is True
             and result.get("exit_code") == 0
             and receipt.get("excluded_marker") == "live_api"
             and receipt.get("isolation") == {"profile": PROFILE, "installed_profile": False,
                                               "ambient_chronos_environment": False}
             and (receipt.get("dependency_preflight") or {}).get("pinned_dependencies_match") is True
             and receipt.get("selectors") == [])
    current, environment = workspace_snapshot(root), environment_snapshot()
    recorded_workspace = receipt.get("workspace") or {}
    source_same = all(recorded_workspace.get(key) == current.get(key)
                      for key in ("files", "source_text_normalization"))
    installation_same = all(recorded_workspace.get(key) == current.get(key)
                            for key in ("installation_settings_sha256", "server_settings_sha256"))
    environment_same = receipt.get("environment") == environment
    log = path.parent / "pytest.log"
    log_intact = log.is_file() and hashlib.sha256(log.read_bytes()).hexdigest() == result.get("log_sha256")
    source_valid = bool(valid and source_same and environment_same and log_intact)
    return {"valid_full_receipt": bool(source_valid and installation_same and isolation_matches),
            "valid_source_receipt": source_valid,
            "source_matches": source_same, "environment_matches": environment_same,
            "installation_settings_match": installation_same,
            "test_log_matches": log_intact,
            "isolation_matches": isolation_matches,
            "new_tests_executed": False}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--run", choices=("focused", "full"))
    mode.add_argument("--check-receipt", type=Path)
    mode.add_argument("--preflight", action="store_true")
    parser.add_argument("tests", nargs="*")
    args = parser.parse_args(argv)
    if args.preflight:
        if args.tests:
            parser.error("preflight takes no tests")
        print(json.dumps({"ready": True, **preflight(ROOT), **dependency_preflight(ROOT)}, ensure_ascii=False))
        return 0
    if args.check_receipt:
        if args.tests:
            parser.error("receipt check takes no tests")
        result = check_receipt(args.check_receipt)
        print(json.dumps(result, ensure_ascii=False))
        return 0 if result["valid_full_receipt"] else 1
    receipt, path = run_validation(ROOT, args.run, args.tests)
    print(json.dumps({"passed": receipt["passed"], "scope": receipt["scope"],
                      "compile_files": (receipt["compile"] or {}).get("files"),
                      "pytest": receipt["pytest"], "elapsed_seconds": receipt["elapsed_seconds"],
                      "receipt": str(path)}, ensure_ascii=False))
    return 0 if receipt["passed"] else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except IsolationError as exc:
        print(json.dumps({"ready": False, "category": "ISOLATION", "reason": str(exc)}, ensure_ascii=False))
        raise SystemExit(2)
    except ValidationEnvironmentError as exc:
        print(json.dumps({"ready": False, "category": "DEPENDENCY", "reason": str(exc)}, ensure_ascii=False))
        raise SystemExit(2)

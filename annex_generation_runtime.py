"""Frozen operating generation selection. External manifest+pin, whole readonly replay."""
from __future__ import annotations

import ast
from datetime import datetime, timezone
import hashlib
from importlib import metadata
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import subprocess
import sys
import sysconfig
import tempfile
import time

import annex_generation_history as history
from research_observations import ResearchError, digest, encode, keys, read_json

CONTRACT = "chronos.annex_generation_runtime.v1"
REPORT = "chronos.annex_generation_archived_audit.v1"
MAX_SOURCE_BYTES = 4_000_000
MAX_MANIFEST_BYTES = 65536
MAX_OUTPUT_BYTES = 16384
_MODULE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*")
_HASH = re.compile(r"[0-9a-f]{64}")
SEEDS = ("annex_history", "annex_sources", "annex_archived_runner",
         "annex_generation_history", "annex_generation_writer", "annex_generation_runner")


def runtime_identity():
    packages = {}
    for dist in metadata.distributions():
        name = re.sub(r"[-_.]+", "-", dist.metadata["Name"]).lower()
        if name in packages:
            raise ResearchError("ANNEX_RUNTIME_DUPLICATE_PACKAGE")
        packages[name] = dist.version
    return {"python": platform.python_version(), "implementation": platform.python_implementation(),
            "platform": sys.platform, "machine": platform.machine(), "packages": dict(sorted(packages.items()))}


def _code(path):
    return path.read_text(encoding="utf-8").replace("\r\n", "\n").encode("utf-8")


def _locate(root, module):
    if not _MODULE.fullmatch(module):
        return None
    parts = module.split(".")
    for path in (root.joinpath(*parts).with_suffix(".py"), root.joinpath(*parts, "__init__.py")):
        if path.is_file():
            if root not in path.resolve().parents or path.is_symlink():
                raise ResearchError("ANNEX_RUNTIME_SOURCE_PATH")
            return path
    return None


def source_closure(root):
    """Static local imports plus package initializers; loaded origins are checked separately."""
    root = Path(root).resolve(strict=True)
    todo, found = list(SEEDS), {}
    while todo:
        module = todo.pop()
        if module in found:
            continue
        path = _locate(root, module)
        if path is None:
            continue
        found[module] = path
        for i in range(1, len(module.split("."))):
            parent = ".".join(module.split(".")[:i])
            if _locate(root, parent):
                todo.append(parent)
        package = module if path.name == "__init__.py" else module.rpartition(".")[0]
        for node in ast.walk(ast.parse(_code(path).decode("utf-8-sig"))):
            if isinstance(node, ast.Import):
                todo.extend(a.name for a in node.names)
            elif isinstance(node, ast.ImportFrom):
                base = node.module or ""
                if node.level:
                    prefix = package.split(".")
                    if node.level > len(prefix):
                        raise ResearchError("ANNEX_RUNTIME_RELATIVE_IMPORT")
                    base = ".".join(prefix[:len(prefix)-node.level+1] + ([base] if base else []))
                if base:
                    todo.append(base)
                    todo.extend(base+"."+a.name for a in node.names if a.name != "*")
    if not set(SEEDS) <= set(found) or len(found) > 128:
        raise ResearchError("ANNEX_RUNTIME_CLOSURE")
    result = {p.relative_to(root).as_posix(): _code(p) for p in found.values()}
    if sum(map(len, result.values())) > MAX_SOURCE_BYTES:
        raise ResearchError("ANNEX_RUNTIME_SOURCE_SIZE")
    return dict(sorted(result.items()))


def manifest(generation=None):
    """Proposal only; descriptor and code are captured at one verified boundary."""
    generation=generation or history.descriptor()
    history._identity(generation)
    code=source_closure(Path(__file__).resolve().parent)
    body={"contract":CONTRACT,"engine":"ANNEX_OPERATING_GENERATION","entry":"annex_generation_history.audit",
          "files":{name:hashlib.sha256(data).hexdigest() for name,data in code.items()},
          "generation":generation,"runtime":runtime_identity(),"scope":"READ_ONLY_ARCHIVE_REPLAY",
          "production_connected":False,"execution_authority":False,"package_binary_integrity_certified":False}
    history._identity(generation)
    return {"payload":body,"sha256":digest(body)},code


def _relative(name):
    if not isinstance(name, str):
        raise ResearchError("ANNEX_RUNTIME_FILENAME")
    path = PurePosixPath(name)
    if path.is_absolute() or path.suffix != ".py" or "\\" in name or ":" in name or any(p in ("", ".", "..") for p in path.parts) or path.as_posix() != name:
        raise ResearchError("ANNEX_RUNTIME_FILENAME")
    return path


def verify_bundle(root, expected_sha):
    original=Path(root)
    if any(p.is_symlink() or p.is_junction() for p in (original,*original.parents)):
        raise ResearchError("ANNEX_RUNTIME_SOURCE_PATH")
    root = original.resolve(strict=True)
    if not isinstance(expected_sha, str) or not _HASH.fullmatch(expected_sha):
        raise ResearchError("ANNEX_RUNTIME_EXTERNAL_MANIFEST_REQUIRED")
    path = root/"manifest.json"
    with path.open("rb") as stream:
        data = stream.read(MAX_MANIFEST_BYTES+1)
    if len(data) > MAX_MANIFEST_BYTES:
        raise ResearchError("ANNEX_RUNTIME_MANIFEST_SIZE")
    pack = read_json(data)
    keys(pack, ("payload", "sha256"))
    body = pack["payload"]
    keys(body, ("contract", "engine", "entry", "files", "generation", "runtime", "scope",
                "production_connected", "execution_authority", "package_binary_integrity_certified"))
    if (pack["sha256"] != expected_sha or digest(body) != expected_sha or body["contract"] != CONTRACT
            or body["engine"] != "ANNEX_OPERATING_GENERATION" or body["entry"] != "annex_generation_history.audit"
            or body["scope"] != "READ_ONLY_ARCHIVE_REPLAY"
            or any(body[k] is not False for k in ("production_connected", "execution_authority", "package_binary_integrity_certified"))
            or body["runtime"] != runtime_identity()):
        raise ResearchError("ANNEX_RUNTIME_MANIFEST_OR_ENVIRONMENT")
    if not isinstance(body["files"], dict) or not 5 <= len(body["files"]) <= 128:
        raise ResearchError("ANNEX_RUNTIME_FILES")
    total = 0
    for name, sha in body["files"].items():
        target = root.joinpath(*_relative(name).parts)
        if target.is_symlink() or root not in target.resolve(strict=True).parents:
            raise ResearchError("ANNEX_RUNTIME_SOURCE_PATH")
        total += target.stat().st_size
        if total > MAX_SOURCE_BYTES or not isinstance(sha, str) or not _HASH.fullmatch(sha) or hashlib.sha256(_code(target)).hexdigest() != sha:
            raise ResearchError("ANNEX_RUNTIME_CODE_CHANGED")
    actual = set()
    for item in root.rglob("*"):
        if item.is_symlink() or item.is_junction():
            raise ResearchError("ANNEX_RUNTIME_SOURCE_PATH")
        if item.is_file():
            actual.add(item.relative_to(root).as_posix())
    if actual != set(body["files"]) | {"manifest.json"}:
        raise ResearchError("ANNEX_RUNTIME_EXTRA_FILES")
    if set(source_closure(root)) != set(body["files"]):
        raise ResearchError("ANNEX_RUNTIME_CLOSURE")
    g=body["generation"]
    keys(g,("payload","sha256"))
    gp=g["payload"]
    keys(gp,("contract","calculation_generation","storage_code","initialization","scope","production_connected","execution_authority"))
    if (digest(gp)!=g["sha256"] or gp["contract"]!=history.CONTRACT
        or gp["initialization"]!="UNKNOWN_NOT_V1_STATE_COPY" or gp["scope"]!="SHADOW_HISTORY_ONLY"
        or gp["production_connected"] is not False or gp["execution_authority"] is not False
        or set(gp["storage_code"])!=set(history.FILES)):
        raise ResearchError("AGOP_RUNTIME_GENERATION_CONTRACT")
    for name,sha in gp["storage_code"].items():
        if name not in body["files"] or digest(_code(root/name).decode("utf-8"))!=sha:
            raise ResearchError("AGOP_RUNTIME_GENERATION_FILES")
    base=gp["calculation_generation"]
    if digest(base["payload"])!=base["sha256"] or base["payload"].get("contract")!="chronos.annex_generation.v2":
        raise ResearchError("AGOP_RUNTIME_CALCULATOR_CONTRACT")
    for name,sha in base["payload"]["producer"].items():
        if name not in body["files"] or digest(_code(root/name).decode("utf-8"))!=sha:
            raise ResearchError("AGOP_RUNTIME_CALCULATOR_FILES")
    return pack


def create_temporary_bundle(destination,generation=None):
    """Only a fresh OS-temp code capsule. Never copies DB, credentials or private JSON."""
    destination = Path(destination).resolve()
    temporary = Path(tempfile.gettempdir()).resolve()
    if temporary not in destination.parents or "chronos-fleet-db" in {p.casefold() for p in destination.parts}:
        raise ResearchError("ANNEX_RUNTIME_TEMP_ONLY")
    pack, code = manifest(generation)
    destination.mkdir()  # Existing capsules are never overwritten.
    for name, data in code.items():
        target = destination.joinpath(*_relative(name).parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(data)
    with (destination/"manifest.json").open("xb") as stream:
        stream.write(encode(pack))
    verify_bundle(destination, pack["sha256"])
    return pack


def audit_bundle(bundle, expected_sha, database, pin, *, timeout_seconds=2.0):
    """Explicit trusted manifest and external history pin; separate fresh read-only process."""
    if type(timeout_seconds) not in (int, float) or not .05 <= timeout_seconds <= 30:
        raise ResearchError("ANNEX_RUNTIME_TIME_BUDGET")
    keys(pin, ("sequence", "sha256"))
    if type(pin["sequence"]) is not int or not 1 <= pin["sequence"] <= 100000 or not isinstance(pin["sha256"], str) or not _HASH.fullmatch(pin["sha256"]):
        raise ResearchError("ANNEX_RUNTIME_HISTORY_PIN_REQUIRED")
    started = time.monotonic()
    bundle = Path(bundle).resolve(strict=True)
    path = Path(database).resolve(strict=True)
    if not path.is_file():
        raise ResearchError("ANNEX_RUNTIME_DATABASE_FILE")
    verified = verify_bundle(bundle, expected_sha)
    remaining = timeout_seconds-(time.monotonic()-started)
    if remaining <= 0:
        raise ResearchError("ANNEX_RUNTIME_TIME_BUDGET")
    runner = bundle/"annex_generation_runner.py"
    site_paths = sorted(set(sysconfig.get_paths()[k] for k in ("purelib", "platlib")))
    request = {"bundle": str(bundle), "manifest": verified, "database": str(path), "pin": pin,
               "site_paths": site_paths, "timeout_seconds": remaining}
    env = {k: v for k, v in os.environ.items() if k.upper() in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PATH")}
    env.update(PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
    try:
        with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
            result = subprocess.run([sys.executable, "-I", "-S", "-B", str(runner)],
                                    input=encode(request), stdout=out, stderr=err, env=env,
                                    timeout=remaining, check=False)
            out.seek(0)
            data = out.read(MAX_OUTPUT_BYTES+1)
    except subprocess.TimeoutExpired:
        raise ResearchError("ANNEX_RUNTIME_TIME_BUDGET") from None
    if len(data) > MAX_OUTPUT_BYTES:
        raise ResearchError("ANNEX_RUNTIME_OUTPUT_SIZE")
    report = read_json(data)
    if result.returncode or report.get("status") != "VERIFIED_ARCHIVED_GENERATION":
        error = report.get("error_code", "")
        raise ResearchError(error if isinstance(error, str) and re.fullmatch(r"[A-Z][A-Z0-9_]{1,99}", error) else "ANNEX_RUNTIME_CHILD_UNAVAILABLE")
    verify_bundle(bundle, expected_sha)
    payload = report["payload"]
    if (payload.get("contract") != REPORT or payload.get("scope") != "ARCHIVED_HISTORY_REPLAY_ONLY"
            or payload.get("db_writes") is not False or payload.get("package_binary_integrity_certified") is not False
            or report["sha256"] != digest(payload) or payload["manifest_sha256"] != expected_sha
            or payload["generation_sha256"] != verified["payload"]["generation"]["sha256"]
            or payload["trusted_history_pin"] != pin or payload["production_connected"] is not False
            or payload["execution_authority"] is not False):
        raise ResearchError("ANNEX_RUNTIME_REPORT_MISMATCH")
    if time.monotonic()-started > timeout_seconds:
        raise ResearchError("ANNEX_RUNTIME_TIME_BUDGET")
    return report

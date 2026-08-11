"""Fail-visible launcher for scheduled Chronos collection runs.

This module intentionally depends on the Python standard library only.  It records
the attempt before importing/running ``collect_all.py`` so dependency/import
failures cannot be hidden behind the previous successful DB ledger row.
"""

from __future__ import annotations

from collections import deque
from datetime import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid
from typing import Callable, Sequence


ROOT = Path(__file__).resolve().parent
DEFAULT_STATUS_PATH = ROOT / "logs" / "collect_runtime_status.json"
SCHEMA_VERSION = "chronos.collect_runtime.v1"


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _source_from_args(args: Sequence[str]) -> str:
    for index, value in enumerate(args):
        if value == "--source" and index + 1 < len(args):
            return str(args[index + 1])
    return "cli_manual"


def write_runtime_status(payload: dict, path: Path = DEFAULT_STATUS_PATH) -> None:
    """Atomically replace the single latest-attempt status document."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with temp.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, path)


def read_runtime_status(path: Path = DEFAULT_STATUS_PATH) -> dict | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    if not isinstance(value, dict):
        raise ValueError("collection runtime status must be a JSON object")
    return value


def run_collection(
    args: Sequence[str],
    *,
    status_path: Path = DEFAULT_STATUS_PATH,
    popen_factory: Callable[..., subprocess.Popen] = subprocess.Popen,
) -> int:
    attempt_id = f"runtime_{uuid.uuid4().hex}"
    started_at = _now_iso()
    source = _source_from_args(args)
    command = [
        sys.executable,
        "-X",
        "utf8",
        str(ROOT / "collect_all.py"),
        *map(str, args),
    ]
    base = {
        "schema_version": SCHEMA_VERSION,
        "attempt_id": attempt_id,
        "source": source,
        "started_at": started_at,
        "finished_at": None,
        "status": "running",
        "exit_code": None,
        "interpreter": sys.executable,
        "command": command[1:],
        "error_summary": None,
    }
    write_runtime_status(base, status_path)

    tail: deque[str] = deque(maxlen=40)
    try:
        process = popen_factory(
            command,
            cwd=str(ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        if process.stdout is None:
            raise RuntimeError("collection child stdout pipe was not created")
        for line in process.stdout:
            print(line, end="", flush=True)
            stripped = line.rstrip()
            if stripped:
                tail.append(stripped)
        return_code = int(process.wait())
        final = {
            **base,
            "finished_at": _now_iso(),
            "status": "ok" if return_code == 0 else "failed",
            "exit_code": return_code,
            "error_summary": (
                None if return_code == 0 else "\n".join(list(tail)[-12:])[-4000:]
            ),
        }
        write_runtime_status(final, status_path)
        return return_code
    except BaseException as exc:
        final = {
            **base,
            "finished_at": _now_iso(),
            "status": "failed",
            "exit_code": 1,
            "error_summary": f"{type(exc).__name__}: {exc}"[-4000:],
        }
        try:
            write_runtime_status(final, status_path)
        finally:
            if isinstance(exc, KeyboardInterrupt):
                raise
        print(f"collection launcher failed: {final['error_summary']}", file=sys.stderr)
        return 1


def main(argv: Sequence[str] | None = None) -> int:
    return run_collection(list(sys.argv[1:] if argv is None else argv))


if __name__ == "__main__":
    raise SystemExit(main())

"""Fail-visible launcher for scheduled Chronos collection runs.

This module intentionally depends on the Python standard library only.  It records
the attempt before importing/running ``collect_all.py`` so dependency/import
failures cannot be hidden behind the previous successful DB ledger row.
"""

from __future__ import annotations

from collections import deque
from contextlib import contextmanager
from datetime import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid
from typing import Any, Callable, Sequence
from secret_redaction import redact_secrets


ROOT = Path(__file__).resolve().parent
DEFAULT_STATUS_PATH = ROOT / "logs" / "collect_runtime_status.json"
SCHEMA_VERSION = "chronos.collect_runtime.v1"


class _RuntimeBusy(RuntimeError):
    pass


@contextmanager
def _file_lock(path: Path, *, wait: bool = True):
    """OS releases the advisory lock on exit/crash; never unlink a lock file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as handle:
        if os.name == "nt":
            import msvcrt
            handle.seek(0, os.SEEK_END)
            if handle.tell() == 0:
                handle.write(b"0")
                handle.flush()
            handle.seek(0)
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK if wait else msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                if not wait and exc.errno in {13, 11, 36}:
                    raise _RuntimeBusy("collection launcher already running") from exc
                raise
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
            except BlockingIOError as exc:
                raise _RuntimeBusy("collection launcher already running") from exc
            try:
                yield
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)


def _status_lock(path: Path):
    return _file_lock(path.with_name(path.name + ".write.lock"))


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _source_from_args(args: Sequence[str]) -> str:
    for index, value in enumerate(args):
        if value == "--source" and index + 1 < len(args):
            return str(args[index + 1])
    return "cli_manual"


def write_runtime_status(payload: dict, path: Path = DEFAULT_STATUS_PATH) -> None:
    """Atomically replace the single latest-attempt status document."""
    with _status_lock(path):
        _write_runtime_status(payload, path)


def _write_runtime_status(payload: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    with temp.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, path)


def _replace_owned_status(attempt_id: str, payload: dict | None, path: Path) -> None:
    """Compare and replace under the same short lock used by UI writers."""
    with _status_lock(path):
        current = read_runtime_status(path) or {}
        if current.get("attempt_id") != attempt_id:
            return
        if payload is None:
            path.unlink(missing_ok=True)
        else:
            _write_runtime_status(payload, path)


def read_runtime_status(path: Path = DEFAULT_STATUS_PATH) -> dict | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    if not isinstance(value, dict):
        raise ValueError("collection runtime status must be a JSON object")
    return value


def _safe_error_summary(exc: BaseException) -> str:
    text = f"{type(exc).__name__}: {exc}"
    return redact_secrets(text)[-4000:]


def run_in_process_collection(
    *,
    source: str,
    runner: Callable[[], Any],
    status_path: Path = DEFAULT_STATUS_PATH,
) -> Any:
    """UI 수집 결과를 런타임 원장에 반영해 복구 성공이 차단을 해제하게 한다.

    예약 런처와 달리 실행 중 상태는 쓰지 않는다. UI가 호출 전에 lease를 확인하므로,
    경쟁 실행이 거부될 때 기존 예약 런타임 상태를 덮어쓰지 않기 위함이다.
    """
    attempt_id = f"runtime_{uuid.uuid4().hex}"
    started_at = _now_iso()
    base = {
        "schema_version": SCHEMA_VERSION,
        "attempt_id": attempt_id,
        "source": str(source),
        "started_at": started_at,
        "finished_at": None,
        "status": "running",
        "exit_code": None,
        "interpreter": sys.executable,
        "command": ["in-process", "collect_all", "--source", str(source)],
        "error_summary": None,
    }
    try:
        result = runner()
    except BaseException as exc:
        # 다른 실행이 lease를 선점한 경우에는 그 실행의 상태를 보존한다.
        if type(exc).__name__ != "CollectionAlreadyRunning":
            write_runtime_status({
                **base,
                "finished_at": _now_iso(),
                "status": "failed",
                "exit_code": 1,
                "error_summary": _safe_error_summary(exc),
            }, status_path)
        raise

    collect_ok = not (
        isinstance(result, dict) and result.get("collect_ok") is False
    )
    write_runtime_status({
        **base,
        "finished_at": _now_iso(),
        "status": "ok" if collect_ok else "failed",
        "exit_code": 0 if collect_ok else 1,
        "error_summary": None if collect_ok else "collection returned collect_ok=false",
    }, status_path)
    return result


def run_collection(
    args: Sequence[str],
    *,
    status_path: Path = DEFAULT_STATUS_PATH,
    popen_factory: Callable[..., subprocess.Popen] = subprocess.Popen,
) -> int:
    try:
        with _file_lock(status_path.with_name(status_path.name + ".launcher.lock"), wait=False):
            return _run_collection(args, status_path=status_path, popen_factory=popen_factory)
    except _RuntimeBusy:
        print("이미 수집 중인 런처가 있어 중복 실행을 건너뜁니다.")
        return 3


def _run_collection(args, *, status_path, popen_factory) -> int:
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
    with _status_lock(status_path):
        previous = read_runtime_status(status_path)
        _write_runtime_status(base, status_path)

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
            line = redact_secrets(line)
            print(line, end="", flush=True)
            stripped = line.rstrip()
            if stripped:
                tail.append(stripped)
        return_code = int(process.wait())
        if return_code == 3:
            # A direct/UI collector owns the DB lease. Restore only our own status;
            # a newer UI completion must never be overwritten by this rejected run.
            _replace_owned_status(attempt_id, previous, status_path)
            return return_code
        final = {
            **base,
            "finished_at": _now_iso(),
            "status": "ok" if return_code == 0 else "failed",
            "exit_code": return_code,
            "error_summary": (
                None if return_code == 0 else "\n".join(list(tail)[-12:])[-4000:]
            ),
        }
        _replace_owned_status(attempt_id, final, status_path)
        return return_code
    except BaseException as exc:
        final = {
            **base,
            "finished_at": _now_iso(),
            "status": "failed",
            "exit_code": 1,
            "error_summary": _safe_error_summary(exc),
        }
        try:
            _replace_owned_status(attempt_id, final, status_path)
        finally:
            if isinstance(exc, KeyboardInterrupt):
                raise
        print(f"collection launcher failed: {final['error_summary']}", file=sys.stderr)
        return 1


def main(argv: Sequence[str] | None = None) -> int:
    return run_collection(list(sys.argv[1:] if argv is None else argv))


if __name__ == "__main__":
    raise SystemExit(main())

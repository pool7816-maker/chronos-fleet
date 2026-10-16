"""Phase 31-B — 지정 기록자 검증과 단일 수집 lease."""

from __future__ import annotations

import os
import socket
import threading
import uuid
from contextlib import AbstractContextManager
from contextvars import copy_context
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from config import COLLECT_LEASE_TTL_SEC, DEFAULT_WRITER_HOST
from database import get_connection, require_database_path, require_database_target


LEASE_NAME = "collect_all"
VALID_SOURCES = {"scheduler", "dashboard_manual", "cli_manual", "test"}


class WriterHostMismatch(RuntimeError):
    pass


class CollectionAlreadyRunning(RuntimeError):
    def __init__(self, active: dict):
        self.active = active
        super().__init__(
            f"이미 수집 중: host={active.get('hostname')} "
            f"pid={active.get('pid')} source={active.get('source')} "
            f"run_id={active.get('run_id')} expires_at={active.get('expires_at')}"
        )


class LeaseOwnershipError(RuntimeError):
    pass


@dataclass(frozen=True)
class LeaseToken:
    owner_id: str
    run_id: str
    source: str
    hostname: str
    pid: int
    acquired_at: str
    expires_at: str
    acquisition: str
    ttl_sec: int


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds")


def expected_writer_host() -> str:
    from host_config import configured
    return configured("writer_host", "CHRONOS_WRITER_HOST", DEFAULT_WRITER_HOST)


def is_primary_writer(hostname: str | None = None) -> bool:
    """DB 연결이나 쓰기 없이 현재 호스트의 writer 자격만 확인한다."""
    from host_config import load
    settings = load()
    if settings and settings["host_role"] != "PRIMARY":
        return False
    if os.environ.get("CHRONOS_FORCE_READ_ONLY", "").strip().lower() in {"1", "true", "yes", "on"}:
        return False
    actual = hostname or socket.gethostname()
    expected = expected_writer_host()
    return bool(expected) and actual.casefold() == expected.casefold()


def assert_primary_writer(hostname: str | None = None) -> str:
    actual = hostname or socket.gethostname()
    expected = expected_writer_host()
    if not expected:
        raise WriterHostMismatch("CHRONOS_WRITER_HOST가 비어 있습니다.")
    if not is_primary_writer(actual):
        raise WriterHostMismatch(
            f"현재 호스트는 read-only입니다: actual={actual}, writer={expected}")
    return actual


def _row_dict(row) -> dict:
    names = (
        "lease_name", "owner_id", "hostname", "pid", "run_id", "source",
        "acquired_at", "heartbeat_at", "expires_at",
    )
    return dict(zip(names, row))


def get_active_lease() -> dict | None:
    """현재 lease 행을 읽기만 한다. 만료 여부 판단은 호출자가 표시한다."""
    con = get_connection()
    try:
        row = con.execute(
            "SELECT lease_name,owner_id,hostname,pid,run_id,source,"
            "acquired_at,heartbeat_at,expires_at "
            "FROM collect_lease WHERE lease_name=?",
            (LEASE_NAME,),
        ).fetchone()
        return _row_dict(row) if row else None
    finally:
        con.close()


def acquire_collect_lease(
    *,
    source: str,
    run_id: str,
    ttl_sec: int = COLLECT_LEASE_TTL_SEC,
    hostname: str | None = None,
    pid: int | None = None,
    owner_id: str | None = None,
    now: datetime | None = None,
) -> LeaseToken:
    if source not in VALID_SOURCES:
        raise ValueError(f"invalid collection source: {source}")
    if ttl_sec <= 0:
        raise ValueError("ttl_sec must be positive")
    target = require_database_target(write=True)
    actual_host = hostname or socket.gethostname()
    # 격리된 local-dev 테스트 DB만 production writer host 계약에서 제외한다.
    host = (actual_host if source == "test" and target.mode == "local_dev"
            else assert_primary_writer(actual_host))
    pid = os.getpid() if pid is None else int(pid)
    owner_id = owner_id or uuid.uuid4().hex
    now = (now or _utc_now()).astimezone(timezone.utc)
    expires = now + timedelta(seconds=ttl_sec)
    acquisition = "acquired"

    con = get_connection()
    try:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute(
            "SELECT lease_name,owner_id,hostname,pid,run_id,source,"
            "acquired_at,heartbeat_at,expires_at "
            "FROM collect_lease WHERE lease_name=?",
            (LEASE_NAME,),
        ).fetchone()
        if row:
            active = _row_dict(row)
            try:
                active_expiry = datetime.fromisoformat(active["expires_at"])
                if active_expiry.tzinfo is None:
                    active_expiry = active_expiry.replace(tzinfo=timezone.utc)
            except (TypeError, ValueError):
                raise CollectionAlreadyRunning(active)
            if active_expiry > now:
                raise CollectionAlreadyRunning(active)
            acquisition = "stale_recovered"

        con.execute(
            "INSERT INTO collect_lease"
            "(lease_name,owner_id,hostname,pid,run_id,source,"
            "acquired_at,heartbeat_at,expires_at) VALUES(?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(lease_name) DO UPDATE SET "
            "owner_id=excluded.owner_id,hostname=excluded.hostname,"
            "pid=excluded.pid,run_id=excluded.run_id,source=excluded.source,"
            "acquired_at=excluded.acquired_at,heartbeat_at=excluded.heartbeat_at,"
            "expires_at=excluded.expires_at",
            (LEASE_NAME, owner_id, host, pid, run_id, source,
             _iso(now), _iso(now), _iso(expires)),
        )
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()

    return LeaseToken(
        owner_id, run_id, source, host, pid, _iso(now), _iso(expires),
        acquisition, ttl_sec)


def heartbeat_collect_lease(
    token: LeaseToken,
    *,
    now: datetime | None = None,
) -> str:
    now = (now or _utc_now()).astimezone(timezone.utc)
    expires = now + timedelta(seconds=token.ttl_sec)
    con = get_connection()
    try:
        con.execute("BEGIN IMMEDIATE")
        cur = con.execute(
            "UPDATE collect_lease SET heartbeat_at=?, expires_at=? "
            "WHERE lease_name=? AND owner_id=?",
            (_iso(now), _iso(expires), LEASE_NAME, token.owner_id),
        )
        if cur.rowcount != 1:
            raise LeaseOwnershipError(
                f"lease owner가 변경되었습니다: {token.owner_id}")
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    return _iso(expires)


def release_collect_lease(token: LeaseToken) -> None:
    con = get_connection()
    try:
        con.execute("BEGIN IMMEDIATE")
        cur = con.execute(
            "DELETE FROM collect_lease WHERE lease_name=? AND owner_id=?",
            (LEASE_NAME, token.owner_id),
        )
        if cur.rowcount != 1:
            raise LeaseOwnershipError(
                f"lease owner만 release할 수 있습니다: {token.owner_id}")
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


class CollectionLeaseGuard(AbstractContextManager):
    """TTL/3(최대 60초)마다 heartbeat하고 finally에서 owner release."""

    def __init__(self, *, source: str, run_id: str,
                 ttl_sec: int = COLLECT_LEASE_TTL_SEC):
        self.source = source
        self.run_id = run_id
        self.ttl_sec = ttl_sec
        self.token: LeaseToken | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.heartbeat_error: Exception | None = None

    def __enter__(self) -> LeaseToken:
        self.token = acquire_collect_lease(
            source=self.source, run_id=self.run_id, ttl_sec=self.ttl_sec)
        interval = max(1.0, min(60.0, self.ttl_sec / 3))

        def _heartbeat_loop() -> None:
            while not self._stop.wait(interval):
                try:
                    heartbeat_collect_lease(self.token)
                except Exception as exc:  # 본문 종료 후 실패로 승격
                    self.heartbeat_error = exc
                    self._stop.set()

        self._thread = threading.Thread(
            target=copy_context().run,
            args=(_heartbeat_loop,),
            name=f"chronos-lease-{self.run_id[:8]}",
            daemon=True,
        )
        self._thread.start()
        return self.token

    def __exit__(self, exc_type, exc, traceback) -> bool:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
        release_error = None
        if self.token:
            try:
                release_collect_lease(self.token)
            except Exception as error:
                release_error = error
        if exc is None:
            if self.heartbeat_error:
                raise self.heartbeat_error
            if release_error:
                raise release_error
        return False


def collection_lease(*, source: str, run_id: str,
                     ttl_sec: int = COLLECT_LEASE_TTL_SEC) -> CollectionLeaseGuard:
    # DB identity resolution occurs before the first lease write.
    require_database_path(write=True)
    return CollectionLeaseGuard(source=source, run_id=run_id, ttl_sec=ttl_sec)

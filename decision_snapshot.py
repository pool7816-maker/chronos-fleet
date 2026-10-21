"""Context-local borrowing of one SQLite transaction; captures consumed query rows."""
from contextlib import contextmanager
from contextvars import ContextVar
import sqlite3
import math
from advisor.contracts import canonical_json

_ACTIVE = ContextVar("chronos_decision_snapshot", default=None)
MAX_BYTES = 8_000_000


def active_connection():
    scope = _ACTIVE.get()
    return scope.connection if scope else None


class SnapshotError(RuntimeError):
    pass


class _Cursor:
    def __init__(self, scope, cursor, sql, args):
        self._scope, self._cursor = scope, cursor
        self.entry = {"sql": sql, "parameters": dict(args) if isinstance(args, dict) else list(args),
                      "columns": [c[0] for c in cursor.description] if cursor.description else [], "rows": []}
        scope.queries.append(self.entry)
        scope.consume(self.entry)

    @property
    def description(self):
        return self._cursor.description

    @property
    def arraysize(self):
        return self._cursor.arraysize

    @arraysize.setter
    def arraysize(self, value):
        self._cursor.arraysize = value

    def _row(self, row):
        if row is not None:
            values = list(row)
            if any(isinstance(v, bytes) or (isinstance(v, float) and not math.isfinite(v)) for v in values):
                self._scope.failed = True
                raise SnapshotError("BINARY_OR_NONFINITE_INPUT_NOT_SUPPORTED")
            self._scope.consume(values)
            self.entry["rows"].append(values)
        return row

    def fetchone(self):
        try:
            return self._row(self._cursor.fetchone())
        except Exception:
            self._scope.failed = True
            raise

    def fetchmany(self, size=None):
        try:
            return [self._row(r) for r in self._cursor.fetchmany(self.arraysize if size is None else size)]
        except Exception:
            self._scope.failed = True
            raise

    def fetchall(self):
        return list(self)

    def __iter__(self):
        return self

    def __next__(self):
        row = self.fetchone()
        if row is None:
            raise StopIteration
        return row

    def close(self):
        self._cursor.close()


class _CursorFactory:
    def __init__(self, scope):
        self.scope = scope
        self.current = None

    def execute(self, sql, args=()):
        self.current = self.scope.connection.execute(sql, args)
        return self

    def __getattr__(self, key):
        return getattr(self.current, key)


class _Borrowed:
    def __init__(self, scope):
        self.scope = scope

    @property
    def in_transaction(self):
        return self.scope.raw.in_transaction

    def execute(self, sql, args=()):
        try:
            return _Cursor(self.scope, self.scope.raw.execute(sql, args), sql, args)
        except Exception:
            self.scope.failed = True
            raise

    def cursor(self):
        return _CursorFactory(self.scope)

    def close(self):
        pass  # Consumers never close the owner transaction.

    def commit(self, *args, **kwargs):
        self.scope.failed = True
        raise SnapshotError("CAPTURE_CANNOT_COMMIT")

    rollback = commit
    executemany = commit
    executescript = commit

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class _Scope:
    def __init__(self, raw):
        self.raw, self.queries, self.bytes, self.failed = raw, [], 0, False
        self.connection = _Borrowed(self)

    def consume(self, value):
        self.bytes += len(canonical_json(value).encode("utf-8"))
        if self.bytes > MAX_BYTES:
            self.failed = True
            raise SnapshotError("CAPTURE_INPUT_SIZE_LIMIT")

    def authorize(self, action, arg1, arg2, db, trigger):
        allowed = action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION,
                             sqlite3.SQLITE_RECURSIVE)
        if action == sqlite3.SQLITE_READ and any(
                token in (arg1 or "").lower() for token in ("secret", "credential", "api_key", "token")):
            allowed = False
        if action == sqlite3.SQLITE_FUNCTION and (arg2 or "").lower() in ("load_extension", "readfile", "writefile"):
            allowed = False
        if action == sqlite3.SQLITE_PRAGMA:
            pragma = (arg1 or "").lower()
            allowed = pragma in ("table_info", "table_xinfo") or (pragma in ("schema_version", "user_version") and arg2 is None)
        if not allowed:
            self.failed = True
        return sqlite3.SQLITE_OK if allowed else sqlite3.SQLITE_DENY


@contextmanager
def capture_reads(con):
    """Owner must BEGIN first. No nested capture; no new connections, writes or DDL."""
    if not con.in_transaction or _ACTIVE.get() is not None:
        raise SnapshotError("CAPTURE_REQUIRES_OWN_TRANSACTION")
    scope = _Scope(con)
    token = _ACTIVE.set(scope)
    con.set_authorizer(scope.authorize)
    try:
        yield scope
        if scope.failed:
            raise SnapshotError("CAPTURE_READ_FAILED_OR_FORBIDDEN")
    finally:
        con.set_authorizer(None)
        _ACTIVE.reset(token)


@contextmanager
def capture_read_segment(connection):
    """Capture a consumer's reads within the same owner transaction and authorizer."""
    scope = _ACTIVE.get()
    if scope is not None:
        if connection is not scope.connection and connection is not scope.raw:
            raise SnapshotError("SEGMENT_REQUIRES_OWNER_CONNECTION")
        start = len(scope.queries)
        segment = []
        yield segment
        if scope.failed:
            raise SnapshotError("CAPTURE_READ_FAILED_OR_FORBIDDEN")
        segment.extend(scope.queries[start:])
    else:
        with capture_reads(connection) as owner:
            yield owner.queries


@contextmanager
def verified_history_reader(connection):
    """Same owner snapshot, unchanged read authorizer, compact history capture.

    Trusted history audit code must replay every event. This does not import a
    DB self-hash or allow another connection, commits, writes or network calls.
    """
    scope = _ACTIVE.get()
    if scope is not None and connection is scope.connection:
        yield scope.raw
    elif scope is None and isinstance(connection, sqlite3.Connection) and connection.in_transaction:
        yield connection
    else:
        raise SnapshotError("VERIFIED_HISTORY_REQUIRES_OWNER_SNAPSHOT")


def record_verified_history(connection, receipt):
    """Explicit attestation, not SQL query rows or a standalone trusted anchor."""
    scope = _ACTIVE.get()
    if scope is not None and connection is scope.connection:
        entry = {"kind":"VERIFIED_SHADOW_REPLAY_DIGEST", "sql":"-- full Annex shadow replay digest",
                 "parameters":[], "columns":["contract","sequence","audit_sha256"],
                 "rows":[[receipt["payload"]["contract"],receipt["payload"]["sequence"],receipt["sha256"]]]}
        scope.consume(entry)
        scope.queries.append(entry)


def record_verified_generation(connection, receipt):
    """Compact attestation of the whole selected generation in the owner snapshot."""
    scope = _ACTIVE.get()
    if scope is not None and connection is scope.connection:
        p=receipt["payload"]
        entry={"kind":"VERIFIED_GENERATION_REPLAY_DIGEST", "sql":"-- full operating generation replay digest",
               "parameters":[],"columns":["contract","generation","sequence","audit_sha256"],
               "rows":[[p["contract"],p["generation"],p["sequence"],receipt["sha256"]]]}
        scope.consume(entry);scope.queries.append(entry)

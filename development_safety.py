"""Development-only preflight and accidental SQLite access protection.

No application imports or database connections. These are test-process guards,
not an OS security boundary or production write authorization.
"""
from __future__ import annotations

from contextlib import contextmanager
import os
from pathlib import Path
import sys
from urllib.parse import unquote, urlsplit

PROFILE = "chronos.disposable_tests.v1"


class IsolationError(RuntimeError):
    pass


def preflight(root: Path, environment=None) -> dict:
    environment = os.environ if environment is None else environment
    # Even a DEVELOPMENT installation changes resolution precedence. The suite
    # tests installed profiles in its own disposable fixtures instead.
    if os.path.lexists(root / "chronos.local.json"):
        raise IsolationError("INSTALLED_PROFILE: use a separate unconfigured development worktree")
    if any(key.startswith("CHRONOS_") and value.strip() for key, value in environment.items()):
        raise IsolationError("AMBIENT_CHRONOS_ENV: start tests with a clean development environment")
    return {"profile": PROFILE, "installed_profile": False, "ambient_chronos_environment": False}


class SQLiteSandbox:
    def __init__(self, temporary_root: Path):
        self.roots = {temporary_root.resolve(strict=True)}

    def check(self, database):
        raw = os.fsdecode(os.fspath(database))
        if raw in ("", ":memory:"):
            return
        if raw.startswith("file:"):
            value = urlsplit(raw)
            if value.netloc not in ("", "localhost") or value.fragment:
                raise IsolationError("SQLITE_OUTSIDE_TEST_STORAGE")
            raw = unquote(value.path)
            if os.name == "nt" and len(raw) > 2 and raw[0] == "/" and raw[2] == ":":
                raw = raw[1:]
        path = Path(raw).resolve()
        if not any(path.is_relative_to(root) for root in self.roots):
            raise IsolationError("SQLITE_OUTSIDE_TEST_STORAGE: only disposable test storage is allowed")

    @contextmanager
    def allow_created_directory(self, directory: Path):
        # For storage/ACL contracts that deliberately reject the system temp
        # directory. Callers must create a fresh fixture directory first.
        path = directory.resolve(strict=True)
        if not path.is_dir() or any(path.iterdir()) or path in self.roots:
            raise IsolationError("EXTERNAL_FIXTURE_MUST_BE_NEW_AND_EMPTY")
        self.roots.add(path)
        try:
            yield path
        finally:
            self.roots.remove(path)

    def install(self):
        import sqlite3
        import sqlite3.dbapi2

        def audit(event, args):
            if event == "sqlite3.connect":
                self.check(args[0])

        sandbox = self

        class GuardedConnection(sqlite3.Connection):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.set_authorizer(None)

            def set_authorizer(self, callback):
                def authorize(action, first, second, name, trigger):
                    if action == sqlite3.SQLITE_ATTACH:
                        # SQLite's authorizer cannot resolve a bound filename.
                        # Fail closed; test fixtures use an escaped literal.
                        if first is None:
                            return sqlite3.SQLITE_DENY
                        try:
                            sandbox.check(first)
                        except (IsolationError, OSError, ValueError):
                            return sqlite3.SQLITE_DENY
                    return (callback(action, first, second, name, trigger)
                            if callback else sqlite3.SQLITE_OK)
                super().set_authorizer(authorize)

        original = sqlite3.connect

        def connect(*args, **kwargs):
            if len(args) > 5 or "factory" in kwargs:
                raise IsolationError("CUSTOM_SQLITE_FACTORY_NOT_ALLOWED_IN_TEST_SUITE")
            return original(*args, factory=GuardedConnection, **kwargs)

        sys.addaudithook(audit)
        sqlite3.connect = sqlite3.dbapi2.connect = connect

"""Fail closed after deployed Python changes; never hot-reload a running calculator."""
from hashlib import sha256
from pathlib import Path


class RuntimeRestartRequired(RuntimeError):
    pass


class RuntimeSourceGuard:
    # Code-owned roots: no DB, credentials, logs, venv, worktrees or user files.
    DIRECTORIES = ("advisor", "analyzers", "chronos_mcp", "collectors", "utils")

    def __init__(self, root: Path | None = None):
        self.root = root or Path(__file__).resolve().parents[1]
        self.initial = self._fingerprint()

    def _fingerprint(self):
        digest = sha256()
        paths = list(self.root.glob("*.py"))
        for name in self.DIRECTORIES:
            paths.extend((self.root / name).rglob("*.py"))
        for path in sorted(paths):
            digest.update(str(path.relative_to(self.root)).encode("utf-8"))
            digest.update(b"\0")
            digest.update(sha256(path.read_bytes()).digest())
        return digest.hexdigest()

    def check(self):
        try:
            unchanged = self.initial == self._fingerprint()
        except OSError:
            unchanged = False
        if not unchanged:
            raise RuntimeRestartRequired("RUNTIME_RESTART_REQUIRED: deployed Python sources changed")

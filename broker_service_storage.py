"""Constrained LOCAL SERVICE storage for broker collection state and evidence."""
import hashlib
import json
import os
from pathlib import Path
import re
import stat

from broker_credentials import (
    ADMINISTRATORS_SID, FULL_CONTROL, LOCAL_SERVICE_SID, SYNCHRONIZE, SYSTEM_SID, _validate_acl,
)


from installation_paths import DATA_ROOT

STATE_ROOT = DATA_ROOT / "broker-collection-state"
EVIDENCE_ROOT = DATA_ROOT / "broker-collection-evidence"
BACKUP_ROOT = DATA_ROOT / "broker-backup"
MAX_FILE = 16_000_000
MAX_FILES = 97  # The runner allows 96 entries plus the manifest.
MAX_TOTAL = 48_000_000 + 65_536
_MODIFY = 0x000301BF
_ROOT_OWNERS = {ADMINISTRATORS_SID, SYSTEM_SID}
_WRITER_OWNERS = _ROOT_OWNERS | {LOCAL_SERVICE_SID}
_ALLOWED_NAMES = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9._-]{0,119}|\.[A-Za-z0-9_-][A-Za-z0-9._-]{0,118}")
_RUN_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,119}")
_FILE_NAME = re.compile(r"[a-z0-9_]{1,100}\.json")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_RESERVED = re.compile(r"CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]", re.IGNORECASE)


class ServiceStorageError(ValueError):
    """A fixed error code, without local paths or source content."""


def _fail(code="BROKER_SERVICE_STORAGE_INVALID"):
    raise ServiceStorageError(code)


def _scope(value):
    path = Path(value)
    if not path.is_absolute() or ".." in path.parts:
        _fail("BROKER_SERVICE_STORAGE_SCOPE")
    for root in (STATE_ROOT, EVIDENCE_ROOT, BACKUP_ROOT):
        if path == root or root in path.parents:
            for part in path.relative_to(root).parts:
                if (not _ALLOWED_NAMES.fullmatch(part) or part.endswith(".")
                        or _RESERVED.fullmatch(part.split(".", 1)[0])):
                    _fail("BROKER_SERVICE_STORAGE_SCOPE")
            return path, root
    _fail("BROKER_SERVICE_STORAGE_SCOPE")


def _validate_descriptor(*, owner, protected, aces, directory, root=False, seed=False):
    if seed:
        if directory or owner != ADMINISTRATORS_SID:
            _fail("BROKER_SERVICE_STORAGE_ACL")
        _validate_acl(owner=owner, protected=protected, aces=aces, directory=False)
        return

    if owner not in (_ROOT_OWNERS if root else _WRITER_OWNERS):
        _fail("BROKER_SERVICE_STORAGE_ACL")
    if type(protected) is not bool or (root and (not directory or not protected)):
        _fail("BROKER_SERVICE_STORAGE_ACL")
    if len(aces) != 3 or {entry[0] for entry in aces} != _WRITER_OWNERS:
        _fail("BROKER_SERVICE_STORAGE_ACL")
    expected_flags = (3 if directory else 0) | (0 if protected else 16)
    for sid, ace_type, flags, mask in aces:
        valid_mask = (mask in {_MODIFY, _MODIFY | SYNCHRONIZE}
                      if sid == LOCAL_SERVICE_SID else mask == FULL_CONTROL)
        if ace_type != 0 or flags != expected_flags or not valid_mask:
            _fail("BROKER_SERVICE_STORAGE_ACL")


def _descriptor(path):
    import win32security as security

    descriptor = security.GetFileSecurity(
        str(path), security.OWNER_SECURITY_INFORMATION | security.DACL_SECURITY_INFORMATION)
    dacl = descriptor.GetSecurityDescriptorDacl()
    if dacl is None:
        _fail("BROKER_SERVICE_STORAGE_ACL")
    aces = []
    for index in range(dacl.GetAceCount()):
        header, mask, sid = dacl.GetAce(index)
        aces.append((security.ConvertSidToStringSid(sid), header[0], header[1], mask))
    return {
        "owner": security.ConvertSidToStringSid(descriptor.GetSecurityDescriptorOwner()),
        "protected": bool(descriptor.GetSecurityDescriptorControl()[0] & 0x1000),
        "aces": aces,
    }


def _info(path):
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
        _fail("BROKER_SERVICE_STORAGE_LINK")
    return info


def _file_identity(info):
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        _fail("BROKER_SERVICE_STORAGE_LINK")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def verify_path(value, *, directory=None):
    """Verify each in-scope ancestor and the final file/directory ACL."""
    try:
        path, root = _scope(value)
        if directory is not None and type(directory) is not bool:
            _fail()
        for parent in root.parents:
            if not stat.S_ISDIR(_info(parent).st_mode):
                _fail("BROKER_SERVICE_STORAGE_SCOPE")

        chain = [path] + [parent for parent in path.parents if parent == root or root in parent.parents]
        for item in reversed(chain):
            info = _info(item)
            is_directory = stat.S_ISDIR(info.st_mode)
            if not is_directory:
                _file_identity(info)
            if item != path and not is_directory:
                _fail("BROKER_SERVICE_STORAGE_SCOPE")
            if item == path and directory is not None and directory != is_directory:
                _fail("BROKER_SERVICE_STORAGE_SCOPE")
            configuration = (item.parent == STATE_ROOT and item.name in {"seed.json", "rollforward-config.json"}
                             or item.parent == BACKUP_ROOT and item.name == "config.json")
            _validate_descriptor(**_descriptor(item), directory=is_directory,
                                 root=item == root, seed=configuration)
        return path
    except ServiceStorageError:
        raise
    except Exception:
        _fail("BROKER_SERVICE_STORAGE_ACL")


def read_private(path, *, limit=MAX_FILE, expected_sha256=None):
    """Read one bounded, single-link file and optionally check its raw SHA-256."""
    if type(limit) is not int or not 1 <= limit <= MAX_FILE:
        _fail("BROKER_SERVICE_STORAGE_LIMIT")
    if expected_sha256 is not None and (
            type(expected_sha256) is not str or not _SHA256.fullmatch(expected_sha256)):
        _fail("BROKER_SERVICE_STORAGE_PIN")
    path = verify_path(path, directory=False)
    try:
        identity = _file_identity(_info(path))
        if identity[2] > limit:
            _fail("BROKER_SERVICE_STORAGE_LIMIT")
        with path.open("rb") as stream:
            if _file_identity(os.fstat(stream.fileno())) != identity:
                _fail("BROKER_SERVICE_STORAGE_CHANGED")
            raw = stream.read(limit + 1)
            if _file_identity(os.fstat(stream.fileno())) != identity:
                _fail("BROKER_SERVICE_STORAGE_CHANGED")
        verify_path(path, directory=False)
        if _file_identity(_info(path)) != identity or len(raw) != identity[2]:
            _fail("BROKER_SERVICE_STORAGE_CHANGED")
        if expected_sha256 is not None and hashlib.sha256(raw).hexdigest() != expected_sha256:
            _fail("BROKER_SERVICE_STORAGE_PIN")
        return raw
    except ServiceStorageError:
        raise
    except OSError:
        _fail("BROKER_SERVICE_STORAGE_READ")


class ServiceEvidenceWriter:
    """Create one new protected run folder and verify each exclusively written file."""

    def __init__(self):
        self.directory = None
        self._files = 0
        self._bytes = 0

    def __call__(self, output_dir, filename, payload):
        try:
            raw = (json.dumps(payload, ensure_ascii=True, sort_keys=True, allow_nan=False) + "\n").encode("utf-8")
        except (ValueError, TypeError, UnicodeError, RecursionError):
            _fail("BROKER_SERVICE_STORAGE_PAYLOAD")
        return self.write_bytes(output_dir, filename, raw)

    def write_bytes(self, output_dir, filename, raw):
        folder, root = _scope(output_dir)
        if (root != EVIDENCE_ROOT or folder.parent != EVIDENCE_ROOT or not _RUN_NAME.fullmatch(folder.name)
                or type(filename) is not str or not _FILE_NAME.fullmatch(filename)):
            _fail("BROKER_SERVICE_STORAGE_SCOPE")
        if (type(raw) is not bytes or not 1 <= len(raw) <= MAX_FILE or self._files >= MAX_FILES
                or self._bytes + len(raw) > MAX_TOTAL):
            _fail("BROKER_SERVICE_STORAGE_LIMIT")
        try:
            if self.directory is None:
                verify_path(EVIDENCE_ROOT, directory=True)
                folder.mkdir()
                self.directory = verify_path(folder, directory=True)
            if folder != self.directory:
                _fail("BROKER_SERVICE_STORAGE_SCOPE")
            verify_path(folder, directory=True)
            path = folder / filename
            with path.open("xb") as stream:
                self._files += 1
                self._bytes += len(raw)
                verify_path(path, directory=False)
                info = _file_identity(os.fstat(stream.fileno()))
                if info != _file_identity(_info(path)):
                    _fail("BROKER_SERVICE_STORAGE_CHANGED")
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            pin = hashlib.sha256(raw).hexdigest()
            read_private(path, limit=len(raw), expected_sha256=pin)
            return pin
        except ServiceStorageError:
            raise
        except FileExistsError:
            _fail("BROKER_SERVICE_STORAGE_NEW_REQUIRED")
        except OSError:
            _fail("BROKER_SERVICE_STORAGE_WRITE")

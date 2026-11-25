"""Machine-bound broker credentials, read only from one protected local file.

No import-time file, network, environment or database access. Plain credentials
never appear in an envelope, exception, command line or diagnostic result.
DPAPI protects this machine only; recovery on another PC requires reissuing keys.
"""
from __future__ import annotations

import base64
import binascii
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import stat


from installation_paths import DATA_ROOT

CONTRACT = "chronos.broker_readonly_credentials.v1"
CREDENTIAL_DIRECTORY = DATA_ROOT / "credentials" / "broker-readonly-20261106"
CREDENTIAL_FILENAME = "credentials.dpapi.json"
PROTECTION = "WINDOWS_DPAPI_LOCAL_MACHINE_UI_FORBIDDEN"
RECOVERY = {"state": "REISSUE_REQUIRED_ON_OTHER_MACHINE", "other_machine_restore_verified": False}
MAX_FILE_BYTES = 32_768
FIELD_LIMITS = {"client_id": (8, 512), "client_secret": (8, 2048)}
SYSTEM_SID, ADMINISTRATORS_SID, LOCAL_SERVICE_SID = "S-1-5-18", "S-1-5-32-544", "S-1-5-19"
FULL_CONTROL, READ_AND_EXECUTE, SYNCHRONIZE = 0x1F01FF, 0x200A9, 0x100000


class CredentialError(ValueError):
    """Only fixed safe codes cross the credential boundary."""


def credential_path():
    return CREDENTIAL_DIRECTORY / CREDENTIAL_FILENAME


def validate_credentials(value):
    """Validate exact fields; never trim, coerce, echo or guess a provider key."""
    if not isinstance(value, dict) or set(value) != {"meritz", "toss"}:
        raise CredentialError("BROKER_CREDENTIAL_FIELDS")
    result = {}
    for broker in ("meritz", "toss"):
        row = value[broker]
        if not isinstance(row, dict) or set(row) != set(FIELD_LIMITS):
            raise CredentialError("BROKER_CREDENTIAL_FIELDS")
        result[broker] = {}
        for name, (minimum, maximum) in FIELD_LIMITS.items():
            text = row[name]
            if (not isinstance(text, str) or not minimum <= len(text) <= maximum
                    or re.fullmatch(r"[\x21-\x7e]+", text) is None):
                raise CredentialError("BROKER_CREDENTIAL_FORMAT")
            result[broker][name] = text
    return result


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise CredentialError("BROKER_CREDENTIAL_DUPLICATE_FIELD")
        result[key] = value
    return result


def _json(raw):
    try:
        return json.loads(raw, object_pairs_hook=_pairs,
                          parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
    except CredentialError:
        raise
    except (UnicodeError, ValueError, TypeError):
        raise CredentialError("BROKER_CREDENTIAL_JSON") from None


def _dpapi_protect(raw):
    if os.name != "nt":
        raise CredentialError("BROKER_CREDENTIAL_WINDOWS_REQUIRED")
    try:
        import win32crypt
        # CRYPTPROTECT_LOCAL_MACHINE | CRYPTPROTECT_UI_FORBIDDEN.
        return win32crypt.CryptProtectData(bytes(raw), CONTRACT, None, None, None, 0x4 | 0x1)
    except Exception:
        raise CredentialError("BROKER_CREDENTIAL_PROTECT_FAILED") from None


def _dpapi_unprotect(raw):
    if os.name != "nt":
        raise CredentialError("BROKER_CREDENTIAL_WINDOWS_REQUIRED")
    try:
        import win32crypt
        description, clear = win32crypt.CryptUnprotectData(raw, None, None, None, 0x1)
        if description != CONTRACT:
            raise ValueError()
        return clear
    except Exception:
        raise CredentialError("BROKER_CREDENTIAL_DECRYPT_FAILED") from None


def _timestamp(value):
    if not isinstance(value, str):
        raise CredentialError("BROKER_CREDENTIAL_TIMESTAMP")
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if stamp.tzinfo is None or stamp.utcoffset().total_seconds() != 0:
            raise ValueError()
    except (ValueError, TypeError, OverflowError):
        raise CredentialError("BROKER_CREDENTIAL_TIMESTAMP") from None
    return value


def make_envelope(value, *, protector=None, created_at=None):
    """Pure envelope builder apart from the injected/default DPAPI operation.

    Provisioning UI writes its envelope itself; this helper permits isolated
    synthetic verification of the same contract without starting the UI.
    """
    credentials = validate_credentials(value)
    raw = bytearray(json.dumps(credentials, ensure_ascii=True, separators=(",", ":")).encode("ascii"))
    try:
        ciphertext = (protector or _dpapi_protect)(raw)
        if not isinstance(ciphertext, bytes) or not 32 <= len(ciphertext) <= 20_000:
            raise CredentialError("BROKER_CREDENTIAL_CIPHERTEXT")
        return {"contract": CONTRACT, "protection": PROTECTION,
                "created_at": _timestamp(created_at or datetime.now(timezone.utc).isoformat()),
                "machine_bound": True, "recovery": dict(RECOVERY),
                "ciphertext_b64": base64.b64encode(ciphertext).decode("ascii")}
    except CredentialError:
        raise
    except Exception:
        raise CredentialError("BROKER_CREDENTIAL_PROTECT_FAILED") from None
    finally:
        raw[:] = b"\0" * len(raw)


def _no_links(path):
    for part in (path, *path.parents):
        try:
            info = part.lstat()
        except FileNotFoundError:
            raise CredentialError("BROKER_CREDENTIAL_PATH_MISSING") from None
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise CredentialError("BROKER_CREDENTIAL_LINKED_PATH")


def _path(path):
    value = Path(path)
    expected = credential_path()
    # Do not accept a relative path, different filename, root or a resolved alias.
    if (not value.is_absolute() or value != expected or ".." in value.parts
            or value.resolve(strict=False) != expected):
        raise CredentialError("BROKER_CREDENTIAL_FIXED_PATH_REQUIRED")
    _no_links(value)
    if not value.is_file() or not value.parent.is_dir():
        raise CredentialError("BROKER_CREDENTIAL_PATH_REQUIRED")
    return value


def _validate_acl(*, owner, protected, aces, directory):
    """Exact access: admins/system control; LocalService reads, never writes.

    .NET automatically includes SYNCHRONIZE in Allow rules; it is the only
    optional additional bit for LocalService. No inherited, deny or extra ACEs.
    """
    allowed = {SYSTEM_SID, ADMINISTRATORS_SID, LOCAL_SERVICE_SID}
    if (owner not in {SYSTEM_SID, ADMINISTRATORS_SID} or protected is not True
            or len(aces) != 3 or {entry[0] for entry in aces} != allowed):
        raise CredentialError("BROKER_CREDENTIAL_PRIVATE_ACL_REQUIRED")
    expected_flags = 0x3 if directory else 0  # OBJECT_INHERIT | CONTAINER_INHERIT.
    for sid, ace_type, flags, mask in aces:
        valid_mask = (mask in {READ_AND_EXECUTE, READ_AND_EXECUTE | SYNCHRONIZE}
                      if sid == LOCAL_SERVICE_SID else mask == FULL_CONTROL)
        if ace_type != 0 or flags != expected_flags or not valid_mask:
            raise CredentialError("BROKER_CREDENTIAL_PRIVATE_ACL_REQUIRED")


def _private(path):
    try:
        from setup_drive_credentials import private_directory
        private_directory(path)
        import win32security
        descriptor = win32security.GetFileSecurity(str(path),
            win32security.OWNER_SECURITY_INFORMATION | win32security.DACL_SECURITY_INFORMATION)
        owner = win32security.ConvertSidToStringSid(descriptor.GetSecurityDescriptorOwner())
        dacl = descriptor.GetSecurityDescriptorDacl()
        if dacl is None:
            raise ValueError()
        aces = []
        for index in range(dacl.GetAceCount()):
            header, mask, sid = dacl.GetAce(index)
            aces.append((win32security.ConvertSidToStringSid(sid), header[0], header[1], mask))
        _validate_acl(owner=owner, protected=bool(descriptor.GetSecurityDescriptorControl()[0] & 0x1000),
                      aces=aces, directory=Path(path).is_dir())
    except CredentialError:
        raise
    except Exception:
        raise CredentialError("BROKER_CREDENTIAL_PRIVATE_ACL_REQUIRED") from None


def _read_envelope(path, acl_check):
    value = _path(path)
    acl_check(value.parent)
    acl_check(value)
    if value.stat().st_size > MAX_FILE_BYTES:
        raise CredentialError("BROKER_CREDENTIAL_SIZE")
    with value.open("rb") as stream:
        raw = stream.read(MAX_FILE_BYTES + 1)
    if len(raw) > MAX_FILE_BYTES:
        raise CredentialError("BROKER_CREDENTIAL_SIZE")
    envelope = _json(raw)
    fields = {"contract", "protection", "created_at", "machine_bound", "recovery", "ciphertext_b64"}
    if (not isinstance(envelope, dict) or set(envelope) != fields
            or envelope["contract"] != CONTRACT or envelope["protection"] != PROTECTION
            or envelope["machine_bound"] is not True or envelope["recovery"] != RECOVERY):
        raise CredentialError("BROKER_CREDENTIAL_ENVELOPE")
    _timestamp(envelope["created_at"])
    try:
        encoded = envelope["ciphertext_b64"]
        if not isinstance(encoded, str):
            raise ValueError()
        ciphertext = base64.b64decode(encoded, validate=True)
        if not 32 <= len(ciphertext) <= 20_000 or base64.b64encode(ciphertext).decode("ascii") != encoded:
            raise ValueError()
    except (ValueError, TypeError, binascii.Error):
        raise CredentialError("BROKER_CREDENTIAL_CIPHERTEXT") from None
    return envelope, ciphertext


def inspect(path, *, acl_check=None):
    """Safe storage metadata only; never invokes DPAPI or returns ciphertext."""
    try:
        envelope, _ = _read_envelope(path, acl_check or _private)
        return {key: envelope[key] for key in ("contract", "protection", "created_at", "machine_bound", "recovery")}
    except CredentialError:
        raise
    except Exception:
        raise CredentialError("BROKER_CREDENTIAL_INSPECTION_FAILED") from None


def load(path, *, unprotector=None, acl_check=None):
    """Return in-memory broker credentials; caller must never print the result.

    No caching, token creation, broker request, writes or database connection.
    Injected callbacks are only for isolated synthetic tests, not environment grants.
    """
    clear = None
    try:
        _, ciphertext = _read_envelope(path, acl_check or _private)
        raw = (unprotector or _dpapi_unprotect)(ciphertext)
        if not isinstance(raw, (bytes, bytearray)) or not 1 <= len(raw) <= 12_000:
            raise CredentialError("BROKER_CREDENTIAL_PLAINTEXT_SIZE")
        clear = bytearray(raw)
        return validate_credentials(_json(clear))
    except CredentialError:
        raise
    except Exception:
        raise CredentialError("BROKER_CREDENTIAL_LOAD_FAILED") from None
    finally:
        if clear is not None:
            clear[:] = b"\0" * len(clear)


decrypt_load = load

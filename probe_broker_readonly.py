"""Explicit private broker probe; importing this module performs no I/O.

The public CLI supervises a worker for at most 240 seconds. Only the worker
loads the fixed protected credential file. No DB, ledger, scheduler or order
module is imported. Only the returned/public summary may be printed.
"""
from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta, timezone
import json
import os
from pathlib import Path, PureWindowsPath
import re
import stat
import subprocess
import sys

import broker_credentials
import broker_meritz_readonly as meritz
import broker_meritz_history as meritz_history
import broker_toss_readonly as toss
from broker_readonly_transport import BrokerReadError, ReadOnlySession, SAFE_ERROR_CODES
from installation_paths import DATA_ROOT


CONTRACT = "chronos.broker_readonly_probe.v1"
OUTPUT_ROOT = PureWindowsPath(DATA_ROOT / "record-rehearsals")
DEFAULT_FROM = "2026-10-01"
DEFAULT_TO = "2026-11-20"
SUPERVISOR_SECONDS = 240
_STATUSES = {"NOT_ATTEMPTED", "READS_OBSERVED", "ACCOUNTS_ONLY", "EMPTY", "PARTIAL", "FAILED"}
_PROBE_CODES = {
    "PROBE_ARGUMENTS_INVALID", "PROBE_OUTPUT_PATH", "PROBE_OUTPUT_EXISTS", "PROBE_OUTPUT_LINK",
    "PROBE_OUTPUT_PARENT", "PROBE_WINDOWS_REQUIRED", "PROBE_ACL_FAILED", "PROBE_STORAGE_FAILED",
    "PROBE_RANGE_INVALID", "PROBE_TOSS_ACCOUNT_LIMIT", "PROBE_ACCOUNT_SCHEMA",
    "PROBE_WORKER_TIMEOUT", "PROBE_WORKER_FAILED", "INTERNAL_FAILURE",
}
_SAFE_CODES = _PROBE_CODES | {
    "BROKER_CREDENTIAL_PRIVATE_ACL_REQUIRED", "BROKER_REVIEW_REGISTRATION_FAILED",
    "MERITZ_HISTORY_RANGE", "MERITZ_HISTORY_LIMITS",
    "BROKER_CREDENTIAL_FIELDS", "BROKER_CREDENTIAL_FORMAT", "BROKER_CREDENTIAL_DUPLICATE_FIELD",
    "BROKER_CREDENTIAL_JSON", "BROKER_CREDENTIAL_WINDOWS_REQUIRED", "BROKER_CREDENTIAL_PROTECT_FAILED",
    "BROKER_CREDENTIAL_DECRYPT_FAILED", "BROKER_CREDENTIAL_TIMESTAMP", "BROKER_CREDENTIAL_CIPHERTEXT",
    "BROKER_CREDENTIAL_PATH_MISSING", "BROKER_CREDENTIAL_LINKED_PATH", "BROKER_CREDENTIAL_FIXED_PATH_REQUIRED",
    "BROKER_CREDENTIAL_PATH_REQUIRED", "BROKER_CREDENTIAL_SIZE", "BROKER_CREDENTIAL_ENVELOPE",
    "BROKER_CREDENTIAL_INSPECTION_FAILED", "BROKER_CREDENTIAL_PLAINTEXT_SIZE", "BROKER_CREDENTIAL_LOAD_FAILED",
    "BROKER_PROVIDER", "BROKER_BUDGET", "BROKER_MAC_FORMAT", "BROKER_BUDGET_EXHAUSTED",
    "BROKER_REDIRECT_REFUSED", "BROKER_RESPONSE_SIZE", "BROKER_RESPONSE_SHAPE",
    "BROKER_TRANSPORT_OR_JSON_FAILED", "BROKER_CONNECT_TIMEOUT", "BROKER_READ_TIMEOUT",
    "BROKER_TLS_FAILED", "BROKER_CONNECTION_FAILED", "BROKER_SESSION_CLOSED", "BROKER_AUTH_RESPONSE_INVALID",
    "BROKER_NON_READ_PATH_REFUSED", "BROKER_QUERY_REFUSED", "BROKER_HEADER_REFUSED",
    "BROKER_ACCOUNT_SELECTION_REQUIRED", "TOSS_INVALID_RESPONSE", "TOSS_INVALID_RANGE",
    "TOSS_INVALID_LIMIT", "TOSS_INVALID_ACCOUNT", "TOSS_TIME_LIMIT", "TOSS_PATH_BLOCKED",
    "TOSS_TRANSPORT_FAILED", "TOSS_HTTP_FAILED", "TOSS_ACCOUNT_NOT_AVAILABLE", "TOSS_PAGE_LIMIT",
    "TOSS_ROW_LIMIT", "TOSS_OUTSIDE_REQUESTED_SCOPE", "TOSS_DUPLICATE_ORDER", "TOSS_PAGINATION_INVALID",
    "TRANSPORT_FAILED", "RESPONSE_CONTRACT", "HTTP_STATUS", "BROKER_REJECTED", "DATA_SCHEMA",
    "UNKNOWN_CONTINUATION", "UNSUPPORTED_CONTINUATION", "CONTINUATION_CODE_CONFLICT",
    "CONTINUATION_KEY_INVALID", "CONTINUATION_LOOP", "DUPLICATE_ROW", "PAGE_LIMIT", "ROW_LIMIT",
    "READ_TIME_REGRESSION",
    "FUTURE_SETTLEMENT_UNQUERIED",
}
_SAFE_CODES |= meritz_history.REASON_CODES


class ProbeError(ValueError):
    """Fixed, non-sensitive probe error codes only."""


def _code(value):
    if isinstance(value, str):
        if value in _SAFE_CODES:
            return value
        http = re.fullmatch(r"BROKER_HTTP_([1-5][0-9]{2})(?:_(.+))?", value)
        if http and (http.group(2) is None or http.group(2) in SAFE_ERROR_CODES):
            return value
    return "INTERNAL_FAILURE"


def _exception_code(exc):
    if isinstance(exc, (ProbeError, BrokerReadError, broker_credentials.CredentialError, toss.TossReadonlyError, meritz_history.MeritzHistoryError)):
        return _code(str(exc))
    return "INTERNAL_FAILURE"


def _output_path(value):
    if not isinstance(value, (str, os.PathLike)):
        raise ProbeError("PROBE_OUTPUT_PATH")
    path = PureWindowsPath(value)
    if (not path.is_absolute() or len(path.parts) != len(OUTPUT_ROOT.parts) + 1
            or tuple(part.casefold() for part in path.parts[:-1])
            != tuple(part.casefold() for part in OUTPUT_ROOT.parts)
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,119}", path.name)):
        raise ProbeError("PROBE_OUTPUT_PATH")
    return str(path)


def _range(start, end):
    try:
        if (not isinstance(start, str) or not isinstance(end, str)
                or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", start)
                or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", end)
                or date.fromisoformat(start) > date.fromisoformat(end)):
            raise ValueError()
    except (ValueError, TypeError):
        raise ProbeError("PROBE_RANGE_INVALID") from None


def _no_links(path):
    for part in (path, *path.parents):
        info = part.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise ProbeError("PROBE_OUTPUT_LINK")


def _verify_acl(path, *, protected=False):
    try:
        import win32security
        descriptor = win32security.GetNamedSecurityInfo(
            str(path), win32security.SE_FILE_OBJECT, win32security.DACL_SECURITY_INFORMATION)
        acl = descriptor.GetSecurityDescriptorDacl()
        expected = {"S-1-5-32-544": 0x1F01FF, "S-1-5-18": 0x1F01FF, "S-1-5-19": 0x1200A9}
        if acl is None or protected and not descriptor.GetSecurityDescriptorControl()[0] & 0x1000:
            raise ValueError()
        seen = set()
        for index in range(acl.GetAceCount()):
            ace = acl.GetAce(index)
            sid = win32security.ConvertSidToStringSid(ace[2])
            if ace[0][0] != 0 or sid not in expected or ace[1] != expected[sid]:
                raise ValueError()
            seen.add(sid)
        if seen != set(expected):
            raise ValueError()
    except Exception:
        raise ProbeError("PROBE_ACL_FAILED") from None


class _PrivateWriter:
    """A new direct child only; no overwrite, symlink traversal or parent ACL edits."""
    def __init__(self, *, allow_existing=False):
        self.directory = None
        self.allow_existing = allow_existing

    def __call__(self, output_dir, filename, payload):
        try:
            if os.name != "nt":
                raise ProbeError("PROBE_WINDOWS_REQUIRED")
            folder = Path(_output_path(output_dir))
            if not re.fullmatch(r"[a-z0-9_]+\.json", filename):
                raise ProbeError("PROBE_STORAGE_FAILED")
            if self.directory is None:
                if not folder.parent.is_dir():
                    raise ProbeError("PROBE_OUTPUT_PARENT")
                _no_links(folder.parent)
                if folder.exists():
                    if not self.allow_existing:
                        raise ProbeError("PROBE_OUTPUT_EXISTS")
                else:
                    folder.mkdir()
                    completed = subprocess.run(
                        ["icacls", str(folder), "/inheritance:r", "/grant:r",
                         "*S-1-5-32-544:(OI)(CI)F", "*S-1-5-18:(OI)(CI)F", "*S-1-5-19:(OI)(CI)RX"],
                        capture_output=True, timeout=15, check=False)
                    if completed.returncode:
                        raise ProbeError("PROBE_ACL_FAILED")
                _no_links(folder)
                _verify_acl(folder, protected=True)
                self.directory = folder
            if folder != self.directory:
                raise ProbeError("PROBE_STORAGE_FAILED")
            _no_links(folder)
            _verify_acl(folder, protected=True)
            destination = folder / filename
            # Exclusive creation preserves partial evidence on repeated invocation.
            with destination.open("x", encoding="utf-8", newline="\n") as stream:
                json.dump(payload, stream, ensure_ascii=True, allow_nan=False, sort_keys=True)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            _verify_acl(destination)
        except ProbeError:
            raise
        except Exception:
            raise ProbeError("PROBE_STORAGE_FAILED") from None


def _provider_summary():
    return {"status": "NOT_ATTEMPTED", "read_access_observed": False, "error_codes": [],
            "request_count": 0, "resource_counts": {}, "account_count": 0,
            "selected_account_count": 0, "snapshots_written": 0, "holdings_count": 0,
            "transaction_count": 0, "order_count": 0, "account_selection_required": False, "history_counts": {}}


def _summary(start, end):
    try:
        _range(start, end)
    except ProbeError:
        start, end = DEFAULT_FROM, DEFAULT_TO
    return {"contract": CONTRACT, "status": "FAILED", "read_only": True, "complete": False,
            "settled_cash_certified": False, "historical_coverage_certified": False,
            "db_writes": False, "execution_authority": False,
            "from_date": start, "to_date": end, "error_codes": [],
            "providers": {name: _provider_summary() for name in ("meritz", "toss")}}


def _count(value):
    return value if type(value) is int and 0 <= value <= 1_000_000 else 0


def _public(value, start, end):
    """Whitelist the worker result again; unexpected strings never reach stdout."""
    result = _summary(start, end)
    if not isinstance(value, dict):
        result["error_codes"] = ["INTERNAL_FAILURE"]
        return result
    codes = value.get("error_codes", [])
    result["error_codes"] = sorted({_code(code) for code in codes}) if isinstance(codes, list) else ["INTERNAL_FAILURE"]
    for provider in ("meritz", "toss"):
        item = value.get("providers", {}).get(provider, {}) if isinstance(value.get("providers"), dict) else {}
        if not isinstance(item, dict):
            continue
        clean = result["providers"][provider]
        clean["status"] = item.get("status") if item.get("status") in _STATUSES else "FAILED"
        for name in ("read_access_observed", "account_selection_required"):
            clean[name] = item.get(name) is True
        for name in ("request_count", "account_count", "selected_account_count", "snapshots_written",
                     "holdings_count", "transaction_count", "order_count"):
            clean[name] = _count(item.get(name))
        codes = item.get("error_codes", [])
        clean["error_codes"] = sorted({_code(code) for code in codes}) if isinstance(codes, list) else ["INTERNAL_FAILURE"]
        resources = item.get("resource_counts", {})
        if isinstance(resources, dict):
            for name in ("valuation", "holdings", "currencies"):
                row = resources.get(name)
                if isinstance(row, dict):
                    clean["resource_counts"][name] = {
                        "row_count": _count(row.get("row_count")), "page_count": _count(row.get("page_count")),
                        "status": row.get("status") if row.get("status") in {"COMPLETE", "PARTIAL", "FAILED"} else "FAILED"}
        history = item.get("history_counts", {})
        if isinstance(history, dict):
            for name in ("orders", "transactions", "details"):
                row = history.get(name)
                if isinstance(row, dict):
                    clean["history_counts"][name] = {"row_count": _count(row.get("row_count")),
                        "page_count": _count(row.get("page_count")),
                        "status": row.get("status") if row.get("status") in {"COMPLETE", "PARTIAL", "FAILED"} else "FAILED"}
    observed = any(item["read_access_observed"] for item in result["providers"].values())
    failed = any(item["status"] in {"PARTIAL", "FAILED"} for item in result["providers"].values())
    result["status"] = "PARTIAL" if observed and (failed or result["error_codes"]) else (
        "READS_OBSERVED" if observed else "FAILED")
    return result


class _Recorder:
    def __init__(self, session, provider, directory, write):
        self.session, self.provider, self.directory, self.write = session, provider, directory, write
        self.count, self.errors, self.storage_failed = 0, [], False

    def __call__(self, path, params, *, headers=None):
        if self.storage_failed:
            raise ProbeError("PROBE_STORAGE_FAILED")
        try:
            response = self.session.call(path, params, headers=headers)
        except Exception as exc:
            self.errors.append(_exception_code(exc))
            raise ProbeError(self.errors[-1]) from None
        self.count += 1
        try:
            self.write(self.directory, f"{self.provider}_get_{self.count:03d}.json", {
                "path": path, "params": params,
                "private_account_binding": headers or {}, "response": response})
        except Exception:
            self.storage_failed = True
            self.errors.append("PROBE_STORAGE_FAILED")
            raise ProbeError("PROBE_STORAGE_FAILED") from None
        return response


def run_probe(output_dir, *, from_date=DEFAULT_FROM, to_date=DEFAULT_TO,
              all_toss_accounts=False, include_meritz_history=False, history_to_date=None,
              load=None, session_factory=None, write=None):
    """Explicit worker operation with injectable, synthetic-only test boundaries.

    ``load(path)`` returns in-memory credentials; ``write(dir, name, payload)``
    receives private evidence. The returned object contains only safe counters.
    """
    result = _summary(from_date, to_date)
    credentials = None
    writer = write or _PrivateWriter()
    storage_failed = False

    def write(directory, filename, payload):
        nonlocal storage_failed
        try:
            return writer(directory, filename, payload)
        except Exception as exc:
            storage_failed = True
            code = _exception_code(exc) if isinstance(exc, ProbeError) else "PROBE_STORAGE_FAILED"
            raise ProbeError(code) from None
    try:
        directory = _output_path(output_dir)
        _range(from_date, to_date)
        if type(all_toss_accounts) is not bool or type(include_meritz_history) is not bool:
            raise ProbeError("PROBE_ARGUMENTS_INVALID")
        if include_meritz_history:
            history_end = history_to_date or min(to_date, datetime.now(timezone(timedelta(hours=9))).date().isoformat())
            _range(from_date, history_end)
        write(directory, "probe_started.json", {"contract": CONTRACT, "read_only": True,
              "started_at": datetime.now(timezone.utc).isoformat(), "complete": False,
              "limits_per_provider": {"seconds": 90, "calls": 20, "response_bytes": 4_000_000}})
        credentials = (load or broker_credentials.load)(broker_credentials.credential_path())
        for provider in ("meritz", "toss"):
            summary = result["providers"][provider]
            session = recorder = None
            try:
                session = (session_factory or ReadOnlySession)(provider, credentials[provider],
                    max_calls=20, max_total_bytes=4_000_000, max_seconds=90.0)
                recorder = _Recorder(session, provider, directory, write)
                if provider == "meritz":
                    snapshot = meritz.collect_snapshot(recorder, max_pages=5)
                    write(directory, "meritz_snapshot.json", snapshot)
                    source = meritz.summarize_snapshot(snapshot)
                    summary.update(status="READS_OBSERVED" if source["status"] == "COMPLETE" else source["status"],
                                   read_access_observed=source["read_access_observed"], snapshots_written=1)
                    for name, item in source["resources"].items():
                        summary["resource_counts"][name] = {key: item[key] for key in ("row_count", "page_count", "status")}
                        summary["error_codes"].extend(item["reason_codes"])
                    if include_meritz_history:
                        history = meritz_history.collect_history(recorder, from_date=from_date,
                            to_date=history_end, max_pages=5, max_details=5)
                        write(directory, "meritz_history.json", history)
                        for name, item in history["summary"]["resources"].items():
                            summary["history_counts"][name] = {key: item[key] for key in ("row_count", "page_count", "status")}
                            summary["error_codes"].extend(item["reason_codes"])
                        if history["summary"]["status"] != "COMPLETE":
                            summary["status"] = "PARTIAL" if summary["read_access_observed"] else "FAILED"
                else:
                    discovery = toss.discover_accounts(recorder, max_seconds=30.0)
                    write(directory, "toss_discovery.json", discovery)
                    accounts = discovery["accounts"]
                    summary.update(account_count=len(accounts), read_access_observed=True)
                    available = [row for row in accounts if row["accountType"] == "BROKERAGE"]
                    if not all_toss_accounts:
                        summary.update(status="ACCOUNTS_ONLY", account_selection_required=bool(available))
                    elif len(available) > 5:
                        raise ProbeError("PROBE_TOSS_ACCOUNT_LIMIT")
                    else:
                        summary["selected_account_count"] = len(available)
                        bindings = [{"alias": f"T{index:02d}", "account_seq": row["accountSeq"]}
                                    for index, row in enumerate(available, 1)]
                        write(directory, "account_bindings.json", {"binding_scope": "THIS_PROBE_ONLY",
                              "meritz": {"alias": "M", "identity": "CREDENTIAL_BOUND_UNVERIFIED"}, "toss": bindings})
                        summary["status"] = "EMPTY" if not available else "READS_OBSERVED"
                        for index, row in enumerate(available, 1):
                            snapshot = toss.collect_snapshot(recorder, account_seq=row["accountSeq"],
                                from_date=from_date, to_date=to_date, max_pages=5, max_seconds=90.0)
                            write(directory, f"toss_t{index:02d}_snapshot.json", snapshot)
                            summary["snapshots_written"] += 1
                            source = snapshot["summary"]
                            summary["holdings_count"] += _count(source["holdings_count"])
                            summary["transaction_count"] += _count(source["transaction_count"])
                            summary["order_count"] += sum(_count(v) for v in source["order_counts"].values())
                            summary["error_codes"].extend(source["issues"])
                            if not source["requested_scope_complete"]:
                                summary["status"] = "PARTIAL"
                            if recorder.errors:
                                break
                if recorder.storage_failed:
                    raise ProbeError("PROBE_STORAGE_FAILED")
            except Exception as exc:
                summary["status"] = "PARTIAL" if summary["read_access_observed"] else "FAILED"
                summary["error_codes"].append(_exception_code(exc))
            finally:
                if recorder is not None:
                    summary["request_count"] = recorder.count
                    summary["error_codes"].extend(recorder.errors)
                if session is not None:
                    try:
                        session.close()
                    except Exception:
                        summary["error_codes"].append("INTERNAL_FAILURE")
            if storage_failed:
                raise ProbeError("PROBE_STORAGE_FAILED")
        result = _public(result, from_date, to_date)
        write(directory, "probe_result.json", result)
    except Exception as exc:
        result["error_codes"].append(_exception_code(exc))
    finally:
        if isinstance(credentials, dict):
            credentials.clear()
    return _public(result, from_date, to_date)


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ProbeError("PROBE_ARGUMENTS_INVALID")


def main(argv=None):
    """Supervisor entry; no credentials are passed through argv or environment."""
    start, end = DEFAULT_FROM, DEFAULT_TO
    attempt = None
    try:
        parser = _Parser(description="Read broker evidence into a new protected rehearsal child.")
        parser.add_argument("--output-dir", required=True)
        parser.add_argument("--from-date", default=DEFAULT_FROM)
        parser.add_argument("--to-date", default=DEFAULT_TO)
        parser.add_argument("--all-toss-accounts", action="store_true")
        parser.add_argument("--include-meritz-history", action="store_true")
        parser.add_argument("--history-to-date")
        parser.add_argument("--register-review", action="store_true")
        parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
        args = parser.parse_args(argv)
        if args.history_to_date and not args.include_meritz_history:
            raise ProbeError("PROBE_ARGUMENTS_INVALID")
        directory = _output_path(args.output_dir)
        _range(args.from_date, args.to_date)
        start, end = args.from_date, args.to_date
        if args.worker:
            result = run_probe(directory, from_date=start, to_date=end, all_toss_accounts=args.all_toss_accounts,
                include_meritz_history=args.include_meritz_history, history_to_date=args.history_to_date)
        else:
            if args.register_review:
                from broker_review_store import begin_attempt
                attempt = begin_attempt(directory)
            command = [sys.executable, "-X", "utf8", str(Path(__file__).resolve()), "--worker",
                       "--output-dir", directory, "--from-date", start, "--to-date", end]
            if args.all_toss_accounts:
                command.append("--all-toss-accounts")
            if args.include_meritz_history:
                command.append("--include-meritz-history")
            if args.history_to_date:
                command.extend(("--history-to-date", args.history_to_date))
            env_names = {"SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PATH", "PATHEXT", "COMSPEC", "USERPROFILE"}
            environment = {key: value for key, value in os.environ.items() if key.upper() in env_names}
            try:
                completed = subprocess.run(command, capture_output=True, text=True, encoding="utf-8",
                                           timeout=SUPERVISOR_SECONDS, check=False, env=environment)
                if len(completed.stdout) > 64_000:
                    raise ProbeError("PROBE_WORKER_FAILED")
                result = _public(json.loads(completed.stdout), start, end)
                if completed.returncode not in (0, 1, 2):
                    result["error_codes"].append("PROBE_WORKER_FAILED")
            except subprocess.TimeoutExpired:
                result = _summary(start, end)
                result["error_codes"] = ["PROBE_WORKER_TIMEOUT"]
                try:
                    _PrivateWriter(allow_existing=True)(directory, "probe_timeout.json", result)
                except Exception as exc:
                    result["error_codes"].append(_exception_code(exc))
    except Exception as exc:
        result = _summary(start, end)
        result["error_codes"] = [_exception_code(exc)]
    if attempt is not None:
        try:
            from broker_review_store import finish_attempt
            finish_attempt(attempt, result)
        except Exception:
            result["error_codes"].append("BROKER_REVIEW_REGISTRATION_FAILED")
    result = _public(result, start, end)
    print(json.dumps(result, ensure_ascii=True, sort_keys=True))
    return 2 if result["status"] == "FAILED" else (1 if result["status"] == "PARTIAL" else 0)


if __name__ == "__main__":
    raise SystemExit(main())

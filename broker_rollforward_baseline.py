"""Rebuild a verified historical baseline from caller-pinned private archives."""
from datetime import timedelta
from pathlib import Path
import re

from broker_collection_plan import HISTORY_DATE_BASIS, _day
from broker_collection_review import _instant
import broker_collection_state as state
from broker_fx_review import _project_history
from broker_history_projection import _reference, parse_meritz_stock_master, project_meritz, project_toss
from broker_meritz_history import PATHS, _order as _meritz_order, _transaction as _meritz_transaction
from broker_review_store import OUTPUT_ROOT
from broker_rollforward_sources import _verify_toss_account
from broker_toss_readonly import _order as _toss_order, _transaction as _toss_transaction
from installation_paths import relocated_path
from probe_broker_fx_readonly import verify_review
from run_broker_collection import account_scope_pin, source_scope_pin


ARCHIVE_KEYS = frozenset({"meritz_history", "toss_history", "meritz_fx", "toss_fx", "meritz_stock_master"})
_MASTER_FILE = "official_meritz_overseas_stock_master.mst"
_MERITZ_CONTRACT = "chronos.private_meritz_partitioned_history.v1"
_TOSS_CONTRACT = "chronos.private_period_history_probe.v1"
_TOSS_MANIFEST = "chronos.private_period_history_manifest.v1"
_TX_PATH = "/api/v1/transactions"
_ORDER_PATH = "/api/v1/orders"
_MAX_FILES, _MAX_TOTAL_BYTES, _MAX_MEMBER_BYTES = 200, 64_000_000, 20_000_000


def _folder(entry, *, stock_master=False):
    keys = {"folder", "sha256"}
    if not stock_master:
        keys.add("account_scope_sha256")
    if type(entry) is not dict or set(entry) != keys or type(entry["folder"]) is not str:
        raise ValueError("ROLLFORWARD_ARCHIVE_CONFIG")
    path = Path(entry["folder"])
    if (not path.is_absolute() or ".." in path.parts
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,119}", path.name)):
        raise ValueError("ROLLFORWARD_ARCHIVE_PATH")
    pin = state._pin(entry["sha256"])
    parent = relocated_path(path.parent)
    if parent != OUTPUT_ROOT:
        raise ValueError("ROLLFORWARD_ARCHIVE_PATH")
    return state._root(parent / path.name, private=True), pin


def _pinned_archive(folder, manifest_name, pin, contract):
    manifest_raw = state._read_bound(folder / manifest_name, limit=65_536, inherited=True)
    if state._hash(manifest_raw) != pin:
        raise ValueError("ROLLFORWARD_ARCHIVE_PIN")
    manifest = state._parse(manifest_raw)
    files = manifest["files"]
    if (manifest["contract"] != contract or manifest["financial_import_allowed"] is not False
            or type(files) is not dict or not 1 <= len(files) <= _MAX_FILES
            or manifest_name in files or {path.name for path in folder.iterdir()} != set(files) | {manifest_name}):
        raise ValueError("ROLLFORWARD_ARCHIVE_MANIFEST")
    data, total = {}, 0
    for name, item in files.items():
        if (not re.fullmatch(r"[a-z0-9_]+\.json", name) or set(item) != {"bytes", "sha256"}
                or type(item["bytes"]) is not int or not 1 <= item["bytes"] <= _MAX_MEMBER_BYTES):
            raise ValueError("ROLLFORWARD_ARCHIVE_MEMBER")
        total += item["bytes"]
        if total > _MAX_TOTAL_BYTES:
            raise ValueError("ROLLFORWARD_ARCHIVE_SIZE")
        raw = state._read_bound(folder / name, limit=item["bytes"], inherited=True)
        if len(raw) != item["bytes"] or state._hash(raw) != state._pin(item["sha256"]):
            raise ValueError("ROLLFORWARD_ARCHIVE_MEMBER")
        data[name] = raw
    return manifest, data


def _verify_result(result, contract, provider, start, through):
    end = _day(result["to_date"])
    if (result["contract"] != contract or result["provider"] != provider
            or result["read_only"] is not True or result["db_writes"] is not False
            or result["financial_import_allowed"] is not False or _day(result["from_date"]) != start
            or not through <= end <= through + timedelta(days=1)):
        raise ValueError("ROLLFORWARD_ARCHIVE_SCOPE")
    return end


def _clip_rows(rows, start, end, through, *, fx=False):
    days = [_day(row["day"] if fx else row["day_candidates"][0]) for row in rows]
    if any(not start <= day <= end for day in days):
        raise ValueError("ROLLFORWARD_ARCHIVE_ROW_SCOPE")
    return [row for row, day in zip(rows, days) if day <= through]


def _window(scope, first, last, observed, manifest, evidence, rows):
    return {"scope": scope, "date_basis": HISTORY_DATE_BASIS[scope["resource"]],
            "from_day": first.isoformat(), "to_day": last.isoformat(), "status": "COMPLETE",
            "observed_at": observed.isoformat(), "manifest_sha256": manifest,
            "evidence_ref": evidence, "row_count": len(rows), "rows": rows}


def _meritz_history(folder, pin, scopes, start, through, symbols, *, native_transactions=None):
    _, data = _pinned_archive(folder, "partition_manifest.json", pin, _MERITZ_CONTRACT)
    result = state._parse(data["partition_result.json"])
    end = _verify_result(result, _MERITZ_CONTRACT, "meritz", start, through)
    observed = _instant(result["finished_at"])
    if set(result["coverage"]) != {"transactions", "orders"} or result["pending_windows"]:
        raise ValueError("ROLLFORWARD_ARCHIVE_COVERAGE")
    windows = []
    for name, resource in (("transactions", "meritz.transactions"), ("orders", "meritz.overseas_orders")):
        coverage = result["coverage"][name]
        attempts = sorted((entry for entry in result["attempts"]
                           if entry["resource"] == name and entry["status"] == "COMPLETE"),
                          key=lambda entry: _day(entry["from_date"]))
        if coverage["status"] != "COMPLETE" or coverage["gaps"] or coverage["complete_windows"] != len(attempts):
            raise ValueError("ROLLFORWARD_ARCHIVE_COVERAGE")
        cursor, count = start, 0
        for attempt in attempts:
            first, last = _day(attempt["from_date"]), _day(attempt["to_date"])
            raw = data[attempt["evidence_file"]]
            entry = state._parse(raw)
            evidence = state._hash(raw)
            report = entry["result"]
            rows = report["rows"]
            if (first != cursor or not first <= last <= end
                    or any(entry.get(key) != val for key, val in attempt.items())
                    or report["status"] != "COMPLETE" or report["path"] != PATHS[name]
                    or report["row_count"] != len(rows) or attempt["row_count"] != len(rows)):
                raise ValueError("ROLLFORWARD_ARCHIVE_COVERAGE")
            count += len(rows)
            cursor = last + timedelta(days=1)
            is_order = name == "orders"
            validate = _meritz_order if is_order else _meritz_transaction
            for row in rows:
                validate(row, first, last)
            projected = project_meritz([] if is_order else rows, rows if is_order else [], symbols, source_pin=evidence)
            clipped = _clip_rows(projected, first, last, through)
            if first <= through:
                windows.append(_window(scopes[resource], first, min(last, through), observed, pin, evidence, clipped))
                if native_transactions is not None and not is_order:
                    native_transactions[evidence] = rows
        if cursor != end + timedelta(days=1) or count != coverage["row_count"]:
            raise ValueError("ROLLFORWARD_ARCHIVE_COVERAGE")
    return windows


def _toss_history(folder, pin, scopes, start, through, credential_sha256, *, native_transactions=None):
    manifest, data = _pinned_archive(folder, "history_manifest.json", pin, _TOSS_MANIFEST)
    result = state._parse(data["history_result.json"])
    end = _verify_result(result, _TOSS_CONTRACT, "toss", start, through)
    observed = _instant(result["finished_at"])
    raw = data["toss_snapshot.json"]
    snapshot_wrapper = state._parse(raw)
    if (_verify_result(snapshot_wrapper, _TOSS_CONTRACT, "toss", start, through) != end
            or any(manifest[key] != result[key] for key in ("provider", "from_date", "to_date"))):
        raise ValueError("ROLLFORWARD_ARCHIVE_SCOPE")
    snapshot = snapshot_wrapper["snapshot"]
    summary = snapshot["summary"]
    names = {"transactions", "CLOSED", "OPEN"}
    if (snapshot["broker"] != "TOSS" or snapshot["read_only"] is not True
            or summary["pagination_complete"] is not True or summary["financial_import_allowed"] is not False
            or summary["history_complete"] != dict.fromkeys(names, True)
            or summary["scope"] != {"from": start.isoformat(), "to": end.isoformat(),
                                    "orders_date_basis": "KST_ORDERED_AT",
                                    "transactions_date_basis": "KST_SETTLEMENT_DATE"}
            or set(result["resources"]) != names
            or any(item["status"] != "COMPLETE" for item in result["resources"].values())):
        raise ValueError("ROLLFORWARD_ARCHIVE_COVERAGE")
    _verify_toss_account(snapshot["private_scope"]["account_seq"], scopes["toss.transactions"], credential_sha256)
    gathered = {"transactions": [], "CLOSED": [], "OPEN": []}
    next_cursors, completed = {}, set()
    for response in snapshot["raw_responses"]:
        path, params = response["path"], response["params"]
        if path not in {_TX_PATH, _ORDER_PATH}:
            continue
        if (response["http_status"] != 200
                or (params["from"], params["to"]) != (start.isoformat(), end.isoformat())):
            raise ValueError("ROLLFORWARD_ARCHIVE_COVERAGE")
        if path == _TX_PATH:
            if "transactionTypes" in params:
                raise ValueError("ROLLFORWARD_ARCHIVE_COVERAGE")
            name, field, validate = "transactions", "transactions", _toss_transaction
        else:
            name, field, validate = params["status"], "orders", _toss_order
        page = response["data"]["result"]
        rows, more, next_cursor = page[field], page["hasNext"], page["nextCursor"]
        if (name not in names or name in completed or params.get("cursor") != next_cursors.get(name)
                or type(rows) is not list or type(more) is not bool
                or (more and (name == "OPEN" or not isinstance(next_cursor, str) or not next_cursor))
                or (not more and next_cursor is not None)):
            raise ValueError("ROLLFORWARD_ARCHIVE_COVERAGE")
        next_cursors[name] = next_cursor
        if not more:
            completed.add(name)
        for row in rows:
            validate(row)
        gathered[name].extend(rows)
    if completed != names or any(len(rows) != result["resources"][name]["row_count"] for name, rows in gathered.items()):
        raise ValueError("ROLLFORWARD_ARCHIVE_COVERAGE")
    evidence = state._hash(raw)
    projected = project_toss(gathered["transactions"], [], source_pin=evidence)
    rows = _clip_rows(projected, start, end, through)
    orders = project_toss([], gathered["CLOSED"], source_pin=evidence)
    if native_transactions is not None:
        native_transactions[evidence] = [
            row for row in gathered["transactions"] if row["settlementDate"] <= through.isoformat()
        ]
    return _window(scopes["toss.transactions"], start, through, observed, pin, evidence, rows), _clip_rows(orders, start, end, end)


def _fx_history(provider, folder, pin, scope, start, through, credential_sha256):
    verified = verify_review(folder, pin, include_history=True)
    end = _verify_result(verified, "chronos.broker_fx_probe.v1", provider, start, through)
    history = verified["history"]
    if provider == "toss":
        _verify_toss_account(history["private_scope"]["account_seq"], scope, credential_sha256)
    status, rows = _project_history(provider, start.toordinal(), end.toordinal(), history)
    if status != "COMPLETE" or verified["status"] != status or verified["row_count"] != len(rows):
        raise ValueError("ROLLFORWARD_ARCHIVE_COVERAGE")
    evidence = state._hash(state._read_bound(folder / "fx_history.json", limit=_MAX_MEMBER_BYTES, inherited=True))
    manifest = state._read_bound(folder / "fx_manifest.json", limit=65_536, inherited=True)
    if state._hash(manifest) != pin or state._parse(manifest)["files"]["fx_history.json"]["sha256"] != evidence:
        raise ValueError("ROLLFORWARD_ARCHIVE_PIN")
    rows = [{**row, "evidence_ref": _reference(evidence, scope["resource"], index)} for index, row in enumerate(rows)]
    return _window(scope, start, through, _instant(verified["finished_at"]), pin, evidence,
                   _clip_rows(rows, start, end, through, fx=True))


def load_baseline(archives, *, expected_scopes, from_day, through_day, credential_sha256):
    """Read the approved private baseline without consulting live broker keys."""
    try:
        start, through = _day(from_day), _day(through_day)
        if start > through or (through - start).days > 5 * 366 or set(archives) != ARCHIVE_KEYS:
            raise ValueError("ROLLFORWARD_ARCHIVE_SCOPE")
        state._pin(credential_sha256)
        resources = {"meritz_history": ("meritz.transactions", "meritz.overseas_orders"),
                     "toss_history": ("toss.transactions",), "meritz_fx": ("meritz.fx",), "toss_fx": ("toss.fx",)}
        bound = {}
        for name, group in resources.items():
            entry = archives[name]
            account = state._pin(entry["account_scope_sha256"])
            if any(expected_scopes[resource] != {"resource": resource, "account_scope_sha256": account,
                                                 "source_sha256": source_scope_pin(resource)} for resource in group):
                raise ValueError("ROLLFORWARD_ARCHIVE_ACCOUNT")
            if name.startswith("meritz_") and account != account_scope_pin("meritz", credential_sha256):
                raise ValueError("ROLLFORWARD_ARCHIVE_ACCOUNT")
            bound[name] = _folder(entry)

        master_folder, master_pin = _folder(archives["meritz_stock_master"], stock_master=True)
        master_raw = state._read_bound(master_folder / _MASTER_FILE, limit=3_000_000, inherited=True)
        if state._hash(master_raw) != master_pin:
            raise ValueError("ROLLFORWARD_ARCHIVE_PIN")
        symbols = parse_meritz_stock_master(master_raw)
        windows = _meritz_history(*bound["meritz_history"], expected_scopes, start, through, symbols)
        toss_window, orders = _toss_history(*bound["toss_history"], expected_scopes, start, through, credential_sha256)
        windows.append(toss_window)
        for provider in ("meritz", "toss"):
            name = provider + "_fx"
            windows.append(_fx_history(provider, *bound[name], expected_scopes[provider + ".fx"], start, through,
                                       credential_sha256))
        return {"windows": windows, "toss_closed_orders": orders, "meritz_symbols": symbols}
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError):
        raise ValueError("ROLLFORWARD_BASELINE_UNAVAILABLE") from None

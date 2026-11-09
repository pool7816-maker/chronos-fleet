"""Read the protected collection chain for an incremental history review."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import re

from broker_collection_plan import HISTORY_DATE_BASIS, KST, _day
from broker_collection_review import _instant, _run_windows
from broker_collection_sources import PARTITION_CONTRACT, _window
import broker_collection_state as state
from broker_fx_review import _project_history
from broker_history_projection import _reference, project_meritz, project_toss
from broker_meritz_history import PATHS, _order, _transaction as _meritz_transaction
from broker_service_storage import EVIDENCE_ROOT, STATE_ROOT
from broker_toss_readonly import _transaction as _toss_transaction
from run_broker_collection import account_scope_pin, source_scope_pin


MAX_RUNS = 128
MAX_ROWS = 50_000


def _verify_toss_account(account, scope, credential_sha256):
    if (type(account) is not str or re.fullmatch(r"0|[1-9][0-9]{0,18}", account) is None
            or int(account) >= 2**63
            or scope["account_scope_sha256"] != account_scope_pin("toss", credential_sha256, account_seq=account)):
        raise ValueError("ROLLFORWARD_ACCOUNT")


def _project_rows(resource, source, start, end, pin, scope, credential_pin, symbols):
    provider, kind = resource.split(".")
    if provider == "toss":
        private_scope = source["private_scope"]
        _verify_toss_account(private_scope["account_seq"], scope, credential_pin)
        if (private_scope["from_date"], private_scope["to_date"]) != (start.isoformat(), end.isoformat()):
            raise ValueError("ROLLFORWARD_SCOPE")
    elif scope["account_scope_sha256"] != account_scope_pin(provider, credential_pin):
        raise ValueError("ROLLFORWARD_SCOPE")

    if kind == "fx":
        status, rows = _project_history(provider, start.toordinal(), end.toordinal(), source)
        if status != "COMPLETE":
            raise ValueError("ROLLFORWARD_STATUS")
        return [{**row, "evidence_ref": _reference(pin, resource, index)} for index, row in enumerate(rows)]

    rows = source["rows"]
    summary = source.get("summary", source)
    if (not isinstance(rows, list) or type(summary["row_count"]) is not int
            or len(rows) != summary["row_count"] or len(rows) > MAX_ROWS or summary["status"] != "COMPLETE"):
        raise ValueError("ROLLFORWARD_ROWS")
    if provider == "toss":
        if (source["broker"] != "TOSS" or source["read_only"] is not True
                or summary["financial_import_allowed"] is not False
                or summary["pagination_complete"] is not True or summary["transaction_type_filter"] is not None
                or summary["date_basis"] != HISTORY_DATE_BASIS[resource]):
            raise ValueError("ROLLFORWARD_STATUS")
        for row in rows:
            _toss_transaction(row)
        return project_toss(rows, [], source_pin=pin)

    name = "orders" if kind == "overseas_orders" else "transactions"
    if source["path"] != PATHS[name] or source["read_access_observed"] is not True:
        raise ValueError("ROLLFORWARD_STATUS")
    if name == "orders":
        for row in rows:
            _order(row, start, end)
        return project_meritz([], rows, symbols, source_pin=pin)
    for row in rows:
        _meritz_transaction(row, start, end)
    return project_meritz(rows, [], symbols, source_pin=pin)


def _complete_rows(resource, source, window, pin, credential_pin, symbols):
    if source.get("contract") == PARTITION_CONTRACT:
        segments = [(part["from_day"], part["to_day"], part["result"]) for part in source["segments"]]
    else:
        segments = [(window["from_day"], window["to_day"], source)]
    rows = []
    for first, last, data in segments:
        start, end = _day(first), _day(last)
        # The parent evidence file contains every partition. Scope each row
        # reference to its exact slice and original ordinal within that slice.
        slice_pin = _reference(pin, resource, [first, last])
        projected = _project_rows(resource, data, start, end, slice_pin, window["scope"], credential_pin, symbols)
        if any(not start <= _day(row["day"] if resource.endswith(".fx") else row["day_candidates"][0]) <= end
               for row in projected):
            raise ValueError("ROLLFORWARD_ROW_SCOPE")
        rows.extend(projected)
    return rows


def load_daily_windows(*, state_root=STATE_ROOT, evidence_root=EVIDENCE_ROOT, now=None,
                       prior_pointer_sha256=None, max_runs=MAX_RUNS, meritz_symbols=None):
    """Return newest-first verified windows and an explicit chain traversal result.

    Failed/partial windows expose their observed row count and original window
    pin, without presenting any of those rows as complete coverage. Reads never
    consult credentials or the network. The existing collector's current pointer
    and its predecessors are the only collection evidence admitted.
    """
    try:
        if type(max_runs) is not int or not 1 <= max_runs <= MAX_RUNS:
            raise ValueError("ROLLFORWARD_LIMIT")
        if prior_pointer_sha256 is not None:
            state._pin(prior_pointer_sha256)
        now = datetime.now(timezone.utc) if now is None else now
        if now.utcoffset() is None:
            raise ValueError("ROLLFORWARD_TIME")
        newer = now.astimezone(KST)
        root = state._root(state_root, private=True)
        seed = root / "seed.json"
        seed_pin = state._hash(state._read_bound(seed, limit=state._MAX_SEED))
        credential_pin, requests = state._load_seed(seed, seed_pin, root)
        scopes = {item["scope"]["resource"]: item["scope"] for item in requests}
        if len(scopes) != len(requests):
            raise ValueError("ROLLFORWARD_SCOPE")
        floors = {item["scope"]["resource"]: _day(item["checkpoint"]["coverage_start"])
                  for item in requests if item["checkpoint"] is not None}
        if any(scope["source_sha256"] != source_scope_pin(resource) for resource, scope in scopes.items()):
            raise ValueError("ROLLFORWARD_SCOPE")
        pointer_raw = state._read_pointer(root)
        current_pin = None if pointer_raw is None else state._hash(pointer_raw)
        seen, windows = set(), []
        runs, total_rows = 0, 0
        latest_through = None
        while pointer_raw is not None:
            pointer = state._parse_pointer(pointer_raw, seed_pin)
            if state._hash(pointer_raw) == prior_pointer_sha256 or runs == max_runs:
                break
            name = pointer["run_folder"]
            if name in seen:
                raise ValueError("ROLLFORWARD_CHAIN")
            seen.add(name)
            runs += 1
            manifest_pin = pointer["manifest_sha256"]
            result, previous, files = state._bundle(
                Path(evidence_root) / name, evidence_root, manifest_pin, seed_pin)
            finished, planned = _instant(result["finished_at"]), _instant(result["plan"]["planned_at"])
            if not planned <= finished <= newer:
                raise ValueError("ROLLFORWARD_TIME")
            newer = finished
            next_requests = state._requests(result["next_requests"])
            state._same_scopes(requests, next_requests)
            if latest_through is None:
                latest_through = {item["scope"]["resource"]: item["checkpoint"]["last_covered_day"]
                                  for item in next_requests if item["checkpoint"] is not None}
            for resource, observed, source, window, pin in _run_windows(result, files, name, scopes, finished):
                if resource not in HISTORY_DATE_BASIS:
                    continue
                _, start, end = _window(window)
                if not floors[resource] <= start <= end <= planned.date() - timedelta(days=1):
                    raise ValueError("ROLLFORWARD_WINDOW")
                rows = []
                if observed["status"] == "COMPLETE":
                    rows = _complete_rows(resource, source, window, pin, credential_pin, meritz_symbols or {})
                    total_rows += len(rows)
                    if len(rows) != observed["row_count"] or total_rows > MAX_ROWS:
                        raise ValueError("ROLLFORWARD_ROWS")
                windows.append({
                    "scope": window["scope"], "date_basis": window["date_basis"],
                    "from_day": window["from_day"], "to_day": window["to_day"], "status": observed["status"],
                    "observed_at": observed["stored_at"] or observed["attempt_at"], "rows": rows,
                    "manifest_sha256": manifest_pin, "row_count": observed["row_count"],
                    "evidence_ref": pin or state._hash(files[state.RESULT_NAME]),
                })
            pointer_raw = previous
        stopped_at = None if pointer_raw is None else state._hash(pointer_raw)
        reached = stopped_at == prior_pointer_sha256
        return {"seed_sha256": seed_pin, "credential_sha256": credential_pin, "scopes": scopes,
                "current_pointer_sha256": current_pin, "latest_through": latest_through,
                "reached_prior": reached, "chain_limited": pointer_raw is not None and not reached, "windows": windows}
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError):
        raise ValueError("ROLLFORWARD_EVIDENCE_UNAVAILABLE") from None

"""Pure broker collection plans and historical coverage checkpoint decisions.

The caller supplies independently pinned account/source scopes, approved seeds
and verified collector receipts. A complete read only covers the declared date
basis and query scope. This module does not call a broker, read or save files,
or certify that broker observations are settled cash or ledger facts.
"""
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
import re
from types import MappingProxyType

from research_observations import digest


PLAN = "chronos.broker_collection_plan.v1"
CHECKPOINT = "chronos.broker_collection_checkpoint.v1"
COMPLETION = "chronos.broker_collection_completion.v1"
KST = timezone(timedelta(hours=9))
OVERLAP_DAYS = 7
MAX_WINDOW_DAYS = 31
MAX_WINDOWS_PER_RUN = 9
MAX_SCOPES = 128

HISTORY_DATE_BASIS = MappingProxyType({
    "meritz.transactions": "BROKER_TRANSACTION_DATE",
    "meritz.fx": "BROKER_TRANSACTION_DATE",
    "meritz.overseas_orders": "ORDER_DATE",
    "toss.transactions": "KST_SETTLEMENT_DATE",
    "toss.fx": "KST_SETTLEMENT_DATE",
})
SNAPSHOT_RESOURCES = frozenset({
    "meritz.holdings", "meritz.cash", "toss.holdings", "toss.cash",
})


class BrokerCollectionPlanError(ValueError):
    """Fixed contract errors that omit account and source data."""


def _fields(value, *fields):
    if type(value) is not dict or set(value) != set(fields):
        raise BrokerCollectionPlanError("SCHEMA")


def _sha(value):
    if type(value) is not str or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise BrokerCollectionPlanError("SHA_REQUIRED")
    return value


def _pin(value, expected):
    _sha(expected)
    try:
        actual = digest(value)
    except (ValueError, TypeError, RecursionError, UnicodeError):
        raise BrokerCollectionPlanError("SCHEMA") from None
    if actual != expected:
        raise BrokerCollectionPlanError("PIN_MISMATCH")


def _day(value):
    try:
        if type(value) is str and len(value) == 10:
            parsed = date.fromisoformat(value)
            if parsed.isoformat() == value:
                return parsed
    except ValueError:
        pass
    raise BrokerCollectionPlanError("DATE")


def _kst(now):
    try:
        if type(now) is datetime and now.utcoffset() is not None:
            result = now.astimezone(KST)
            if result.date() > date.min:
                return result
    except (ValueError, OverflowError, TypeError):
        pass
    raise BrokerCollectionPlanError("CLOCK")


def _instant(value):
    try:
        if type(value) is str and len(value) <= 40:
            parsed = datetime.fromisoformat(value)
            if parsed.isoformat() == value:
                return _kst(parsed)
    except ValueError:
        pass
    raise BrokerCollectionPlanError("CLOCK")


def _limit(value, upper):
    if type(value) is not int or not 1 <= value <= upper:
        raise BrokerCollectionPlanError("LIMIT")


def _scope(value):
    _fields(value, "resource", "account_scope_sha256", "source_sha256")
    resource = value["resource"]
    if type(resource) is not str or (
            resource not in HISTORY_DATE_BASIS and resource not in SNAPSHOT_RESOURCES):
        raise BrokerCollectionPlanError("RESOURCE")
    return resource, _sha(value["account_scope_sha256"]), _sha(value["source_sha256"])


def _read_checkpoint(value, expected, scope, latest):
    _fields(value, "contract", "scope", "coverage_start", "last_covered_day",
            "evidence_sha256", "previous_checkpoint_sha256", "plan_sha256", "completion_sha256")
    if value["contract"] != CHECKPOINT or _scope(value["scope"]) != _scope(scope):
        raise BrokerCollectionPlanError("CHECKPOINT_SCOPE")
    start = _day(value["coverage_start"])
    last = None if value["last_covered_day"] is None else _day(value["last_covered_day"])
    _sha(value["evidence_sha256"])
    lineage = (value["previous_checkpoint_sha256"], value["plan_sha256"],
               value["completion_sha256"])
    if any(pin is not None for pin in lineage):
        for pin in lineage:
            _sha(pin)
        if last is None:
            raise BrokerCollectionPlanError("CHECKPOINT_COVERAGE")
    if (start - latest).days > 1 or (last is not None and not start <= last <= latest):
        raise BrokerCollectionPlanError("CHECKPOINT_COVERAGE")
    _pin(value, expected)
    return start, last


def _history_window(scope, prior_sha, start, last, latest, days):
    if start > latest:
        return None
    mode, first = "CATCH_UP", start
    if last is not None:
        overlap = min(OVERLAP_DAYS, (last - start).days + 1)
        gap = (latest - last).days
        if not gap:
            mode = "OVERLAP"
            first = last - timedelta(days=min(overlap, days) - 1)
        else:
            # Reserve the budget for the uncovered dates before rereading recent dates.
            overlap = min(overlap, max(0, days - gap))
            first = last + timedelta(days=1 - overlap)
    end = first + timedelta(days=min(days - 1, (latest - first).days))
    return {"scope": scope, "mode": mode, "date_basis": HISTORY_DATE_BASIS[scope["resource"]],
            "from_day": first.isoformat(),
            "to_day": end.isoformat(), "previous_checkpoint_sha256": prior_sha}


def build_plan(requests, *, now, max_windows=MAX_WINDOWS_PER_RUN,
               max_window_days=MAX_WINDOW_DAYS, catchup_scopes=None):
    """Plan one window per resource scope, oldest uncovered date first.

    Each request contains a scope, checkpoint (or None) and independently
    expected_checkpoint_sha256 (or None). A scope has a resource, opaque
    account_scope_sha256 and immutable source_sha256. A seed checkpoint pins an
    externally verified coverage_start, optional already covered prefix and
    evidence, with the previous checkpoint, plan and completion pins set to None.
    No seed is synthesized from the clock or an assumed retention period.

    Dates are inclusive in the resource's date basis. The current KST date
    is still open. Snapshot requests have neither a range nor a checkpoint.
    Narrower limits support a later retry after a source page/byte ceiling.
    A follow-up round may select only previously advancing history scopes.
    """
    _limit(max_windows, MAX_WINDOWS_PER_RUN)
    _limit(max_window_days, MAX_WINDOW_DAYS)
    if type(requests) not in (list, tuple) or len(requests) > MAX_SCOPES:
        raise BrokerCollectionPlanError("LIMIT")
    if catchup_scopes is not None and (type(catchup_scopes) is not frozenset
            or len(catchup_scopes) > MAX_SCOPES):
        raise BrokerCollectionPlanError("FOLLOWUP_SCOPE")
    now = _kst(now)
    latest = now.date() - timedelta(days=1)
    candidates, blocked, seen = [], [], set()
    for request in requests:
        _fields(request, "scope", "checkpoint", "expected_checkpoint_sha256")
        resource, account, _ = _scope(request["scope"])
        scope = request["scope"].copy()
        key = (resource, account)
        if key in seen:
            raise BrokerCollectionPlanError("DUPLICATE_SCOPE")
        seen.add(key)
        checkpoint, pin = request["checkpoint"], request["expected_checkpoint_sha256"]
        if (checkpoint is None) != (pin is None):
            raise BrokerCollectionPlanError("CHECKPOINT_PIN")
        if resource in SNAPSHOT_RESOURCES:
            if checkpoint is not None:
                raise BrokerCollectionPlanError("SNAPSHOT_CHECKPOINT")
            window = {"scope": scope, "mode": "SNAPSHOT", "date_basis": None, "from_day": None,
                      "to_day": None, "previous_checkpoint_sha256": None}
            candidates.append(((2, latest, key), window))
        elif checkpoint is None:
            blocked.append((key, {"scope": scope, "reason": "SEED_REQUIRED"}))
        else:
            start, last = _read_checkpoint(checkpoint, pin, scope, latest)
            window = _history_window(scope, pin, start, last, latest, max_window_days)
            if window is None:
                blocked.append((key, {"scope": scope, "reason": "NO_CLOSED_DAY"}))
            elif window["mode"] == "OVERLAP":
                candidates.append(((1, latest, key), window))
            else:
                gap_start = start if last is None else last + timedelta(days=1)
                candidates.append(((0, gap_start, key), window))
    windows = []
    if catchup_scopes is not None:
        eligible = {digest(window["scope"]) for _, window in candidates if window["mode"] == "CATCH_UP"}
        if not catchup_scopes <= eligible:
            raise BrokerCollectionPlanError("FOLLOWUP_SCOPE")
    for (_, _, key), window in sorted(candidates):
        if catchup_scopes is not None and digest(window["scope"]) not in catchup_scopes:
            blocked.append((key, {"scope": window["scope"], "reason": "FOLLOWUP_NOT_SELECTED"}))
        elif len(windows) < max_windows:
            windows.append(window)
        else:
            blocked.append((key, {"scope": window["scope"], "reason": "RUN_WINDOW_LIMIT"}))
    return {"contract": PLAN, "planned_at": now.isoformat(), "max_windows": max_windows,
            "max_window_days": max_window_days, "windows": windows,
            "blocked": [entry for _, entry in sorted(blocked)]}


def advance_checkpoint(checkpoint, *, expected_checkpoint_sha256, plan,
                       expected_plan_sha256, completion, expected_completion_sha256):
    """Decide one history checkpoint using exact window and externally pinned receipt.

    A COMPLETE receipt asserts independently verified coverage of the full
    requested interval. Cursor exhaustion alone is insufficient if the adapter
    has unresolved date/scope evidence. A partial, failed, or overlap-only
    read leaves the checkpoint intact. Persisting the returned checkpoint needs
    a caller-owned compare-and-swap against expected_checkpoint_sha256.
    """
    _fields(plan, "contract", "planned_at", "max_windows", "max_window_days",
            "windows", "blocked")
    if plan["contract"] != PLAN:
        raise BrokerCollectionPlanError("PLAN_CONTRACT")
    planned = _instant(plan["planned_at"])
    if planned.isoformat() != plan["planned_at"]:
        raise BrokerCollectionPlanError("CLOCK")
    _limit(plan["max_windows"], MAX_WINDOWS_PER_RUN)
    _limit(plan["max_window_days"], MAX_WINDOW_DAYS)
    windows, blocked = plan["windows"], plan["blocked"]
    if (type(windows) is not list or not 1 <= len(windows) <= plan["max_windows"]
            or type(blocked) is not list or len(windows) + len(blocked) > MAX_SCOPES):
        raise BrokerCollectionPlanError("PLAN_WINDOWS")
    _fields(completion, "contract", "scope", "date_basis", "from_day", "to_day", "status",
            "completed_at", "evidence_sha256", "previous_checkpoint_sha256", "plan_sha256")
    resource, account, _ = _scope(completion["scope"])
    if (completion["contract"] != COMPLETION or resource not in HISTORY_DATE_BASIS
            or completion["status"] not in ("COMPLETE", "PARTIAL", "FAILED")):
        raise BrokerCollectionPlanError("COMPLETION_CONTRACT")
    if (completion["previous_checkpoint_sha256"] != expected_checkpoint_sha256
            or completion["plan_sha256"] != expected_plan_sha256):
        raise BrokerCollectionPlanError("COMPLETION_BINDING")
    _sha(completion["evidence_sha256"])
    if _instant(completion["completed_at"]) < planned:
        raise BrokerCollectionPlanError("COMPLETION_CLOCK")
    _pin(completion, expected_completion_sha256)
    latest = planned.date() - timedelta(days=1)
    start, last = _read_checkpoint(checkpoint, expected_checkpoint_sha256, completion["scope"], latest)
    expected = _history_window(completion["scope"], expected_checkpoint_sha256,
                               start, last, latest, plan["max_window_days"])
    matches = []
    seen = set()
    for window in windows:
        _fields(window, "scope", "mode", "date_basis", "from_day", "to_day",
                "previous_checkpoint_sha256")
        key = _scope(window["scope"])[:2]
        if key in seen:
            raise BrokerCollectionPlanError("DUPLICATE_SCOPE")
        seen.add(key)
        fields = ("date_basis", "from_day", "to_day", "previous_checkpoint_sha256")
        if key[0] in SNAPSHOT_RESOURCES:
            if window["mode"] != "SNAPSHOT" or any(window[field] is not None for field in fields):
                raise BrokerCollectionPlanError("PLAN_WINDOWS")
        else:
            first, end = _day(window["from_day"]), _day(window["to_day"])
            _sha(window["previous_checkpoint_sha256"])
            if (window["mode"] not in ("CATCH_UP", "OVERLAP")
                    or window["date_basis"] != HISTORY_DATE_BASIS[key[0]] or end > latest
                    or not 0 <= (end - first).days < plan["max_window_days"]):
                raise BrokerCollectionPlanError("PLAN_WINDOWS")
        if key == (resource, account):
            matches.append(window)
    for item in blocked:
        _fields(item, "scope", "reason")
        key = _scope(item["scope"])[:2]
        if key in seen:
            raise BrokerCollectionPlanError("DUPLICATE_SCOPE")
        if item["reason"] not in ("SEED_REQUIRED", "NO_CLOSED_DAY", "RUN_WINDOW_LIMIT", "FOLLOWUP_NOT_SELECTED"):
            raise BrokerCollectionPlanError("PLAN_WINDOWS")
        seen.add(key)
    _pin(plan, expected_plan_sha256)
    if expected is None or matches != [expected] or any(
            completion[field] != expected[field] for field in ("date_basis", "from_day", "to_day")):
        raise BrokerCollectionPlanError("COMPLETION_WINDOW")
    if completion["status"] != "COMPLETE" or expected["mode"] == "OVERLAP":
        return deepcopy(checkpoint)
    return {**deepcopy(checkpoint), "last_covered_day": expected["to_day"],
            "evidence_sha256": completion["evidence_sha256"],
            "previous_checkpoint_sha256": expected_checkpoint_sha256,
            "plan_sha256": expected_plan_sha256,
            "completion_sha256": expected_completion_sha256}

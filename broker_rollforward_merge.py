"""Select complete broker days while retaining source provenance and changes.

The caller verifies the protected source artifacts before passing windows or a
previous generation here. Selection never writes financial records.
"""
from collections import Counter, defaultdict
from copy import deepcopy
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
import re

from broker_collection_plan import HISTORY_DATE_BASIS
from research_observations import digest


CONTRACT = "chronos.broker_rollforward_merge.v1"
MAX_DAYS = 3660
MAX_WINDOWS = 8192
MAX_ROWS = 100_000
MAX_CHANGES = 4096
STATUSES = {"COMPLETE", "PARTIAL", "FAILED"}
CHANGE_STATUSES = {"CHANGED_REVIEW", "BECAME_EMPTY_REVIEW"}
_PROVENANCE_KEYS = {"observed_at", "evidence_ref", "manifest_sha256"}
_AMOUNTS = {"quantity", "unit_price", "amount_krw", "amount", "amount_fx", "applied_rate",
            "net_amount", "commission", "tax"}


class RollforwardMergeError(ValueError):
    """Fixed diagnostics that omit evidence contents and scope identifiers."""


def _fail(code="ROLLFORWARD_MERGE_INVALID"):
    raise RollforwardMergeError(code) from None


def _day(value):
    try:
        parsed = date.fromisoformat(value)
        if parsed.isoformat() == value:
            return parsed.toordinal()
    except (ValueError, TypeError):
        pass
    _fail("ROLLFORWARD_DAY_INVALID")


def _utc(value):
    if isinstance(value, str) and 0 < len(value) <= 48:
        try:
            parsed = datetime.fromisoformat(value)
            if parsed.utcoffset() is not None:
                return parsed.astimezone(timezone.utc)
        except (ValueError, OverflowError):
            pass
    _fail("ROLLFORWARD_CLOCK_INVALID")


def _pin(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        _fail("ROLLFORWARD_PIN_INVALID")
    return value


def _scopes(expected_scopes):
    if type(expected_scopes) not in (list, tuple) or not 1 <= len(expected_scopes) <= len(HISTORY_DATE_BASIS):
        _fail("ROLLFORWARD_SCOPE_INVALID")
    scopes = {}
    for scope in expected_scopes:
        if (type(scope) is not dict or set(scope) != {"resource", "account_scope_sha256", "source_sha256"}
                or scope["resource"] not in HISTORY_DATE_BASIS or scope["resource"] in scopes):
            _fail("ROLLFORWARD_SCOPE_INVALID")
        _pin(scope["account_scope_sha256"])
        _pin(scope["source_sha256"])
        scopes[scope["resource"]] = scope.copy()
    return scopes


def _provenance(value):
    manifest = value.get("manifest_sha256")
    return {"observed_at": _utc(value["observed_at"]).isoformat(timespec="microseconds"),
            "evidence_ref": _pin(value["evidence_ref"]),
            "manifest_sha256": None if manifest is None else _pin(manifest)}


def _row_day(resource, row):
    if type(row) is not dict or row.get("provider") != resource.split(".", 1)[0]:
        _fail("ROLLFORWARD_ROW_SCOPE")
    if "evidence_ref" in row:
        _pin(row["evidence_ref"])
    if resource.endswith(".fx"):
        if row.get("date_basis") != HISTORY_DATE_BASIS[resource]:
            _fail("ROLLFORWARD_ROW_SCOPE")
        return _day(row["day"])
    days = row.get("day_candidates")
    if type(days) is not list or not days or len(days) > 8:
        _fail("ROLLFORWARD_ROW_SCOPE")
    first, *others = days
    for day in others:
        _day(day)
    return _day(first)


def _amount(value):
    if value is None:
        return value
    if not isinstance(value, str) or not 0 < len(value) <= 512:
        _fail("ROLLFORWARD_ROW_AMOUNT")
    try:
        number = Decimal(value)
        if number.is_finite() and abs(number.adjusted()) <= 512 and abs(number.as_tuple().exponent) <= 512:
            if number.is_zero():
                return "0"
            exact = format(number, "f")
            return exact.rstrip("0").rstrip(".") if "." in exact else exact
    except InvalidOperation:
        pass
    _fail("ROLLFORWARD_ROW_AMOUNT")


def _row_multiset(rows):
    counts = Counter()
    for row in rows:
        comparison = {key: _amount(value) if key in _AMOUNTS else value
                      for key, value in row.items() if key != "evidence_ref"}
        if "day_candidates" in comparison:
            first, *others = comparison["day_candidates"]
            comparison["day_candidates"] = [first, *sorted(set(others) - {first})]
        counts[digest(comparison)] += 1
    return counts


def _rows_by_day(resource, rows, start, end):
    if type(rows) is not list or len(rows) > MAX_ROWS:
        _fail("ROLLFORWARD_ROW_LIMIT")
    grouped = defaultdict(list)
    for row in rows:
        day = _row_day(resource, row)
        if not start <= day <= end:
            _fail("ROLLFORWARD_ROW_OUTSIDE_WINDOW")
        grouped[day].append(row)
    return grouped


def _window(window, scopes):
    scope, status = window["scope"], window["status"]
    resource = scope["resource"]
    if (resource not in scopes or scopes[resource] != scope
            or window["date_basis"] != HISTORY_DATE_BASIS[resource]
            or window.get("resource", resource) != resource or status not in STATUSES):
        _fail("ROLLFORWARD_SCOPE_INVALID")
    start, end = _day(window["from_day"]), _day(window["to_day"])
    if not 0 <= end - start < MAX_DAYS:
        _fail("ROLLFORWARD_WINDOW_INVALID")
    rows = window["rows"]
    if type(rows) is not list or status != "COMPLETE" and rows:
        _fail("ROLLFORWARD_WINDOW_INVALID")
    if status == "COMPLETE":
        count = window.get("row_count", len(rows))
        if type(count) is not int or count != len(rows):
            _fail("ROLLFORWARD_ROW_COUNT")
    return resource, start, end, {**_provenance(window), "status": status}, _rows_by_day(resource, rows, start, end)


def _change(resource, day, before, after, older, newer):
    return {"resource": resource, "day": day,
            "before": _provenance(before), "after": _provenance(after),
            "previous_count": older.total(), "current_count": newer.total(),
            "added_count": (newer - older).total(), "removed_count": (older - newer).total(),
            "status": "CHANGED_REVIEW" if newer else "BECAME_EMPTY_REVIEW"}


def _restore(previous, scopes, start, end):
    if previous is None:
        return {}, [], False
    if (previous["contract"] != CONTRACT or _scopes(previous["scopes"]) != scopes
            or _day(previous["from_day"]) != start or not start <= _day(previous["to_day"]) <= end
            or type(previous["days"]) is not list or len(previous["days"]) > MAX_DAYS * len(scopes)
            or type(previous["changes"]) is not list or len(previous["changes"]) > MAX_CHANGES
            or type(previous["changes_truncated"]) is not bool):
        _fail("ROLLFORWARD_PREVIOUS_INVALID")
    days, previous_end = {}, _day(previous["to_day"])
    total_rows = 0
    for entry in previous["days"]:
        resource, day = entry["resource"], _day(entry["day"])
        if resource not in scopes or not start <= day <= previous_end or (resource, day) in days:
            _fail("ROLLFORWARD_PREVIOUS_INVALID")
        latest, selected = entry["latest_attempt"], entry["selected"]
        attempt = {**_provenance(latest), "status": latest["status"]}
        if attempt["status"] not in STATUSES or selected is None and attempt["status"] == "COMPLETE":
            _fail("ROLLFORWARD_PREVIOUS_INVALID")
        if selected is not None:
            prior = _provenance(selected)
            same = prior == {key: attempt[key] for key in _PROVENANCE_KEYS}
            if ((attempt["status"] == "COMPLETE") != same
                    or prior["observed_at"] > attempt["observed_at"]):
                _fail("ROLLFORWARD_PREVIOUS_INVALID")
            _rows_by_day(resource, selected["rows"], day, day)
            total_rows += len(selected["rows"])
            if total_rows > MAX_ROWS:
                _fail("ROLLFORWARD_ROW_LIMIT")
            selected = {**prior, "rows": selected["rows"]}
        days[resource, day] = {"resource": resource, "day": entry["day"],
                               "selected": selected, "latest_attempt": attempt}
    changes = []
    for item in previous["changes"]:
        counts = [item[key] for key in ("previous_count", "current_count", "added_count", "removed_count")]
        if (item["resource"] not in scopes or not start <= _day(item["day"]) <= previous_end
                or item["status"] not in CHANGE_STATUSES
                or any(type(count) is not int or not 0 <= count <= MAX_ROWS for count in counts)
                or counts[0] + counts[2] - counts[3] != counts[1]
                or (item["status"] == "BECAME_EMPTY_REVIEW") != (counts[1] == 0)):
            _fail("ROLLFORWARD_PREVIOUS_INVALID")
        before, after = _provenance(item["before"]), _provenance(item["after"])
        if before["observed_at"] >= after["observed_at"]:
            _fail("ROLLFORWARD_PREVIOUS_INVALID")
        changes.append({**item, "before": before, "after": after})
    return days, changes, previous["changes_truncated"]


def _merge(windows, expected_scopes, from_day, to_day, previous):
    scopes = _scopes(expected_scopes)
    start, end = _day(from_day), _day(to_day)
    if not 0 <= end - start < MAX_DAYS or type(windows) not in (list, tuple) or len(windows) > MAX_WINDOWS:
        _fail("ROLLFORWARD_MERGE_LIMIT")
    days, changes, truncated = _restore(previous, scopes, start, end)
    prepared = [_window(window, scopes) for window in windows]
    if (sum(len(rows) for *_, groups in prepared for rows in groups.values()) > MAX_ROWS
            or sum(hi - lo + 1 for _, lo, hi, _, _ in prepared) > MAX_DAYS * len(scopes) * 8):
        _fail("ROLLFORWARD_MERGE_LIMIT")
    for resource, lo, hi, attempt, groups in sorted(prepared, key=lambda item: (
            item[3]["observed_at"], item[3]["evidence_ref"], item[0], item[1], item[2])):
        clock = attempt["observed_at"]
        for day in range(max(start, lo), min(end, hi) + 1):
            entry = days.setdefault((resource, day), {"resource": resource, "day": date.fromordinal(day).isoformat(),
                                                        "selected": None, "latest_attempt": attempt})
            latest = entry["latest_attempt"]
            if clock == latest["observed_at"]:
                if attempt["status"] != latest["status"] or (
                        attempt["evidence_ref"] == latest["evidence_ref"] and attempt != latest):
                    _fail("ROLLFORWARD_WINDOW_CONFLICT")
            if (clock, attempt["evidence_ref"]) > (latest["observed_at"], latest["evidence_ref"]):
                entry["latest_attempt"] = attempt
            if attempt["status"] != "COMPLETE":
                continue
            prior = entry["selected"]
            if prior is not None and clock < prior["observed_at"]:
                continue
            selection = {**_provenance(attempt), "rows": groups.get(day, [])}
            if prior is not None:
                older, newer = _row_multiset(prior["rows"]), _row_multiset(selection["rows"])
                if clock == prior["observed_at"]:
                    if (older != newer or selection["evidence_ref"] == prior["evidence_ref"]
                            and selection != prior):
                        _fail("ROLLFORWARD_WINDOW_CONFLICT")
                    if selection["evidence_ref"] <= prior["evidence_ref"]:
                        continue
                elif older != newer:
                    changes.append(_change(resource, entry["day"], prior, selection, older, newer))
            entry["selected"] = selection
    if sum(len(entry["selected"]["rows"]) for entry in days.values() if entry["selected"] is not None) > MAX_ROWS:
        _fail("ROLLFORWARD_ROW_LIMIT")
    changes.sort(key=lambda item: (item["after"]["observed_at"], item["resource"], item["day"],
                                   item["after"]["evidence_ref"]))
    return {"contract": CONTRACT, "from_day": from_day, "to_day": to_day,
            "scopes": [scopes[key] for key in sorted(scopes)],
            "days": [days[key] for key in sorted(days)], "changes": changes[-MAX_CHANGES:],
            "changes_truncated": truncated or len(changes) > MAX_CHANGES}


def merge_windows(windows, *, expected_scopes, from_day, to_day, previous=None):
    """Merge verified windows and return a detached, JSON-serializable generation."""
    try:
        return deepcopy(_merge(windows, expected_scopes, from_day, to_day, previous))
    except RollforwardMergeError:
        raise
    except (KeyError, TypeError, ValueError, OverflowError, AttributeError, RecursionError):
        _fail()

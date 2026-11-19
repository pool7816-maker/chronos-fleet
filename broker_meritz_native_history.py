"""Read native broker transaction days tied to the protected published selection."""

from datetime import datetime, timezone
from pathlib import Path

import broker_collection_state as state
from broker_collection_plan import KST, _day
from broker_collection_review import _instant, _run_windows
from broker_fx_source import MAX_RUNS, replay_rows
from broker_history_projection import project_meritz, project_toss
from broker_rollforward_baseline import _folder, _meritz_history, _toss_history
from broker_rollforward_merge import _row_multiset
from broker_rollforward_store import load_published
from broker_service_storage import EVIDENCE_ROOT, STATE_ROOT
from run_broker_collection import account_scope_pin, source_scope_pin


_RESOURCE = "meritz.transactions"
_TOSS_RESOURCE = "toss.transactions"


def _require(condition, code, resource=_RESOURCE):
    if not condition:
        provider = resource.split(".", 1)[0].upper()
        raise ValueError(f"{provider}_NATIVE_HISTORY_{code}")


def _matches(selected, manifest, evidence):
    return selected["manifest_sha256"] == manifest and selected["evidence_ref"] == evidence


def _baseline_days(config, archive, archive_pin, scopes, targets, symbols, credential, *, resource):
    native = {}
    start, through = _day(config["from_day"]), _day(config["baseline_through"])
    if resource == _RESOURCE:
        _meritz_history(archive, archive_pin, scopes, start, through, symbols, native_transactions=native)
    else:
        _toss_history(archive, archive_pin, scopes, start, through, credential, native_transactions=native)
    found = {}
    for day, selected in targets.items():
        if selected["manifest_sha256"] != archive_pin:
            continue
        evidence = selected["evidence_ref"]
        _require(evidence in native, "ARCHIVE_WINDOW", resource)
        day_key, native_day = ("tr_date", day.replace("-", "")) if resource == _RESOURCE else ("settlementDate", day)
        found[day] = [row for row in native[evidence] if row[day_key] == native_day]
    return found


def _recent_days(evidence_root, pointer, seed_pin, credential, requests, scopes, now, wanted, *, requested_resource):
    found = {}
    seen = set()
    newer = now
    for _ in range(MAX_RUNS):
        if not wanted or pointer is None:
            break
        meta = state._parse_pointer(pointer, seed_pin)
        name = meta["run_folder"]
        _require(name not in seen, "SOURCE_CHAIN", requested_resource)
        seen.add(name)
        result, pointer, files = state._bundle(evidence_root / name, evidence_root, meta["manifest_sha256"], seed_pin)
        finished = _instant(result["finished_at"])
        planned = _instant(result["plan"]["planned_at"])
        _require(planned <= finished <= newer, "SOURCE_CLOCK", requested_resource)
        newer = finished
        state._same_scopes(requests, state._requests(result["next_requests"]))
        for resource, observed, raw, window, evidence in _run_windows(result, files, name, scopes, finished):
            if resource != requested_resource or observed["status"] != "COMPLETE":
                continue
            for day, selected in list(wanted.items()):
                if (window["from_day"] <= day <= window["to_day"]
                        and _matches(selected, meta["manifest_sha256"], evidence)):
                    found[day] = replay_rows(resource, raw, window, cash_day=day,
                                             credential_pin=credential, planned=planned, finished=finished)
                    del wanted[day]
    return found


def _load_native_days(resource, *, event_kinds, now, state_root, evidence_root):
    now = now or datetime.now(timezone.utc)
    _require(now.utcoffset() is not None, "SOURCE_CLOCK", resource)
    root = state._root(Path(state_root), private=True)
    pointer = state._read_pointer(root)
    config, publication, current = load_published(state_root=root)
    _require(current and publication is not None and config is not None, "PUBLICATION_REQUIRED", resource)
    pointer_sha = state._hash(pointer) if pointer is not None else None
    _require(publication["collection_pointer_sha256"] == pointer_sha
             and _instant(publication["published_at"]) <= now, "PUBLICATION_STALE", resource)

    seed_pin = config["seed_sha256"]
    credential, requests = state._load_seed(root / "seed.json", seed_pin, root)
    scopes = {item["scope"]["resource"]: item["scope"] for item in requests}
    if resource == _RESOURCE:
        entry = config["archives"]["meritz_history"]
        account_pin = account_scope_pin("meritz", credential)
        required_scopes = (resource, "meritz.overseas_orders")
    else:
        entry = config["archives"]["toss_history"]
        # The archived Toss account sequence is independently checked against this pin
        # by _toss_history; each online collection artifact is replayed with the same pin.
        account_pin = entry["account_scope_sha256"]
        required_scopes = (resource,)
    archive, archive_pin = _folder(entry)
    for name in required_scopes:
        expected = {"resource": name, "account_scope_sha256": account_pin,
                    "source_sha256": source_scope_pin(name)}
        _require(scopes[name] == expected and expected in publication["merged"]["scopes"]
                 and entry["account_scope_sha256"] == account_pin, "ACCOUNT_SCOPE", resource)

    through = _day(publication["merged"]["to_day"])
    first = _day(config["from_day"])
    _require(first <= through < now.astimezone(KST).date(), "CLOSED_DAY_REQUIRED", resource)
    targets = {}
    covered = set()
    incomplete = 0
    for cell in publication["merged"]["days"]:
        if cell["resource"] != resource:
            continue
        day = _day(cell["day"])
        _require(first <= day <= through and day not in covered, "PUBLISHED_DAY", resource)
        covered.add(day)
        selected = cell["selected"]
        if (selected is None or cell["latest_attempt"]["status"] != "COMPLETE"
                or not _matches(selected, cell["latest_attempt"]["manifest_sha256"],
                                cell["latest_attempt"]["evidence_ref"])):
            incomplete += 1
            continue
        if any(row["kind"] in event_kinds for row in selected["rows"]):
            targets[cell["day"]] = selected

    symbols = publication["meritz_symbols"] if resource == _RESOURCE else None
    rows_by_day = _baseline_days(config, archive, archive_pin, scopes, targets, symbols, credential, resource=resource)
    wanted = {day: selected for day, selected in targets.items() if day not in rows_by_day}
    rows_by_day.update(_recent_days(Path(evidence_root), pointer, seed_pin, credential,
                                   requests, scopes, now, wanted, requested_resource=resource))
    for day, rows in rows_by_day.items():
        selected = targets[day]
        pin = selected["evidence_ref"]
        projected = (project_meritz(rows, [], symbols, source_pin=pin) if resource == _RESOURCE
                     else project_toss(rows, [], source_pin=pin))
        published_rows = selected["rows"]
        # Older publications omitted direction. Read it from the protected
        # native rows, and compare it whenever the publication records it.
        if not any("source_flow" in row for row in published_rows):
            projected = [{key: value for key, value in row.items() if key != "source_flow"} for row in projected]
        _require(_row_multiset(projected) == _row_multiset(published_rows), "PUBLISHED_ROWS", resource)
    current_config, current_publication, still_current = load_published(state_root=root)
    _require(still_current and current_config == config and current_publication == publication
             and state._read_pointer(root) == pointer, "SOURCE_CHANGED", resource)
    absent = (through - first).days + 1 - len(covered)
    return rows_by_day, symbols, through.isoformat(), absent + incomplete + len(wanted)


def load_native_days(*, event_kinds, now=None, state_root=STATE_ROOT, evidence_root=EVIDENCE_ROOT):
    """Return complete days with the selected event kinds and all native Meritz rows on those days."""
    return _load_native_days(_RESOURCE, event_kinds=event_kinds, now=now, state_root=state_root,
                             evidence_root=evidence_root)


def load_toss_native_days(*, event_kinds, now=None, state_root=STATE_ROOT, evidence_root=EVIDENCE_ROOT):
    """Return native Toss rows from complete published settlement days, with the coverage end and gap count."""
    rows, _, through, missing = _load_native_days(_TOSS_RESOURCE, event_kinds=event_kinds, now=now,
                                                  state_root=state_root, evidence_root=evidence_root)
    return rows, through, missing

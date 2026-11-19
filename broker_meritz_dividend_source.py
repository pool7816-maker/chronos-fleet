"""Read native Meritz transaction days tied to the protected published selection."""

from datetime import datetime, timezone
from pathlib import Path

import broker_collection_state as state
from broker_collection_plan import KST, _day
from broker_collection_review import _instant, _run_windows
from broker_fx_source import MAX_RUNS, replay_rows
from broker_history_projection import project_meritz
from broker_rollforward_baseline import _folder, _meritz_history
from broker_rollforward_merge import _row_multiset
from broker_rollforward_store import load_published
from broker_service_storage import EVIDENCE_ROOT, STATE_ROOT
from run_broker_collection import account_scope_pin, source_scope_pin


_RESOURCE = "meritz.transactions"
_EVENT_KINDS = {"DIVIDEND", "TAX"}


def _require(condition, code):
    if not condition:
        raise ValueError("MERITZ_DIVIDEND_" + code)


def _matches(selected, manifest, evidence):
    return selected["manifest_sha256"] == manifest and selected["evidence_ref"] == evidence


def _baseline_days(config, archive, archive_pin, scopes, targets, symbols):
    native = {}
    _meritz_history(archive, archive_pin, scopes, _day(config["from_day"]),
                    _day(config["baseline_through"]), symbols, native_transactions=native)
    found = {}
    for day, selected in targets.items():
        if selected["manifest_sha256"] != archive_pin:
            continue
        _require(selected["evidence_ref"] in native, "ARCHIVE_WINDOW")
        found[day] = [row for row in native[selected["evidence_ref"]] if row["tr_date"] == day.replace("-", "")]
    return found


def _recent_days(evidence_root, pointer, seed_pin, credential, requests, scopes, now, wanted):
    found = {}
    seen = set()
    newer = now
    for _ in range(MAX_RUNS):
        if not wanted or pointer is None:
            break
        meta = state._parse_pointer(pointer, seed_pin)
        name = meta["run_folder"]
        _require(name not in seen, "SOURCE_CHAIN")
        seen.add(name)
        result, pointer, files = state._bundle(evidence_root / name, evidence_root, meta["manifest_sha256"], seed_pin)
        finished = _instant(result["finished_at"])
        planned = _instant(result["plan"]["planned_at"])
        _require(planned <= finished <= newer, "SOURCE_CLOCK")
        newer = finished
        state._same_scopes(requests, state._requests(result["next_requests"]))
        for resource, observed, raw, window, evidence in _run_windows(result, files, name, scopes, finished):
            if resource != _RESOURCE or observed["status"] != "COMPLETE":
                continue
            for day, selected in list(wanted.items()):
                if (window["from_day"] <= day <= window["to_day"]
                        and _matches(selected, meta["manifest_sha256"], evidence)):
                    found[day] = replay_rows(resource, raw, window, cash_day=day,
                                             credential_pin=credential, planned=planned, finished=finished)
                    del wanted[day]
    return found


def load_native_days(*, now=None, state_root=STATE_ROOT, evidence_root=EVIDENCE_ROOT):
    """Return complete published event days and their full same-day native rows."""
    now = now or datetime.now(timezone.utc)
    _require(now.utcoffset() is not None, "SOURCE_CLOCK")
    root = state._root(Path(state_root), private=True)
    pointer = state._read_pointer(root)
    config, publication, current = load_published(state_root=root)
    _require(current and publication is not None and config is not None, "PUBLICATION_REQUIRED")
    pointer_sha = state._hash(pointer) if pointer is not None else None
    _require(publication["collection_pointer_sha256"] == pointer_sha
             and _instant(publication["published_at"]) <= now, "PUBLICATION_STALE")

    seed_pin = config["seed_sha256"]
    credential, requests = state._load_seed(root / "seed.json", seed_pin, root)
    scopes = {item["scope"]["resource"]: item["scope"] for item in requests}
    entry = config["archives"]["meritz_history"]
    account_pin = account_scope_pin("meritz", credential)
    archive, archive_pin = _folder(entry)
    for resource in (_RESOURCE, "meritz.overseas_orders"):
        expected = {"resource": resource, "account_scope_sha256": account_pin,
                    "source_sha256": source_scope_pin(resource)}
        _require(scopes[resource] == expected and expected in publication["merged"]["scopes"]
                 and entry["account_scope_sha256"] == account_pin, "ACCOUNT_SCOPE")

    through = _day(publication["merged"]["to_day"])
    first = _day(config["from_day"])
    _require(first <= through < now.astimezone(KST).date(), "CLOSED_DAY_REQUIRED")
    targets = {}
    covered = set()
    incomplete = 0
    for cell in publication["merged"]["days"]:
        if cell["resource"] != _RESOURCE:
            continue
        day = _day(cell["day"])
        _require(first <= day <= through and day not in covered, "PUBLISHED_DAY")
        covered.add(day)
        selected = cell["selected"]
        if (selected is None or cell["latest_attempt"]["status"] != "COMPLETE"
                or not _matches(selected, cell["latest_attempt"]["manifest_sha256"],
                                cell["latest_attempt"]["evidence_ref"])):
            incomplete += 1
            continue
        if any(row["kind"] in _EVENT_KINDS for row in selected["rows"]):
            targets[cell["day"]] = selected

    symbols = publication["meritz_symbols"]
    rows_by_day = _baseline_days(config, archive, archive_pin, scopes, targets, symbols)
    wanted = {day: selected for day, selected in targets.items() if day not in rows_by_day}
    rows_by_day.update(_recent_days(Path(evidence_root), pointer, seed_pin, credential,
                                   requests, scopes, now, wanted))
    for day, rows in rows_by_day.items():
        selected = targets[day]
        projected = project_meritz(rows, [], symbols, source_pin=selected["evidence_ref"])
        published_rows = selected["rows"]
        # Older publications omitted direction. Its value still comes from
        # manifest-bound native io_cls_code. Compare it when publication has it.
        if not any("source_flow" in row for row in published_rows):
            projected = [{key: value for key, value in row.items() if key != "source_flow"} for row in projected]
        _require(_row_multiset(projected) == _row_multiset(published_rows), "PUBLISHED_ROWS")
    _require(state._read_pointer(root) == pointer and load_published(state_root=root)[1] == publication,
             "SOURCE_CHANGED")
    absent = (through - first).days + 1 - len(covered)
    return rows_by_day, symbols, through.isoformat(), absent + incomplete + len(wanted)

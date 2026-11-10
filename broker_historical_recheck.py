"""Compare a bounded historical broker read against the verified local review."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

from broker_collection_plan import HISTORY_DATE_BASIS, OVERLAP_DAYS, _day, _instant, _kst
from broker_collection_sources import (
    HISTORICAL_RECHECK_MODE, MAX_HISTORICAL_RECHECK_DAYS, PARTITION_CONTRACT, verify_partition,
)
import broker_collection_state as state
from broker_historical_capture import (
    EVIDENCE_CONTRACT as EVIDENCE, EVIDENCE_NAME as EVIDENCE_FILE, MAX_EVIDENCE_BYTES, capture,
)
import broker_review_store as review_store
from broker_rollforward_merge import _change, _provenance, _row_key, _row_multiset, _rows_by_day, _utc
from broker_rollforward_sources import _complete_rows
import broker_rollforward_store as rollforward
from broker_service_storage import STATE_ROOT
from probe_broker_readonly import _Parser
from research_observations import digest
from run_broker_collection import source_scope_pin


PLAN = "chronos.broker_historical_recheck.v1"
DETAIL_LIMIT = 25
_DETAIL_FIELDS = frozenset({
    "provider", "kind", "action", "day", "day_candidates", "date_basis", "ticker", "currency",
    "quantity", "unit_price", "amount_krw", "amount", "amount_fx", "applied_rate",
    "net_amount", "commission", "tax", "cancellation", "evidence_ref", "direction", "currency_role",
})


class RecheckError(ValueError):
    """Fixed diagnostics without source rows or credentials."""


@dataclass(frozen=True)
class _Context:
    credential_pin: str
    symbols: dict
    days: tuple


def _baseline():
    root = state._root(STATE_ROOT, private=True)
    config_raw = rollforward._optional(root / rollforward.CONFIG_NAME, rollforward._MAX_CONFIG)
    if config_raw is None:
        raise RecheckError("BASE_NOT_AVAILABLE")
    config = rollforward._config(config_raw)
    generation, pointer = rollforward._load_generation(root, config_raw)
    if generation is None:
        raise RecheckError("BASE_NOT_AVAILABLE")
    credential_pin, requests = state._load_seed(root / "seed.json", config["seed_sha256"], root)
    scopes = {entry["scope"]["resource"]: entry["scope"] for entry in requests}
    _assert_current(root, pointer, generation["collection_pointer_sha256"])
    return config, generation, pointer, credential_pin, scopes


def _assert_current(root, pointer, source_pin):
    source = state._read_pointer(root)
    if ((None if source is None else state._hash(source)) != source_pin
            or rollforward._optional(root / rollforward.POINTER_NAME, 2048) != pointer):
        raise RecheckError("BASE_CHANGED_OR_STALE")


def make_plan(resource, from_day, to_day, *, now=None):
    now = _kst(datetime.now(timezone.utc) if now is None else now)
    start, end = _day(from_day), _day(to_day)
    if (resource not in HISTORY_DATE_BASIS or not 0 <= (end - start).days < MAX_HISTORICAL_RECHECK_DAYS
            or end > now.date() - timedelta(days=OVERLAP_DAYS + 1)):
        raise RecheckError("HISTORICAL_SCOPE_REQUIRED")
    config, generation, pointer_raw, credential_pin, scopes = _baseline()
    merged = generation["merged"]
    if not _day(config["from_day"]) <= start <= end <= _day(merged["to_day"]):
        raise RecheckError("OUTSIDE_VERIFIED_BASE")
    scope = scopes.get(resource)
    matching_scopes = [item for item in merged["scopes"] if item["resource"] == resource]
    if (scope is None or matching_scopes != [scope]
            or scope["source_sha256"] != source_scope_pin(resource)):
        raise RecheckError("BASE_SCOPE_MISMATCH")
    days = sorted((item for item in merged["days"] if item["resource"] == resource
                   and from_day <= item["day"] <= to_day), key=lambda item: item["day"])
    expected_days = [(start + timedelta(days=offset)).isoformat() for offset in range((end - start).days + 1)]
    if [item["day"] for item in days] != expected_days or any(item["selected"] is None for item in days):
        raise RecheckError("BASE_DAY_NOT_COVERED")
    pointer = state._parse(pointer_raw)
    window = {"scope": scope, "mode": HISTORICAL_RECHECK_MODE, "date_basis": HISTORY_DATE_BASIS[resource],
              "from_day": from_day, "to_day": to_day, "previous_checkpoint_sha256": None}
    plan = {"contract": PLAN, "window": window, "base_pointer_sha256": state._hash(pointer_raw),
            "base_generation_sha256": state._pin(pointer["sha256"]), "financial_import_allowed": False}
    return plan, digest(plan), _Context(credential_pin, generation["meritz_symbols"], tuple(days))


def _reply(evidence, plan, now):
    if (type(evidence) is not dict
            or set(evidence) != {"contract", "plan", "started_at", "finished_at", "source_reply"}
            or evidence["contract"] != EVIDENCE or evidence["plan"] != plan):
        raise RecheckError("EVIDENCE_PLAN_MISMATCH")
    started, finished = _instant(evidence["started_at"]), _instant(evidence["finished_at"])
    if not started <= finished <= now:
        raise RecheckError("EVIDENCE_TIME")
    reply = evidence["source_reply"]
    if (type(reply) is not dict or set(reply) != {"window", "status", "result", "reason_codes"}
            or reply["window"] != plan["window"] or reply["status"] not in {"COMPLETE", "PARTIAL", "FAILED"}
            or type(reply["result"]) is not dict or type(reply["reason_codes"]) is not list
            or (reply["status"] == "COMPLETE" and reply["reason_codes"])):
        raise RecheckError("EVIDENCE_REPLY")
    verify_partition(reply, allow_historical=True)
    summary = reply["result"].get("summary", reply["result"])
    if summary["status"] != reply["status"]:
        raise RecheckError("EVIDENCE_REPLY")
    return reply, started, finished


def _raw_order_flags(source):
    segments = [part["result"] for part in source["segments"]] if source.get("contract") == PARTITION_CONTRACT else [source]
    flags = {}
    for segment in segments:
        for row in segment["rows"]:
            correction, cancellation = flags.get(row["oder_date"], (0, 0))
            code = row["oder_rctf_cncl_cls_code"]
            flags[row["oder_date"]] = correction + (code == "1"), cancellation + (code == "2")
    return flags


def _difference_rows(rows, difference):
    selected = []
    for row in rows:
        key = _row_key(row)
        if difference[key] <= 0:
            continue
        selected.append({field: value for field, value in row.items() if field in _DETAIL_FIELDS})
        difference[key] -= 1
        if len(selected) == DETAIL_LIMIT:
            break
    return selected


def compare(plan, context, evidence, *, evidence_sha256, now=None, details=False):
    """Compare a separately verified evidence artifact without persisting any result."""
    now = _kst(datetime.now(timezone.utc) if now is None else now)
    pin = state._pin(evidence_sha256)
    window = plan["window"]
    reply, started, finished = _reply(evidence, plan, now)
    if any(started <= _utc(item["latest_attempt"]["observed_at"])
           or pin == item["selected"]["evidence_ref"] for item in context.days):
        raise RecheckError("EVIDENCE_NOT_INDEPENDENT")
    resource = window["scope"]["resource"]
    is_order = resource == "meritz.overseas_orders"
    complete = reply["status"] == "COMPLETE"
    observation = _provenance({"observed_at": finished.isoformat(), "evidence_ref": pin})
    source = reply["result"]
    projected = _complete_rows(resource, source, window, pin, context.credential_pin, context.symbols) if complete else []
    start, end = _day(window["from_day"]), _day(window["to_day"])
    grouped = _rows_by_day(resource, projected, start.toordinal(), end.toordinal())
    flags = _raw_order_flags(source) if complete and is_order else {}
    days = []
    for item in context.days:
        day, prior = item["day"], item["selected"]
        before = prior["rows"]
        current = grouped.get(_day(day).toordinal(), [])
        result = {"day": day, "before": _provenance(prior), "after": observation,
                  "status": "NO_PROJECTED_CHANGE" if complete else "SOURCE_INCOMPLETE",
                  "previous_count": len(before), "current_count": len(current) if complete else None,
                  "added_count": 0 if complete else None, "removed_count": 0 if complete else None}
        if complete:
            older, newer = _row_multiset(before), _row_multiset(current)
            if older != newer:
                change = _change(resource, day, prior, observation, older, newer)
                result.update({key: value for key, value in change.items() if key != "resource"})
                if details:
                    result.update(added=_difference_rows(current, newer - older),
                                  removed=_difference_rows(before, older - newer),
                                  details_truncated=max(result["added_count"], result["removed_count"]) > DETAIL_LIMIT)
        if is_order:
            correction, cancellation = flags.get(day.replace("-", ""), (0, 0))
            result.update(raw_correction_count=correction if complete else None,
                          raw_cancellation_count=cancellation if complete else None)
        days.append(result)
    changed = sum(item["status"] in {"CHANGED_REVIEW", "BECAME_EMPTY_REVIEW"} for item in days)
    raw_flags = sum((item.get("raw_correction_count") or 0) + (item.get("raw_cancellation_count") or 0)
                    for item in days)
    status = "SOURCE_INCOMPLETE"
    if complete:
        status = "REVIEW_REQUIRED" if changed or raw_flags else "NO_PROJECTED_CHANGES"
    return {"status": status, "resource": resource, "date_basis": window["date_basis"],
            "base_generation_sha256": plan["base_generation_sha256"], "evidence_sha256": pin,
            "source_status": reply["status"], "changed_days": changed, "days": days,
            "network_executed": False, "financial_import_allowed": False}


def _load_evidence(folder_name, expected_sha256):
    path = review_store._folder(review_store.OUTPUT_ROOT / folder_name)
    path = state._root(path, private=True)
    raw = state._read_bound(path / EVIDENCE_FILE, limit=MAX_EVIDENCE_BYTES, inherited=True)
    if state._hash(raw) != state._pin(expected_sha256):
        raise RecheckError("EVIDENCE_SHA_MISMATCH")
    return state._parse(raw)


def _current_plan(args, expected):
    plan, pin, context = make_plan(args.resource, args.from_day, args.to_day)
    if pin != state._pin(expected):
        raise RecheckError("REVIEWED_PLAN_CHANGED")
    return plan, context


def main(argv=None):
    parser = _Parser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True, parser_class=_Parser)
    for name in ("plan", "capture", "compare"):
        command = commands.add_parser(name)
        command.add_argument("resource", choices=sorted(HISTORY_DATE_BASIS))
        command.add_argument("from_day")
        command.add_argument("to_day")
        if name != "plan":
            command.add_argument("--expected-plan-sha256", required=True)
            command.add_argument("--folder", required=True)
        if name == "compare":
            command.add_argument("--expected-evidence-sha256", required=True)
            command.add_argument("--details", action="store_true")
    try:
        args = parser.parse_args(argv)
        if args.command == "plan":
            plan, pin, _ = make_plan(args.resource, args.from_day, args.to_day)
            window = plan["window"]
            result = {"status": "PLAN_ONLY", "resource": args.resource, "from_day": args.from_day,
                      "to_day": args.to_day, "date_basis": window["date_basis"], "plan_sha256": pin,
                      "base_generation_sha256": plan["base_generation_sha256"], "network_executed": False,
                      "financial_import_allowed": False}
        else:
            plan, context = _current_plan(args, args.expected_plan_sha256)
            if args.command == "capture":
                result = capture(plan, context.credential_pin, args.folder)
            else:
                evidence = _load_evidence(args.folder, args.expected_evidence_sha256)
                result = compare(plan, context, evidence, evidence_sha256=args.expected_evidence_sha256,
                                 details=args.details)
                _current_plan(args, args.expected_plan_sha256)
    except RecheckError as exc:
        print(json.dumps({"status": "FAILED", "reason_code": str(exc)}))
        return 1
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, OverflowError, RecursionError):
        print(json.dumps({"status": "FAILED", "reason_code": "HISTORICAL_RECHECK_UNVERIFIED"}))
        return 1
    print(json.dumps(result, sort_keys=True))
    return 1 if result["status"] in {"FAILED", "SOURCE_INCOMPLETE", "PARTIAL"} else 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Read corroborated Toss USD dividends from committed local collection evidence."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
from pathlib import Path
import re

import broker_collection_state as state
from broker_collection_plan import _day, _kst
from broker_collection_review import _instant, _run_windows
from broker_collection_sources import MAX_PAGES, PARTITION_CONTRACT, _toss_transactions, _window
from broker_monitor import _DUE
from broker_rollforward_sources import _verify_toss_account
from broker_service_storage import EVIDENCE_ROOT, STATE_ROOT
from research_observations import digest
from run_broker_collection import source_scope_pin


_RESOURCE = "toss.transactions"
_MAX_RUNS = 8
_DECIMAL_FIELDS = ("quantity", "filledPrice", "amount", "commission", "tax", "netAmount", "exchangeRate")
_BAD_EVIDENCE = (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError, StopIteration)


def _unavailable(day, status="UNAVAILABLE"):
    return {"day": day, "status": status, "account_scope_sha256": None, "evidence_sha256": None,
            "content_sha256": None, "collection_pointer_sha256": None,
            "rows": [], "observed_at": None, "observation_count": 0}


def _decimal_text(value):
    if value is None:
        return None
    text = format(Decimal(value), "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def _segment_rows(source, scope, credential_pin, start, end, day, planned, stored):
    """Replay the stored pages through the same read-only Toss validator."""
    private = source["private_scope"]
    _verify_toss_account(private["account_seq"], scope, credential_pin)
    if (source["broker"] != "TOSS" or source["read_only"] is not True
            or (private["from_date"], private["to_date"]) != (start.isoformat(), end.isoformat())):
        raise ValueError("DIVIDEND_SCOPE")
    pages = source["raw_responses"]
    if not isinstance(pages, list) or not 1 <= len(pages) <= MAX_PAGES:
        raise ValueError("DIVIDEND_PAGES")
    responses = iter(pages)

    def read(path, params, *, headers):
        page = next(responses)
        stamp = _instant(page["read_at"])
        if path != page["path"] or params != page["params"] or not planned <= stamp <= stored or stamp.date() <= day:
            raise ValueError("DIVIDEND_PAGE_SCOPE")
        return page

    replay = _toss_transactions(read, int(private["account_seq"]), start, end, MAX_PAGES)
    summary = source["summary"]
    if (replay["summary"]["status"] != "COMPLETE" or digest(replay["rows"]) != digest(source["rows"])
            or digest(replay["raw_responses"]) != digest(pages)
            or summary["status"] != "COMPLETE" or summary["pagination_complete"] is not True
            or summary["financial_import_allowed"] is not False or summary["transaction_type_filter"] is not None
            or summary["date_basis"] != "KST_SETTLEMENT_DATE"
            or type(summary["row_count"]) is not int or summary["row_count"] != len(replay["rows"])):
        raise ValueError("DIVIDEND_PAGES")
    return replay["rows"]


def _day_rows(source, window, credential_pin, day, planned, stored):
    if source.get("contract") == PARTITION_CONTRACT:
        parts = [(part["from_day"], part["to_day"], part["result"]) for part in source["segments"]]
    else:
        parts = [(window["from_day"], window["to_day"], source)]
    (start, end, selected), = [(lo, hi, item) for lo, hi, item in parts if lo <= day.isoformat() <= hi]
    source_rows = _segment_rows(selected, window["scope"], credential_pin, _day(start), _day(end),
                                day, planned, stored)
    projected, fingerprints = [], []
    for row in source_rows:
        if row["settlementDate"] != day.isoformat() or row["transactionType"] != "DIVIDEND" or row["currency"] != "USD":
            continue
        ticker, net, fx = row["symbol"], row["netAmount"], row["exchangeRate"]
        if (row["settled"] is not True or row["isCancellation"] is not False
                or not isinstance(ticker, str) or not re.fullmatch(r"[A-Z][A-Z0-9.-]{0,11}", ticker)
                or ticker == "CASH" or net is None or Decimal(net) <= 0 or (fx is not None and Decimal(fx) <= 0)):
            raise ValueError("DIVIDEND_EVENT")
        projected.append({"ticker": ticker, "net_cash_usd": _decimal_text(net), "reported_fx_rate": _decimal_text(fx)})
        # The comparison also covers source facts outside the narrow write
        # projection, including tax, commission and provider time.
        normalized = {**row, **{key: _decimal_text(row[key]) for key in _DECIMAL_FIELDS}}
        if row["transactionTime"] is not None:
            normalized["transactionTime"] = _instant(row["transactionTime"]).astimezone(timezone.utc).isoformat()
        fingerprints.append(digest(normalized))
    return sorted(projected, key=digest), sorted(fingerprints)


def _read_day(day, now, state_root, evidence_root, minimum_observations=2):
    day_text = day.isoformat()
    root = state._root(state_root, private=True)
    seed = root / "seed.json"
    seed_raw = state._read_bound(seed, limit=state._MAX_SEED)
    seed_pin = state._hash(seed_raw)
    credential_pin, requests = state._load_seed(seed, seed_pin, root)
    scopes = {row["scope"]["resource"]: row["scope"] for row in requests}
    if len(scopes) != len(requests) or scopes[_RESOURCE]["source_sha256"] != source_scope_pin(_RESOURCE):
        raise ValueError("DIVIDEND_SCOPE")
    scope = scopes[_RESOURCE]
    initial_pointer = pointer_raw = state._read_pointer(root)
    newer = now
    required_run_day = now.date() - timedelta(days=now.time() < _DUE)
    observations, seen = [], set()
    for index in range(_MAX_RUNS):
        if pointer_raw is None:
            break
        pointer = state._parse_pointer(pointer_raw, seed_pin)
        name, manifest = pointer["run_folder"], pointer["manifest_sha256"]
        if name in seen:
            raise ValueError("DIVIDEND_CHAIN")
        seen.add(name)
        result, pointer_raw, files = state._bundle(Path(evidence_root) / name, evidence_root, manifest, seed_pin)
        planned, finished = _instant(result["plan"]["planned_at"]), _instant(result["finished_at"])
        if not planned <= finished <= newer:
            raise ValueError("DIVIDEND_TIME")
        newer = finished
        next_requests = state._requests(result["next_requests"])
        state._same_scopes(requests, next_requests)
        if index == 0:
            checkpoint = next(row["checkpoint"] for row in next_requests if row["scope"] == scope)
            covered = checkpoint["last_covered_day"]
            if finished.date() < required_run_day:
                return _unavailable(day_text)
            if covered is None or _day(covered) < max(day, required_run_day - timedelta(days=1)):
                return _unavailable(day_text, "CHANGED_OR_INCOMPLETE")
        for resource, observed, source, window, pin in _run_windows(result, files, name, scopes, finished):
            if resource != _RESOURCE:
                continue
            _, start, end = _window(window)
            if end >= planned.date():
                raise ValueError("DIVIDEND_WINDOW")
            if not start <= day <= end:
                continue
            if observed["status"] != "COMPLETE":
                return _unavailable(day_text, "CHANGED_OR_INCOMPLETE")
            stored = _instant(observed["stored_at"])
            try:
                rows, facts = _day_rows(source, window, credential_pin, day, planned, stored)
            except _BAD_EVIDENCE:
                return _unavailable(day_text, "CHANGED_OR_INCOMPLETE")
            if observations and (rows != observations[0]["rows"] or facts != observations[0]["facts"]):
                return _unavailable(day_text, "CHANGED_OR_INCOMPLETE")
            if not observations or stored.date() != observations[0]["at"].date():
                observations.append({"at": stored, "manifest": manifest, "window": pin, "rows": rows, "facts": facts})
        if len(observations) == minimum_observations:
            break
    if (len(observations) != minimum_observations or state._read_pointer(root) != initial_pointer
            or state._read_bound(seed, limit=state._MAX_SEED) != seed_raw):
        return _unavailable(day_text)
    rows = observations[0]["rows"]
    content = digest({"rows": rows, "source_facts": observations[0]["facts"]})
    evidence = digest({"day": day_text, "account_scope_sha256": scope["account_scope_sha256"],
                       "observations": [[item["manifest"], item["window"]] for item in observations]})
    return {"day": day_text, "status": "READY_FOR_REVIEW", "account_scope_sha256": scope["account_scope_sha256"],
            "evidence_sha256": evidence, "content_sha256": content, "rows": rows,
            "collection_pointer_sha256": state._hash(initial_pointer),
            "observed_at": observations[0]["at"].isoformat(), "observation_count": len(observations)}


def load_dividend_day(day, *, now=None, state_root=STATE_ROOT, evidence_root=EVIDENCE_ROOT, minimum_observations=2):
    """Return evidence consistency for a closed KST day, not provider finality."""
    try:
        if type(minimum_observations) is not int or minimum_observations not in (1, 2):
            raise ValueError()
        parsed = _day(day)
        checked = _kst(datetime.now(timezone.utc) if now is None else now)
        if parsed >= checked.date():
            raise ValueError()
    except _BAD_EVIDENCE:
        raise ValueError("TOSS_DIVIDEND_DAY_INVALID") from None
    try:
        return _read_day(parsed, checked, state_root, evidence_root, minimum_observations)
    except _BAD_EVIDENCE:
        return _unavailable(day)


if __name__ == "__main__":
    from probe_broker_readonly import _Parser

    parser = _Parser(description=__doc__)
    parser.add_argument("day")
    try:
        value = load_dividend_day(parser.parse_args().day)
    except ValueError:
        print(json.dumps({"status": "INVALID_DAY"}))
        raise SystemExit(1) from None
    print(json.dumps({"status": value["status"], "day": value["day"], "rows": len(value["rows"]),
                      "observation_count": value["observation_count"], "content_sha256": value["content_sha256"]}))

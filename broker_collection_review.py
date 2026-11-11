"""Read-only, bounded review of committed daily broker evidence."""
from datetime import date, datetime, timedelta, timezone
import re

import broker_collection_state as state
from broker_collection_plan import HISTORY_DATE_BASIS, KST, SNAPSHOT_RESOURCES
from broker_collection_sources import PARTITION_CONTRACT, verify_partition
from broker_fx_review import _project_history
from broker_history_projection import project_meritz, project_toss
from broker_service_storage import EVIDENCE_ROOT, STATE_ROOT
from research_observations import digest


_MAX_RUNS = 7
DETAIL_LIMIT = 250
_RESOURCES = HISTORY_DATE_BASIS.keys() | SNAPSHOT_RESOURCES
_STATUSES = {"COMPLETE", "PARTIAL", "FAILED"}
# Documented vendor-ID and market-suffix pairs in Meritz overseas holdings.
_MERITZ_MARKETS = {
    "0537": ("OQ", "US"),
    "0321": ("NY", "US"),
    "0066": ("AX", "US"),
    "0104": ("HK", "HK"),
    "0215": ("SH", "CN"),
    "0106": ("JP", "JP"),
}


def _instant(value):
    if not isinstance(value, str) or len(value) > 48:
        raise ValueError("COLLECTION_REVIEW_TIME")
    parsed = datetime.fromisoformat(value)
    if parsed.utcoffset() is None:
        raise ValueError("COLLECTION_REVIEW_TIME")
    return parsed.astimezone(KST)


def _safe_symbol(value):
    return value if isinstance(value, str) and re.fullmatch(r"[A-Z0-9][A-Z0-9.^-]{0,22}", value) else None


def _currency(value):
    return value if isinstance(value, str) and re.fullmatch(r"[A-Z]{3}", value) else None


def _holding_values(row, provider, symbol):
    if provider == "toss":
        value = row.get("marketValue")
        profit = row.get("profitLoss")
        return {
            "market": row.get("marketCountry"),
            "market_value": value.get("amount") if isinstance(value, dict) else None,
            "price": row.get("lastPrice"),
            "cost": value.get("purchaseAmount") if isinstance(value, dict) else None,
            "average_price": row.get("averagePurchasePrice"),
            "profit_loss": profit.get("amount") if isinstance(profit, dict) else None,
            "sellable_quantity": None,
        }
    vendor = row.get("ovrs_exch_vndr_idno")
    market = None
    if isinstance(vendor, str) and re.fullmatch(r"\d{4,6}", vendor):
        market = f"MZ-{vendor}"
        suffix, country = _MERITZ_MARKETS.get(vendor, (None, None))
        if symbol is not None and suffix is not None and row.get("iscd") == f"{symbol}.{suffix}":
            market = country
    return {
        "market": market,
        "market_value": row.get("frcr_vltn_amt"),
        "price": row.get("psnt_prc"),
        "cost": row.get("byov_camt"),
        "average_price": row.get("avrg_unpr"),
        "profit_loss": row.get("vltn_prls_camt"),
        "sellable_quantity": row.get("seln_able_dqty"),
    }


def _holding_row(row, provider, symbol_key, currency_key, quantity_key, include_valuation):
    symbol = _safe_symbol(row[symbol_key])
    projected = {"symbol": symbol, "currency": _currency(row[currency_key]), "quantity": row[quantity_key]}
    if include_valuation:
        projected.update(_holding_values(row, provider, symbol))
    return projected


def _snapshot_rows(resource, source, *, include_valuation=False):
    if resource == "toss.holdings":
        return [_holding_row(row, "toss", "symbol", "currency", "quantity", include_valuation)
                for row in source["rows"][:DETAIL_LIMIT]]
    if resource == "toss.cash":
        return [{"currency": _currency(row["currency"]), "buying_power": row["cashBuyingPower"]}
                for row in source["rows"][:DETAIL_LIMIT]]

    rows = (row for page in source["raw_pages"] for row in page["data"]["data"])
    if resource == "meritz.holdings":
        return [_holding_row(row, "meritz", "ovrs_stck_symb_iscd", "crcd", "rmnd_dqty", include_valuation)
                for _, row in zip(range(DETAIL_LIMIT), rows)]
    return [{"currency": _currency(row["crcd"]), "balance": row["frcr_amt"],
             "estimated_balance": row["estm_frcr_amt"]} for _, row in zip(range(DETAIL_LIMIT), rows)]


def _history_rows(resource, source, start, end, pin):
    if resource.endswith(".fx"):
        provider = resource.split(".", 1)[0]
        status, rows = _project_history(provider, date.fromisoformat(start).toordinal(),
                                        date.fromisoformat(end).toordinal(), source)
        if status != "COMPLETE":
            raise ValueError("COLLECTION_REVIEW_WINDOW")
        return rows[:DETAIL_LIMIT]

    source_rows = source["rows"][:DETAIL_LIMIT]
    if resource == "toss.transactions":
        rows = project_toss(source_rows, [], source_pin=pin)
    elif resource == "meritz.transactions":
        rows = project_meritz(source_rows, [], {}, source_pin=pin)
    else:
        rows = project_meritz([], source_rows, {}, source_pin=pin)
    if any(not start <= row["day_candidates"][0] <= end for row in rows):
        raise ValueError("COLLECTION_REVIEW_WINDOW")
    return [{
        "day": row["day_candidates"][0], "kind": row["kind"], "action": row["action"],
        "symbol": _safe_symbol(row["ticker"]), "currency": _currency(row.get("currency")),
        "quantity": row["quantity"], "amount": row.get("amount"), "amount_krw": row.get("amount_krw"),
        "net_amount": row.get("net_amount"), "cancellation": row["cancellation"],
    } for row in rows]


def _complete_rows(resource, source, window, pin, *, include_valuation=False):
    if resource in SNAPSHOT_RESOURCES:
        return _snapshot_rows(resource, source, include_valuation=include_valuation)
    start, end = window["from_day"], window["to_day"]
    if source.get("contract") != PARTITION_CONTRACT:
        return _history_rows(resource, source, start, end, pin)

    rows = []
    for segment in source["segments"]:
        projected = _history_rows(resource, segment["result"], segment["from_day"], segment["to_day"], pin)
        rows.extend(projected[:DETAIL_LIMIT - len(rows)])
        if len(rows) == DETAIL_LIMIT:
            break
    return rows


def _run_windows(result, files, folder_name, scope_map, finished):
    windows, outcomes = result["plan"]["windows"], result["outcomes"]
    if not 1 <= len(windows) == len(outcomes) <= len(_RESOURCES):
        raise ValueError("COLLECTION_REVIEW_RUN")
    if digest(result["plan"]) != result["plan_sha256"]:
        raise ValueError("COLLECTION_REVIEW_RUN")
    seen = set()
    for index, (window, outcome) in enumerate(zip(windows, outcomes), 1):
        resource = window["scope"]["resource"]
        status = outcome["status"]
        if (resource in seen or scope_map.get(resource) != window["scope"]
                or window != outcome["window"] or status not in _STATUSES
                or window["date_basis"] != HISTORY_DATE_BASIS.get(resource)):
            raise ValueError("COLLECTION_REVIEW_WINDOW")
        seen.add(resource)
        observed = {"status": status, "from_day": window["from_day"], "to_day": window["to_day"],
                    "row_count": None, "stored_at": None, "attempt_at": finished.isoformat()}
        pin = outcome["evidence_sha256"]
        if pin is None:
            if status != "FAILED":
                raise ValueError("COLLECTION_REVIEW_WINDOW")
            yield resource, observed, None, window, pin
            continue
        raw = files[f"window_{index:02d}.json"]
        evidence = state._parse(raw)
        reply = evidence["source_reply"]
        if (state._hash(raw) != pin or evidence["run_id"] != folder_name or evidence["scope_window"] != window
                or reply["window"] != window or reply["status"] != (outcome["source_status"] or "FAILED")
                or status == "COMPLETE" and reply["status"] != status):
            raise ValueError("COLLECTION_REVIEW_WINDOW")
        stored = _instant(evidence["recorded_at"])
        if stored > finished:
            raise ValueError("COLLECTION_REVIEW_TIME")
        source = reply["result"]
        verify_partition(reply)
        summary = source.get("summary", source)
        row_count = summary.get("row_count")
        if status == "COMPLETE" and summary.get("status") != status:
            raise ValueError("COLLECTION_REVIEW_WINDOW")
        if type(row_count) is not int or row_count < 0:
            if status == "COMPLETE":
                raise ValueError("COLLECTION_REVIEW_COUNT")
            row_count = None
        observed.update(row_count=row_count, stored_at=stored.isoformat())
        yield resource, observed, source, window, pin


def load_broker_collection_review(*, state_root=STATE_ROOT, evidence_root=EVIDENCE_ROOT, now=None,
                                  include_valuation=False):
    """Follow only the protected current pointer and its manifest-pinned predecessors."""
    try:
        now = (datetime.now(timezone.utc) if now is None else now).astimezone(KST)
        root = state._root(state_root, private=True)
        seed = root / "seed.json"
        # This read-only view trusts the protected local seed and compares the
        # same bytes to every pointer. The collector separately pins its SHA.
        seed_pin = state._hash(state._read_bound(seed, limit=state._MAX_SEED))
        _, seed_requests = state._load_seed(seed, seed_pin, root)
        scope_map = {row["scope"]["resource"]: row["scope"] for row in seed_requests}
        if len(scope_map) != len(seed_requests):
            raise ValueError("COLLECTION_REVIEW_SCOPE")
        pointer_raw = state._read_pointer(root)
        requests, latest_attempt, complete = seed_requests, {}, {}
        finished_at, newer_time = None, now
        chain_limited, seen = False, set()
        for index in range(_MAX_RUNS):
            if pointer_raw is None:
                break
            pointer = state._parse_pointer(pointer_raw, seed_pin)
            name = pointer["run_folder"]
            if name in seen:
                raise ValueError("COLLECTION_REVIEW_CHAIN")
            seen.add(name)
            result, previous, files = state._bundle(
                evidence_root / name, evidence_root, pointer["manifest_sha256"], seed_pin)
            finished = _instant(result["finished_at"])
            if finished > newer_time:
                raise ValueError("COLLECTION_REVIEW_TIME")
            newer_time = finished
            if index == 0:
                finished_at = finished.isoformat()
                requests = state._requests(result["next_requests"])
                state._same_scopes(seed_requests, requests)
            for resource, observed, source, window, pin in _run_windows(result, files, name, scope_map, finished):
                if resource in SNAPSHOT_RESOURCES:
                    observed.update(run_evidence=pointer["manifest_sha256"], evidence_sha256=pin,
                                    account_scope_sha256=window["scope"]["account_scope_sha256"])
                latest_attempt.setdefault(resource, observed)
                if observed["status"] == "COMPLETE" and resource not in complete:
                    rows = _complete_rows(resource, source, window, pin, include_valuation=include_valuation)
                    if len(rows) != min(DETAIL_LIMIT, observed["row_count"]):
                        raise ValueError("COLLECTION_REVIEW_COUNT")
                    complete[resource] = {**observed, "rows": rows}
            pointer_raw = previous
            if set(complete) == set(scope_map):
                break
        else:
            chain_limited = pointer_raw is not None

        yesterday = now.date() - timedelta(days=1)
        resources = {}
        for request in requests:
            resource, checkpoint = request["scope"]["resource"], request["checkpoint"]
            last_day, gap_days = None, None
            if checkpoint is not None:
                last_day = checkpoint["last_covered_day"]
                if last_day is None:
                    gap_days = max(0, (yesterday - date.fromisoformat(checkpoint["coverage_start"])).days + 1)
                else:
                    gap_days = max(0, (yesterday - date.fromisoformat(last_day)).days)
            resources[resource] = {
                "last_day": last_day, "gap_days": gap_days, "attempt": latest_attempt.get(resource),
                "complete": complete.get(resource),
            }
        return {"checked_at": now.isoformat(), "last_run_at": finished_at, "resources": resources,
                "chain_limited": chain_limited}
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError):
        raise ValueError("COLLECTION_REVIEW_UNAVAILABLE") from None

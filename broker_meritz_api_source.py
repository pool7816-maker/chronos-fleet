"""Corroborate API-reported USD settlement against protected collection pages."""
from datetime import date, datetime, timezone
from pathlib import Path
import uuid

import broker_collection_state as state
from broker_collection_review import _run_windows
from broker_collection_sources import PARTITION_CONTRACT
from broker_collection_plan import KST
from broker_meritz_settlement import MAX_SOURCE_RUNS, api_bundle, verify, number, day, pin, text
from broker_review_store import _read_latest_sources, _bound_symbols
from broker_service_storage import STATE_ROOT, EVIDENCE_ROOT
from platform_api_core import digest
from collections import Counter

MODE = "API_REPORTED_SETTLEMENT"


def _with_latest_resources(history, account_pin):
    """Keep independent request windows, selecting the newest complete whole day."""
    from copy import deepcopy
    root = state._root(STATE_ROOT, private=True)
    seed_pin = state._hash(state._read_bound(root / "seed.json", limit=state._MAX_SEED))
    _, requests = state._load_seed(root / "seed.json", seed_pin, root)
    scopes = {row["scope"]["resource"]: row["scope"] for row in requests}
    initial = pointer_raw = state._read_pointer(root)
    first, last = history["scope"]["from_date"], history["scope"]["to_date"]
    resources = {name: [{"from_day": first, "to_day": last, "resource": history["resources"][name]}]
                 for name in ("orders", "details", "transactions")}
    found, seen = set(), set()
    newer = {name: [] for name in resources}
    covered = {name: set() for name in resources}
    latest_complete_hi = {name: None for name in ("orders", "transactions")}
    deferred_failed = {name: set() for name in ("orders", "transactions")}
    for _ in range(MAX_SOURCE_RUNS):
        if pointer_raw is None:
            break
        pointer = state._parse_pointer(pointer_raw, seed_pin)
        folder = pointer["run_folder"]
        if folder in seen:
            raise ValueError("MERITZ_SETTLEMENT_CHAIN")
        seen.add(folder)
        result, pointer_raw, files = state._bundle(Path(EVIDENCE_ROOT) / folder, EVIDENCE_ROOT,
                                                  pointer["manifest_sha256"], seed_pin)
        for resource, observed, raw, window, _ in _run_windows(result, files, folder, scopes,
                                                              datetime.fromisoformat(result["finished_at"])):
            if resource not in ("meritz.transactions", "meritz.overseas_orders"):
                continue
            name = "orders" if resource.endswith("overseas_orders") else "transactions"
            parts = raw["segments"] if raw.get("contract") == PARTITION_CONTRACT else [
                {"from_day": window["from_day"], "to_day": window["to_day"], "result": raw}]
            selected = []
            for part in parts:
                lo, hi = (date.fromisoformat(part[key]).toordinal() for key in ('from_day','to_day'))
                if not 0 <= hi-lo <= 32:raise ValueError('MERITZ_SETTLEMENT_API_SCOPE')
                days = set(range(lo,hi+1))
                if days <= covered[name]:continue  # a newer complete whole-day observation supersedes it
                if scopes[resource]["account_scope_sha256"] != account_pin:
                    raise ValueError("MERITZ_SETTLEMENT_LATEST_INCOMPLETE")
                if observed["status"] != "COMPLETE":
                    # A prior FAILED attempt whose end day was already recovered by a newer COMPLETE
                    # collection only leaves older overlap days; require those days to be covered
                    # completely by earlier COMPLETE runs in this chain (zero gaps). PARTIAL responses
                    # and unrecovered failures always fail closed.
                    if (observed["status"] == "FAILED"
                            and latest_complete_hi[name] is not None
                            and hi <= latest_complete_hi[name]):
                        deferred_failed[name].update(days - covered[name])
                        continue
                    raise ValueError("MERITZ_SETTLEMENT_LATEST_INCOMPLETE")
                selected.append(part);covered[name].update(days)
                latest_complete_hi[name] = hi if latest_complete_hi[name] is None else max(latest_complete_hi[name], hi)
            if not selected:continue
            newer[name].append([{"from_day": part["from_day"], "to_day": part["to_day"], "resource": part["result"]}
                                for part in selected])
            if name == "orders":
                newer["details"].append([{"from_day": part["from_day"], "to_day": part["to_day"],
                                             "resource": part["result"]["settlement_details"]}
                                            for part in selected if "settlement_details" in part["result"]])
            found.add(resource)
            first = min(first, *(part['from_day'] for part in selected))
            last = max(last, *(part['to_day'] for part in selected))
    if any(deferred_failed[name] - covered[name] for name in ("orders", "transactions")):
        raise ValueError("MERITZ_SETTLEMENT_LATEST_INCOMPLETE")
    if len(found) != 2 or state._read_pointer(root) != initial:
        raise ValueError("MERITZ_SETTLEMENT_SOURCE_CHANGED")
    # API validation replaces complete calendar days in list order. Preserve all
    # intermediate windows and apply the newest last, including reported zero rows.
    for name in resources:
        for parts in reversed(newer[name]):resources[name].extend(parts)
    return deepcopy({"contract": "chronos.meritz_settlement_sources.v1", "provider": "meritz",
                     "scope": {"from_date": first, "to_date": last}, "summary": {"status": "COMPLETE"},
                     "collection_head_sha256": state._hash(initial), "resources": resources})


def _corroborate(bundle, account_pin):
    root = state._root(STATE_ROOT, private=True)
    seed_pin = state._hash(state._read_bound(root / "seed.json", limit=state._MAX_SEED))
    _, requests = state._load_seed(root / "seed.json", seed_pin, root)
    scopes = {row["scope"]["resource"]: row["scope"] for row in requests}
    scope = scopes["meritz.transactions"]
    if scope["account_scope_sha256"] != account_pin:
        raise ValueError("MERITZ_SETTLEMENT_ACCOUNT")
    current = pointer_raw = state._read_pointer(root)
    target = bundle["review"]["settlement_day"]
    seen = set()
    newer_complete_hi = None
    for _ in range(MAX_SOURCE_RUNS):
        if pointer_raw is None:
            break
        pointer = state._parse_pointer(pointer_raw, seed_pin)
        name = pointer["run_folder"]
        if name in seen:
            raise ValueError("MERITZ_SETTLEMENT_CHAIN")
        seen.add(name)
        result, pointer_raw, files = state._bundle(Path(EVIDENCE_ROOT) / name, EVIDENCE_ROOT,
                                                  pointer["manifest_sha256"], seed_pin)
        finished = datetime.fromisoformat(result["finished_at"])
        for resource, observed, raw_source, window, evidence_pin in _run_windows(result, files, name, scopes, finished):
            if resource != "meritz.transactions":
                continue
            if observed["status"] == "COMPLETE":
                newer_complete_hi = (window["to_day"] if newer_complete_hi is None
                                     else max(newer_complete_hi, window["to_day"]))
            if not window["from_day"] <= target <= window["to_day"]:
                continue
            if observed["status"] != "COMPLETE":
                if (observed["status"] == "FAILED"
                        and newer_complete_hi is not None
                        and window["to_day"] <= newer_complete_hi):
                    continue
                raise ValueError("MERITZ_SETTLEMENT_LATEST_INCOMPLETE")
            sources = ([part["result"] for part in raw_source["segments"]]
                       if raw_source.get("contract") == PARTITION_CONTRACT else [raw_source])
            rows = [row for value in sources for row in value["rows"] if day(row["tr_date"], compact=True) == target]
            if sorted(map(digest, rows)) != sorted(map(digest, bundle["transactions"])):
                raise ValueError("MERITZ_SETTLEMENT_LATEST_CHANGED")
            if state._read_pointer(root) != current:
                raise ValueError("MERITZ_SETTLEMENT_SOURCE_CHANGED")
            return digest({"head": state._hash(current), "manifest": pointer["manifest_sha256"], "evidence": evidence_pin})
    raise ValueError("MERITZ_SETTLEMENT_RECONFIRMATION_REQUIRED")


def _deduplicated_orders_by_day(history):
    """Apply the same whole-day replacement rule as api_bundle for order lookup."""
    days = {}
    for part in history["resources"]["orders"]:
        lo, hi = date.fromisoformat(part["from_day"]), date.fromisoformat(part["to_day"])
        selected_days = {date.fromordinal(o).isoformat(): [] for o in range(lo.toordinal(), hi.toordinal() + 1)}
        for row in part["resource"]["rows"]:
            selected_days[day(row["oder_date"], compact=True)].append(row)
        days.update(selected_days)
    return days


def _baseline_order_identity(orders_by_day, order_day, order_no, symbols):
    """Resolve root event_key and economic identity for an aged-out baseline order."""
    day_orders = orders_by_day.get(order_day) or []
    selected = [row for row in day_orders if number(row["oder_no"]) == number(order_no)]
    if len(selected) != 1:
        return None
    order = selected[0]
    if order.get("crcd") != "USD" or order.get("seln_byov_clcd") not in ("1", "2"):
        return None
    action = {"1": "SELL", "2": "BUY"}[order["seln_byov_clcd"]]
    ticker = symbols.get(order.get("iscd"))
    if not ticker:
        return None
    root, chain = order, set()
    while number(root["orgl_oder_no"], zero=True) > 0:
        if (root.get("oder_rctf_cncl_cls_code") != "1"
                or len(chain) >= 8 or root["oder_no"] in chain):
            return None
        chain.add(root["oder_no"])
        parents = [row for row in day_orders
                   if row["oder_date"] == order["oder_date"]
                   and number(row["oder_no"]) == number(root["orgl_oder_no"])]
        if len(parents) != 1:
            return None
        root = parents[0]
        if (any(root.get(key) != order.get(key) for key in ("iscd", "crcd", "seln_byov_clcd"))
                or number(root["cntg_dqty"], zero=True) != 0
                or number(root["cntg_camt"], zero=True) != 0):
            return None
    if root.get("oder_rctf_cncl_cls_code") != "0":
        return None
    root_day = day(root["oder_date"], compact=True)
    root_no = int(number(root["oder_no"]))
    return {
        "event_key": f"{root_day}:{root_no}",
        "order_day": order_day,
        "order_no": int(number(order["oder_no"])),
        "ticker": ticker,
        "action": action,
        "currency": "USD",
        "quantity": text(number(order["cntg_dqty"])),
        "price": text(number(order["cntg_crnc_prc"])),
        "gross_usd": text(number(order["cntg_camt"])),
    }


def _ledger_has_reconciled_order(con, config, expected):
    """Verify an aged-out baseline order has an intact, matching active ledger head."""
    from broker_trade_read import head
    previous = head(con, config["account_uuid"], expected["event_key"])
    if previous is None or not previous.get("rows"):
        return False
    source = previous.get("source") or {}
    if source.get("operation") not in ("BROKER_MERITZ_TRADE_IMPORT", "BROKER_MERITZ_TRADE_REVISE"):
        return False
    if (source.get("account_uuid") != config["account_uuid"]
            or source.get("account_scope_sha256") != config["account_scope_sha256"]
            or source.get("event_key") != expected["event_key"]):
        return False
    return all(source.get(field) == expected[field] for field in (
        "order_day", "order_no", "ticker", "action", "currency", "quantity", "price", "gross_usd"))


def _count_unreconciled_aged_baseline(history, config, symbols, candidates):
    """Return how many aged-out baseline candidates lack verified ledger records."""
    if not candidates:
        return 0
    try:
        orders_by_day = _deduplicated_orders_by_day(history)
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
        return len(candidates)
    unreconciled = 0
    identities = []
    for order_day, order_no in candidates:
        try:
            expected = _baseline_order_identity(orders_by_day, order_day, order_no, symbols)
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
            expected = None
        if expected is None:
            unreconciled += 1
        else:
            identities.append(expected)
    if not identities:
        return unreconciled
    try:
        from decision_snapshot import active_connection
        active = active_connection()
        if active is not None:
            for expected in identities:
                try:
                    if not _ledger_has_reconciled_order(active, config, expected):
                        unreconciled += 1
                except Exception:
                    unreconciled += 1
            return unreconciled
        from platform_api_core import readonly_snapshot
        with readonly_snapshot() as snapshot:
            con = snapshot.connection
            for expected in identities:
                try:
                    if not _ledger_has_reconciled_order(con, config, expected):
                        unreconciled += 1
                except Exception:
                    unreconciled += 1
        return unreconciled
    except Exception:
        return unreconciled + len(identities)


def load_api_reviews(config):
    """No new collection or financial writes. Return only corroborated events."""
    pinned, files = _read_latest_sources()
    identity = files["account_bindings.json"]["meritz"]["identity"]
    if digest(identity) != pin(config["source_identity_sha256"]):
        raise ValueError("MERITZ_SETTLEMENT_ACCOUNT")
    history = _with_latest_resources(files["meritz_history.json"], config["account_scope_sha256"])
    from broker_rollforward_store import load_published
    _, publication, current = load_published()
    if not current or publication is None:
        raise ValueError("MERITZ_SETTLEMENT_PUBLICATION_REQUIRED")
    symbols = dict(publication["meritz_symbols"])
    for key, value in _bound_symbols(files["meritz_snapshot.json"]).items():
        if key in symbols and symbols[key] != value:
            raise ValueError("MERITZ_SETTLEMENT_SYMBOL_CONFLICT")
        symbols[key] = value
    results, rejected = {}, 0
    # The selected order observations are still validated against all competing
    # orders and the latest complete cash day inside api_bundle.
    orders = [row for part in history["resources"]["orders"] for row in part["resource"]["rows"]]
    keys = sorted({(day(row["oder_date"], compact=True), row["oder_no"]) for row in orders
                   if row.get("crcd") == "USD" and number(row["cntg_dqty"], zero=True) > 0})
    if len(keys) > 64:
        raise ValueError("MERITZ_SETTLEMENT_REVIEW_LIMIT")
    baseline_end = date.fromisoformat(history["resources"]["transactions"][0]["to_day"])
    recent_tx = history["resources"]["transactions"][1:]
    retained_tx_start = min((date.fromisoformat(part["from_day"]) for part in recent_tx), default=None)
    baseline_aged_out = (
        retained_tx_start is not None
        and (retained_tx_start - baseline_end).days > 1
    )
    aged_baseline_candidates = []
    for order_day, order_no in keys:
        try:
            bundle = api_bundle(history, account_uuid=config["account_uuid"],
                                account_scope_sha256=config["account_scope_sha256"], source_manifest_sha256=pinned["manifest_sha256"],
                                order_day=order_day, order_no=order_no, symbols=symbols)
            value = verify(bundle, today=datetime.now(timezone.utc).astimezone(KST).date().isoformat())
            if value["trade_day"] < config["first_day"]:
                continue
            evidence = _corroborate(bundle, config["account_scope_sha256"])
            review_id = str(uuid.uuid5(uuid.UUID(config["account_uuid"]), value["event_key"]))
            if review_id in results:
                raise ValueError("MERITZ_SETTLEMENT_ORDER_ID")
            results[review_id] = (value, digest({"bundle": digest(bundle), "corroboration": evidence}))
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError) as exc:
            code = str(exc)
            if code == "MERITZ_SETTLEMENT_RECONFIRMATION_REQUIRED":
                continue  # outside retained recent coverage; explicit historical recheck remains separate
            if (baseline_aged_out
                    and date.fromisoformat(order_day) <= baseline_end
                    and code in ("MERITZ_SETTLEMENT_API_COVERAGE_GAP", "MERITZ_SETTLEMENT_CASH_ROW_AMBIGUOUS")):
                aged_baseline_candidates.append((order_day, order_no))
                continue  # defer exclusion until verified against actual ledger records below
            rejected += 1
    if aged_baseline_candidates:
        rejected += _count_unreconciled_aged_baseline(history, config, symbols, aged_baseline_candidates)
    # A settled cash movement without an eligible order must remain visible as
    # an exception, including older GTC orders outside the normal order window.
    newest_days = {}
    for part in history["resources"]["transactions"][1:]:
        days = {day(row["tr_date"], compact=True) for row in part["resource"]["rows"]}
        for selected_day in days:
            newest_days[selected_day] = [row for row in part["resource"]["rows"]
                                         if day(row["tr_date"], compact=True) == selected_day]
    observed = Counter(digest(row) for selected_day, rows in newest_days.items() if selected_day >= config["first_day"]
                       for row in rows if row.get("smcd") in {"255060","255070","255030","255040"})
    matched = Counter(value[0]["cash_row_sha256"] for value in results.values())
    rejected = max(rejected, sum((observed-matched).values()))
    return results, rejected

"""Current-day broker observations, separate from closed-day checkpoints."""
from datetime import datetime, timezone
from pathlib import Path

import broker_collection_state as state
from broker_collection_plan import HISTORY_DATE_BASIS, KST
from broker_collection_review import _run_windows
from broker_collection_sources import verify_partition
from broker_service_storage import EVIDENCE_ROOT, STATE_ROOT

CONTRACT = "chronos.broker_intraday.v1"


def attach(reply, window, *, now, fetch):
    """Keep a complete or failed current-day attempt without advancing a day."""
    today = now.astimezone(KST).date().isoformat()
    selected = {**window, "mode": "OVERLAP", "from_day": today, "to_day": today}
    try:
        current = fetch(selected)
        if current["window"] != selected:
            raise ValueError("INTRADAY_SCOPE")
        verify_partition(current)
    except Exception:
        current = {"window": selected, "status": "FAILED", "result": {},
                   "reason_codes": ["INTRADAY_READ_FAILED"]}
    return {**reply, "result": {**reply["result"], "intraday": {
        "contract": CONTRACT, "read_only": True, "reply": current}}}


def load(*, now=None, state_root=STATE_ROOT, evidence_root=EVIDENCE_ROOT, symbols=None):
    """Read newest attempts, never carrying a failed/old day forward as fresh."""
    from broker_rollforward_sources import _complete_rows
    now = (now or datetime.now(timezone.utc)).astimezone(KST)
    today = now.date().isoformat()
    root = state._root(state_root, private=True)
    raw_seed = state._read_bound(root / "seed.json", limit=state._MAX_SEED)
    seed_pin = state._hash(raw_seed)
    credential, requests = state._load_seed(root / "seed.json", seed_pin, root)
    scopes = {r["scope"]["resource"]: r["scope"] for r in requests}
    head = pointer_raw = state._read_pointer(root)
    resources, rows, seen = {}, [], set()
    for _ in range(8):
        if pointer_raw is None or all(name in resources for name in HISTORY_DATE_BASIS):
            break
        pointer = state._parse_pointer(pointer_raw, seed_pin)
        folder = pointer["run_folder"]
        if folder in seen:
            raise ValueError("INTRADAY_CHAIN")
        seen.add(folder)
        result, pointer_raw, files = state._bundle(Path(evidence_root) / folder, evidence_root,
                                                  pointer["manifest_sha256"], seed_pin)
        finished = datetime.fromisoformat(result["finished_at"])
        if finished.utcoffset() is None or finished > now:
            raise ValueError("INTRADAY_CLOCK")
        for resource, _, source, window, pin in _run_windows(result, files, folder, scopes, finished):
            if resource not in HISTORY_DATE_BASIS or resource in resources:
                continue
            resources[resource] = {"status": "NOT_COLLECTED", "rows": 0, "day": today}
            current = source.get("intraday") if source is not None else None
            if current is None:
                continue
            if current.get("contract") != CONTRACT or current.get("read_only") is not True:
                raise ValueError("INTRADAY_CONTRACT")
            reply = current["reply"]
            selected = reply["window"]
            if (selected["scope"] != window["scope"] or selected["date_basis"] != window["date_basis"]
                    or selected["mode"] != "OVERLAP" or selected["from_day"] != selected["to_day"]
                    or selected["from_day"] != finished.astimezone(KST).date().isoformat()):
                raise ValueError("INTRADAY_SCOPE")
            if selected["from_day"] != today:
                resources[resource]["status"] = "STALE"
                if resource == 'toss.transactions':
                    resources['toss.current_orders'] = {'status':'STALE','rows':0,'day':today}
                continue
            if resource == 'toss.transactions':
                orders=current.get('orders')
                resources['toss.current_orders']={'status':'NOT_COLLECTED','rows':0,'day':today}
                if orders is not None:
                    resources['toss.current_orders']['status']='INCOMPLETE'
                    if orders.get('summary',{}).get('status')=='COMPLETE':
                        from broker_toss_orders import project as project_orders
                        values=project_orders(orders,window['scope'],credential,finished=finished,source_pin=pin)
                        rows.extend(values)
                        resources['toss.current_orders']={'status':'CURRENT','rows':len(values),'day':today}
            if reply["status"] != "COMPLETE":
                resources[resource]["status"] = "INCOMPLETE"
                continue
            verify_partition(reply)
            values = _complete_rows(resource, reply["result"], selected, pin, credential, symbols or {})
            resources[resource] = {"status": "CURRENT", "rows": len(values), "day": today}
            for row in values:
                rows.append({**row, "resource": resource, "source_day": today, "provisional": True})
    if state._read_pointer(root) != head or state._read_bound(root / "seed.json", limit=state._MAX_SEED) != raw_seed:
        raise ValueError("INTRADAY_CHANGED")
    for resource in HISTORY_DATE_BASIS:
        resources.setdefault(resource, {"status": "NOT_COLLECTED", "rows": 0, "day": today})
    resources.setdefault('toss.current_orders',{'status':'NOT_COLLECTED','rows':0,'day':today})
    return {"day": today, "rows": rows, "resources": resources,
            "current": all(r["status"] == "CURRENT" for r in resources.values())}

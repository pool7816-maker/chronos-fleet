"""Read-only current DB knowledge -> Annex shadow inputs, never historical vintage.

The caller owns one transaction. Portfolio prices have no retrieval lineage: the
read cutoff is only OPERATIONAL_KNOWN_AT, and retrieved_at/released_at stay null.
Unconfigured weekly freshness gates remain blocked; caller overrides are research
assumptions carried in the batch, not production policy changes.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import timedelta
import hashlib
import math
from pathlib import Path
from zoneinfo import ZoneInfo

import config
from analyzers.annex_state import SIGNALS, SNAPSHOT_CONTRACT, rules_sha256, _validate_snapshot
from analyzers.execution_lineage import _is_xnys_session, latest_completed_xnys_session
from research_observations import ResearchError, day, digest, encode, instant, keys, number, read_json

CONTRACT = "chronos.annex_operational_source_batch.v1"
AVAILABILITY = "OPERATIONAL_KNOWN_AT"
MAX_BYTES = 4_000_000
WINDOW_DAYS = 430
NAMES = ("ICSA", "NFCI_LEVERAGE", "VIX", "VIX3M", "INDEED_POSTINGS", "SAHM_RULE", "HY_SPREAD", "MOVE")
COLUMNS = {
    "market_indicators": ("id", "date", "keyword", "value"),
    "indicator_meta": ("date", "keyword", "source", "source_series", "observation_date", "retrieved_at",
                       "run_id", "fetch_status", "derivation_version", "inputs_json"),
    "portfolio_etf": ("id", "date", "ticker", "price", "price_asof"),
    "collection_run": ("run_id", "materialization_date", "started_at", "finished_at", "status", "missing_keys_json"),
    "collection_stage": ("run_id", "name", "status", "critical", "rows_written"),
}


def producer_identity():
    root = Path(__file__).resolve().parent
    files = ("annex_sources.py", "analyzers/annex_state.py", "analyzers/execution_lineage.py",
             "analyzers/regime.py", "research_observations.py")
    return {"code": {name: hashlib.sha256((root / name).read_text(encoding="utf-8").replace("\r\n", "\n").encode()).hexdigest()
                     for name in files}, "rules_sha256": rules_sha256(),
            "quality_policy_sha256": digest(config.DATA_QUALITY)}


def _bounded(value):
    if len(encode(value)) > MAX_BYTES:
        raise ResearchError("ANNEX_SOURCE_SIZE")
    return value


def capture_raw(con, decision_at):
    """Only SELECT/PRAGMA table_info; no new connection, DDL, writes or collection."""
    if not con.in_transaction:
        raise ResearchError("ANNEX_SOURCE_TRANSACTION_REQUIRED")
    cutoff = instant(decision_at)
    end = cutoff.astimezone(ZoneInfo("Asia/Seoul")).date().isoformat()
    start = (day(end) - timedelta(days=WINDOW_DAYS)).isoformat()
    schemas, rows = {}, {}
    for table, required in COLUMNS.items():
        columns = [r[1] for r in con.execute(f"PRAGMA table_info({table})")]
        schemas[table] = [c for c in required if c in columns]
        rows[table] = []
        if not set(required) <= set(columns):
            continue
        if table in ("market_indicators", "indicator_meta"):
            placeholders = ",".join("?" for _ in NAMES)
            sql = f"SELECT {','.join(required)} FROM {table} WHERE date>=? AND date<=? AND keyword IN ({placeholders}) ORDER BY date,keyword"
            args = (start, end, *NAMES)
            limit = 9000
        elif table == "portfolio_etf":
            sql = f"SELECT {','.join(required)} FROM {table} WHERE date>=? AND date<=? AND ticker='QQQ' ORDER BY date,id"
            args, limit = (start, end), 800
        elif table == "collection_run":
            sql = f"SELECT {','.join(required)} FROM {table} ORDER BY started_at DESC,run_id DESC"
            args, limit = (), 1
        else:
            run = rows["collection_run"]
            if not run:
                continue
            sql = f"SELECT {','.join(required)} FROM {table} WHERE run_id=? ORDER BY name"
            args, limit = (run[0][0],), 100
        values = con.execute(sql + " LIMIT ?", (*args, limit + 1)).fetchall()
        if len(values) > limit and table != "collection_run":
            raise ResearchError("ANNEX_SOURCE_ROW_LIMIT")
        rows[table] = [list(row) for row in values[:limit]]
    return _bounded({"schemas": schemas, "rows": rows})


def _continuous(history, weekly=False):
    for a, b in zip(history, history[1:]):
        expected = day(a["date"]) + timedelta(days=7 if weekly else 1)
        while not weekly and not _is_xnys_session(expected):
            expected += timedelta(days=1)
        if expected != day(b["date"]):
            return False
    return bool(history)


def _tail(history, predicate):
    count = 0
    for row in reversed(history):
        if not predicate(row["value"]):
            break
        count += 1
    return count


def derive(raw, decision_at, weekly_age_limits=None):
    """Pure projection of consumed rows; raw unknowns remain explicit diagnostics."""
    keys(raw, ("schemas", "rows"))
    keys(raw["schemas"], COLUMNS)
    keys(raw["rows"], COLUMNS)
    limits = dict(weekly_age_limits or {})
    keys(limits, (), ("NFCI_LEVERAGE", "INDEED_POSTINGS"))
    if any(type(v) is not int or not 0 <= v <= 365 for v in limits.values()):
        raise ResearchError("ANNEX_WEEKLY_AGE_LIMIT")
    for table, required in COLUMNS.items():
        if (not isinstance(raw["rows"][table], list) or any(not isinstance(r, list) or len(r) != len(required) for r in raw["rows"][table])
                or raw["schemas"][table] != [c for c in required if c in raw["schemas"][table]]):
            raise ResearchError("ANNEX_SOURCE_ROW_SHAPE")
    _bounded(raw)
    cutoff = instant(decision_at)
    completed = day(latest_completed_xnys_session(decision_at)["latest_completed_session_date"])
    diagnostics = {k: [] for k in (*NAMES, "QQQ_PRICE")}
    history, qualities, available = {}, {}, []
    meta = {(r[0], r[1]): dict(zip(COLUMNS["indicator_meta"], r)) for r in raw["rows"]["indicator_meta"]}
    for name in NAMES:
        values = [dict(zip(COLUMNS["market_indicators"], r)) for r in raw["rows"]["market_indicators"] if r[2] == name]
        selected, invalid = {}, set()
        for row in values:
            m = meta.get((row["date"], name))
            try:
                if not m or m["fetch_status"] != "ok" or not m["run_id"] or not m["source_series"] or m["source"] in (None, "", "unknown"):
                    raise ResearchError("LINEAGE_MISSING_OR_FAILED")
                observed = day(m["observation_date"])
                retrieved = instant(m["retrieved_at"])
                if retrieved > cutoff or observed > completed or observed > day(row["date"]):
                    raise ResearchError("FUTURE_OR_INCOMPLETE_OBSERVATION")
                number(row["value"], 1e-12 if name in ("ICSA", "INDEED_POSTINGS", "VIX", "VIX3M", "MOVE") else 0 if name == "HY_SPREAD" else None)
                if name in ("VIX", "VIX3M", "MOVE", "HY_SPREAD") and (not _is_xnys_session(observed) or
                        observed > day(latest_completed_xnys_session(m["retrieved_at"])["latest_completed_session_date"])):
                    raise ResearchError("NON_SESSION_OBSERVATION")
                item = {"date": observed.isoformat(), "value": row["value"], "retrieved_at": m["retrieved_at"]}
                previous = selected.get(item["date"])
                if previous and instant(previous["retrieved_at"]) == retrieved and previous["value"] != item["value"]:
                    raise ResearchError("AMBIGUOUS_RETRIEVAL")
                if previous is None or instant(previous["retrieved_at"]) <= retrieved:
                    selected[item["date"]] = item
            except (ValueError, TypeError, KeyError) as exc:
                invalid.add(row["id"])
                diagnostics[name].append(str(exc))
        h = sorted(selected.values(), key=lambda r: r["date"])
        history[name] = h
        quality = "MISSING" if not values else "FAILED" if max(values, key=lambda r: (r["date"], r["id"]))["id"] in invalid else "VALID"
        if quality == "VALID" and not h:
            quality = "FAILED"
        if quality == "VALID":
            latest = day(h[-1]["date"])
            if name in ("VIX", "VIX3M", "MOVE", "HY_SPREAD"):
                if latest != completed:
                    quality = "STALE"
                if name in config.DATA_QUALITY["flatline_watch"]:
                    tail = h[-int(config.DATA_QUALITY["flatline_days"]):]
                    if len(tail) == int(config.DATA_QUALITY["flatline_days"]) and _continuous(tail) and len({r["value"] for r in tail}) == 1:
                        quality = "FAILED"
                        diagnostics[name].append("FLATLINE")
            elif name in ("NFCI_LEVERAGE", "INDEED_POSTINGS"):
                if name not in limits:
                    quality = "FAILED"
                    diagnostics[name].append("WEEKLY_AGE_POLICY_UNSET")
                elif (completed - latest).days > limits[name]:
                    quality = "STALE"
            else:
                age = sum((latest + timedelta(days=i)).weekday() < 5 for i in range(1, (completed-latest).days+1))
                if age > config.DATA_QUALITY["core"][name]:
                    quality = "STALE"
        qualities[name] = quality
        available.extend(r["retrieved_at"] for r in h)

    # Source failures block source state; account/regime publication failure must
    # not erase independently observed core events. No unexplained failed run is accepted.
    runs = raw["rows"]["collection_run"]
    run_failed = not bool(runs)
    missing = []
    stages = raw["rows"]["collection_stage"]
    stage_status = {r[1]: r[2] for r in stages}
    non_source_failures = {"portfolio_etf", "portfolio_snapshot", "regime", "strategy_policy_snapshot", "execution_ledger"}
    failed_critical = {r[1] for r in stages if r[2] == "failed" and r[3] == 1}
    if runs:
        run = dict(zip(COLUMNS["collection_run"], runs[0]))
        try:
            started, finished = instant(run["started_at"]), instant(run["finished_at"])
            if finished > cutoff or started > finished or run["status"] not in ("ok", "degraded", "failed"):
                raise ResearchError("LATEST_RUN_FAILED_OR_INCOMPLETE")
            if run["status"] == "failed" and not (stage_status.get("indicators") == "ok" and failed_critical
                    and failed_critical <= non_source_failures):
                raise ResearchError("LATEST_RUN_SOURCE_FAILURE_UNEXPLAINED")
            missing = read_json(run["missing_keys_json"].encode("utf-8"))
            if not isinstance(missing, list) or not all(isinstance(v, str) for v in missing):
                raise ResearchError("LATEST_RUN_INVALID")
            for name in NAMES:
                values = [r for r in raw["rows"]["market_indicators"] if r[2] == name]
                latest = max(values, key=lambda r: (r[1], r[0])) if values else None
                m = meta.get((latest[1], name)) if latest else None
                if latest and (not m or m["run_id"] != run["run_id"]):
                    qualities[name] = "FAILED"
                    diagnostics[name].append("SOURCE_RUN_NOT_CURRENT")
                if name in missing:
                    qualities[name] = "FAILED"
                    diagnostics[name].append("LATEST_RUN_MISSING_KEY")
        except (ValueError, TypeError, KeyError):
            run_failed = True
            for name in NAMES:
                qualities[name] = "FAILED"
                diagnostics[name].append("LATEST_RUN_FAILED_OR_INVALID")
    else:
        for name in NAMES:
            qualities[name] = "FAILED"
            diagnostics[name].append("COLLECTION_RUN_UNAVAILABLE")
        diagnostics["QQQ_PRICE"].append("COLLECTION_RUN_UNAVAILABLE")
    for stage in raw["rows"]["collection_stage"]:
        if stage[2] == "failed" and stage[3] == 1 and stage[1] not in non_source_failures:
            for name in NAMES:
                qualities[name] = "FAILED"
                diagnostics[name].append("LATEST_CRITICAL_STAGE_FAILED")

    measurements = dict.fromkeys(SIGNALS)
    quality = dict.fromkeys(SIGNALS, "MISSING")
    def assign(signal, name, n, calculate, weekly=False):
        h = history[name][-n:]
        q = qualities[name]
        if q == "VALID" and (len(h) < n or (n > 1 and not _continuous(h, weekly))):
            q = "GAP"
        quality[signal] = q
        if q == "VALID":
            measurements[signal] = calculate(h)
    assign("icsa", "ICSA", 52, lambda h: {"ma4": math.fsum(r["value"] for r in h[-4:])/4,
                                          "w52_low": min(r["value"] for r in h)}, True)
    t = config.LAYER0_THRESHOLDS["nfci_leverage"]
    nfci = history["NFCI_LEVERAGE"]
    latest_nfci = nfci[-1]["value"] if nfci else None
    needed_nfci = (t["trigger_weeks"] if latest_nfci is not None and latest_nfci > t["trigger"] else
                   t["release_weeks"] if latest_nfci is not None and latest_nfci < t["release"] else 1)
    assign("nfci_leverage", "NFCI_LEVERAGE", needed_nfci,
           lambda h: {"trigger_count": _tail(h, lambda v: v > t["trigger"]),
                      "release_count": _tail(h, lambda v: v < t["release"])}, True)
    assign("indeed", "INDEED_POSTINGS", 53, lambda h: {"yoy": h[-1]["value"]/h[0]["value"]-1}, True)
    for signal, name in (("sahm", "SAHM_RULE"), ("hy", "HY_SPREAD"), ("move", "MOVE")):
        assign(signal, name, 1, lambda h: {"value": h[-1]["value"]})
    vix = {r["date"]: r["value"] for r in history["VIX"]}
    ratios = [{"date": r["date"], "value": r["value"]/vix[r["date"]]} for r in history["VIX3M"] if r["date"] in vix]
    quality["vix_term"] = next((qualities[n] for n in ("VIX", "VIX3M") if qualities[n] != "VALID"), "VALID")
    t = config.LAYER0_THRESHOLDS["vix_term"]
    latest_ratio = ratios[-1]["value"] if ratios else None
    needed_term = (t["trigger_days"] if latest_ratio is not None and latest_ratio < t["trigger"] else
                   t["release_days"] if latest_ratio is not None and latest_ratio > t["release"] else 1)
    ratios = ratios[-needed_term:]
    if quality["vix_term"] == "VALID" and (len(ratios) < needed_term or not _continuous(ratios)):
        quality["vix_term"] = "GAP"
    if quality["vix_term"] == "VALID":
        measurements["vix_term"] = {"trigger_count": _tail(ratios, lambda v: v < t["trigger"]),
                                     "release_count": _tail(ratios, lambda v: v > t["release"])}

    prices = raw["rows"]["portfolio_etf"]
    selected = {}
    price_quality = "MISSING" if not prices else "VALID"
    for row in prices:
        try:
            observed = day(row[4])  # Never substitute materialization date for price_asof.
            number(row[3], 1e-12)
            if observed > completed or not _is_xnys_session(observed):
                raise ResearchError("PRICE_INCOMPLETE_SESSION")
            selected[observed.isoformat()] = {"date": observed.isoformat(), "value": row[3]}
        except (ValueError, TypeError):
            diagnostics["QQQ_PRICE"].append("PRICE_LINEAGE_INVALID")
            if row == prices[-1]:
                price_quality = "FAILED"
    p = sorted(selected.values(), key=lambda r: r["date"])
    if price_quality == "VALID" and (not p or day(p[-1]["date"]) != completed):
        price_quality = "STALE"
    start = completed - timedelta(days=365)
    while not _is_xnys_session(start):
        start += timedelta(days=1)
    p = [r for r in p if day(r["date"]) >= start]
    if price_quality == "VALID" and (not p or day(p[0]["date"]) != start or not _continuous(p)):
        price_quality = "GAP"
    if run_failed or "QQQ" in missing or "QQQ_PRICE" in missing:
        price_quality = "FAILED"
    if any(s[2] == "failed" and (s[1] == "portfolio_etf" or (s[3] == 1 and s[1] not in non_source_failures)) for s in stages):
        price_quality = "FAILED"
    quality["qqq_sma120"] = price_quality
    mdd = None
    if price_quality == "VALID":
        mdd = round(p[-1]["value"]/max(r["value"] for r in p)-1, 4)
        flags = []
        for i in range(len(p)-10, len(p)):
            if i < 119:
                price_quality = quality["qqq_sma120"] = "GAP"
                break
            average = math.fsum(r["value"] for r in p[i-119:i+1])/120
            flags.append({"date": p[i]["date"], "value": p[i]["value"]-average})
        if price_quality == "VALID":
            measurements["qqq_sma120"] = {"trigger_count": _tail(flags, lambda v: v < 0),
                                           "release_count": _tail(flags, lambda v: v > 0)}
            available.append(decision_at)  # Actual DB read knowledge, NOT price retrieval/public release.
        else:
            mdd = None
    snapshot = {"contract": SNAPSHOT_CONTRACT, "rules_sha256": rules_sha256(), "decision_at": decision_at,
                "source_sha256": digest(raw), "source_available_at": max(available, key=instant) if available else None,
                "quality": quality, "measurements": measurements, "price_layer": {"quality": price_quality, "qqq_mdd": mdd}}
    _validate_snapshot(snapshot)
    return {"snapshot": snapshot, "diagnostics": {k: sorted(set(v)) for k, v in diagnostics.items()}}


def build_batch(raw, decision_at, weekly_age_limits=None):
    before = producer_identity()
    derived = derive(raw, decision_at, weekly_age_limits)
    records = [{"kind": "SCHEMA", "payload": raw["schemas"]}]
    records.extend({"kind": table, "payload": row} for table in COLUMNS for row in raw["rows"][table])
    records = [{**r, "sha256": digest(r)} for r in records]
    body = {"contract": CONTRACT, "decision_at": decision_at, "source_sha256": digest(raw),
            "producer_identity": before, "weekly_age_limits": dict(weekly_age_limits or {}),
            "records": [r["sha256"] for r in records], "raw": deepcopy(raw), **derived,
            "availability_model": AVAILABILITY, "released_at": None, "vintage": None,
            "production_connected": False, "execution_authority": False}
    if before != producer_identity():
        raise ResearchError("ANNEX_SOURCE_ENGINE_CHANGED")
    return {"payload": _bounded(body), "sha256": digest(body), "records": records}


def validate_batch(batch):
    body = batch["payload"]
    expected = build_batch(body["raw"], body["decision_at"], body["weekly_age_limits"])
    if batch != expected:
        raise ResearchError("ANNEX_SOURCE_BATCH_MISMATCH")
    return batch

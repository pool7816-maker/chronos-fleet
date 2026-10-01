"""ETF-only bounded local catalog. Source claims never acquire execution authority."""
from __future__ import annotations
from datetime import date, datetime, timezone
import hashlib
import os
from pathlib import Path
import re
from zoneinfo import ZoneInfo

from review_bundle import strict_json
from chronos_mcp.research import (ResearchRecord, ResearchSelection, ResearchUnavailable,
                                 MAX_SCAN_ENTRIES, MAX_RECORDS, _safe_path, _linked, _read_bytes)

SCHEMA = "chronos.etf.v1.1"
VERSION = "1.1.0"
ENUMS = {
    "return_source": {"supported", "mixed", "weak", "unavailable"},
    "implementation": {"sound", "watch", "impaired", "unavailable"},
    "viability": {"clear", "watch", "critical", "unavailable"},
    "role_status": {"intact", "weakened", "broken", "unresolved"},
    "evidence_confidence": {"high", "medium", "low", "unavailable"},
    "research_view": {"ATTRACTIVE", "NEUTRAL", "UNATTRACTIVE", "IMPAIRED", "UNRATED"},
    "allocation_case_strength": {"WEAK", "MODERATE", "STRONG", "EXCEPTIONAL", "UNRATED"},
    "holding_status": {"HELD", "NOT_HELD", "UNKNOWN"},
    "portfolio_binding": {"VERIFIED", "PENDING_DATA", "NOT_REQUESTED"},
    "policy_admissibility": {"ALLOW", "CAP", "BLOCK", "PENDING_DATA", "PENDING_TARGET", "NOT_REQUESTED"},
    "portfolio_action": {"BUY_CANDIDATE", "ADD_CANDIDATE", "HOLD", "PAUSE_ADDS", "REBALANCE_CANDIDATE",
                         "TRIM_CANDIDATE", "REPLACE_CANDIDATE", "EXIT_CANDIDATE", "AVOID", "WATCH", "UNRATED"},
}
MODULES = {"equity_index", "equity_factor", "managed_futures", "long_treasury", "equity_treasury",
           "equity_carry", "equity_gold", "daily_leverage", "cash_treasury"}
OPTIONALITY = {"HIGH", "MEDIUM", "LOW", "NEGATIVE", "UNRATED"}
REQUIRED = {
    "ETF_B": "ticker analysis_id analysis_as_of module_id module_version return_source implementation viability role_status evidence_confidence risk_drivers invalidation source_ids missing_data next_review",
    "ETF_SOURCES": "source_snapshot_id sources",
    "ETF_C": "ticker analysis_id forecast_id forecast_as_of module_id source_snapshot_id source_ids forecast_status frozen currency return_basis model_results return_frame scenarios dominant_risks_covered forecast_uncertainty no_lookahead_check missing_data next_review",
    "ETF_DECISION": "ticker decision_id decision_as_of forecast_id analysis_id research_view allocation_case_strength allocation_case_reasons opportunity_cost_vs_current_holdings rebalancing_optionality holding_status portfolio_action portfolio_binding policy_admissibility policy_verified policy_ref execution_authority missing_data next_review",
}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def identifier(value):
    require(isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,160}", value), "INVALID_IDENTIFIER")
    return value


def timestamp(value):
    require(isinstance(value, str), "TIMESTAMP_REQUIRED")
    parsed = datetime.fromisoformat(value)
    require(parsed.tzinfo is not None, "TIMEZONE_REQUIRED")
    return parsed


def source_time(value):
    if value is None:
        return None
    if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return date.fromisoformat(value)
    return timestamp(value)


def inspect(obj, role, ticker):
    require(obj.get("schema_version") == SCHEMA and obj.get("runtime_version") == VERSION, "WRONG_ETF_CONTRACT")
    require("execution_authority" not in obj or obj["execution_authority"] is False, "RESEARCH_HAS_NO_EXECUTION_AUTHORITY")
    require(not any(k not in obj for k in REQUIRED[role].split()), "REQUIRED_FIELD_MISSING")
    if role != "ETF_SOURCES":
        require(obj.get("ticker") == ticker, "TICKER_MISMATCH")
        identifier(obj.get("analysis_id"))
        for key in ("missing_data",):
            require(isinstance(obj[key], list), "LIST_REQUIRED:" + key)
        require(isinstance(obj["next_review"], str) and obj["next_review"].strip(), "NEXT_REVIEW_REQUIRED")
    for key, allowed in ENUMS.items():
        if key in obj:
            require(obj[key] in allowed, "INVALID_ENUM:" + key)
    for key in ("source_ids", "risk_drivers", "invalidation", "model_results", "scenarios", "dominant_risks_covered"):
        if key in obj:
            require(isinstance(obj[key], list), "LIST_REQUIRED:" + key)
    if role == "ETF_B":
        require(obj["module_id"] in MODULES and obj["module_version"] == VERSION, "INVALID_MODULE")
        require(obj["invalidation"] and obj["risk_drivers"], "EMPTY_RISK_OR_INVALIDATION")
        timestamp(obj["analysis_as_of"])
        optionality = obj.get("rebalancing_optionality_preliminary")
        if optionality is not None:
            require(isinstance(optionality, dict) and optionality.get("status") in OPTIONALITY, "INVALID_OPTIONALITY")
    elif role == "ETF_SOURCES":
        identifier(obj["source_snapshot_id"])
        require(isinstance(obj["sources"], list) and obj["sources"], "SOURCES_REQUIRED")
        seen = set()
        for source in obj["sources"]:
            require(isinstance(source, dict), "SOURCE_OBJECT_REQUIRED")
            sid = identifier(source.get("source_id"))
            require(sid not in seen, "DUPLICATE_SOURCE_ID")
            seen.add(sid)
            require(all(k in source for k in ("title", "locator", "retrieved_at", "observed_at", "available_at",
                                              "source_type", "status", "used_for", "caveats")), "SOURCE_FIELDS_REQUIRED")
            timestamp(source["retrieved_at"])
            source_time(source["observed_at"]); source_time(source["available_at"])
            require(isinstance(source["used_for"], list) and isinstance(source["caveats"], list), "SOURCE_LIST_REQUIRED")
    elif role == "ETF_C":
        identifier(obj["forecast_id"])
        timestamp(obj["forecast_as_of"])
        require((obj["forecast_status"], obj["frozen"]) in (("DRAFT", False), ("FROZEN", True)), "INVALID_FORECAST_STATE")
        require(type(obj["frozen"]) is bool, "INVALID_FROZEN_FLAG")
        require(obj["no_lookahead_check"] in {"checked", "limited"}, "INVALID_LOOKAHEAD")
    elif role == "ETF_DECISION":
        identifier(obj["decision_id"])
        timestamp(obj["decision_as_of"])
        require(obj["execution_authority"] is False, "RESEARCH_HAS_NO_EXECUTION_AUTHORITY")
        require(type(obj["policy_verified"]) is bool, "POLICY_FLAG_REQUIRED")
        require(isinstance(obj["allocation_case_reasons"], dict), "ALLOCATION_REASONS_REQUIRED")
        require(isinstance(obj["opportunity_cost_vs_current_holdings"], dict), "OPPORTUNITY_COST_REQUIRED")
        require(isinstance(obj["rebalancing_optionality"], dict) and
                obj["rebalancing_optionality"].get("status") in OPTIONALITY, "OPTIONALITY_REQUIRED")
        holding, action = obj["holding_status"], obj["portfolio_action"]
        require(holding != "UNKNOWN" or action == "UNRATED", "UNKNOWN_HOLDING_REQUIRES_UNRATED")
        require(holding != "NOT_HELD" or action in {"BUY_CANDIDATE", "AVOID", "WATCH", "UNRATED"}, "ACTION_FOR_UNHELD_ASSET")
        require(holding != "HELD" or action not in {"BUY_CANDIDATE", "AVOID", "WATCH"}, "ACTION_FOR_HELD_ASSET")
        require(obj["portfolio_binding"] == "VERIFIED" or action == "UNRATED", "UNBOUND_PORTFOLIO_ACTION")


def role_of(name, ticker):
    if name == "Brief.md":
        return "ETF_BRIEF"
    if name == "QA.md":
        return "ETF_QA"
    if name == "Decision.json":
        return "ETF_DECISION"
    for token, role in (("B", "ETF_B"), ("SOURCES", "ETF_SOURCES"), ("C_DRAFT", "ETF_C"), ("C_FROZEN", "ETF_C")):
        if re.fullmatch(re.escape(ticker) + r"_ETF_" + token + r"_[A-Za-z0-9_.-]+\.json", name):
            return role
    return None


def query_etf(root: Path, *, ticker, cadence, date_from, date_to, count, compare_previous):
    ticker = ticker.strip().upper()
    require(re.fullmatch(r"[A-Z][A-Z0-9.-]{0,11}", ticker), "ETF_TICKER_REQUIRED")
    require(cadence in {"daily", "all"}, "ETF_RUNS_USE_DAILY_OR_ALL")
    issues, runs, scanned = [], [], 0

    def issue(code, path):
        if len(issues) < 100:
            issues.append({"code": code, "source": path.relative_to(root).as_posix()})

    def children(folder):
        nonlocal scanned
        _safe_path(root, folder)
        with os.scandir(folder) as it:
            for item in it:
                scanned += 1
                if scanned > MAX_SCAN_ENTRIES:
                    raise ResearchUnavailable("SCAN_LIMIT")
                path = Path(item.path)
                if _linked(path):
                    issue("LINK_SKIPPED", path)
                    continue
                yield path

    def read_run(folder, month):
        records, objects = [], {}
        for path in children(folder):
            role = role_of(path.name, ticker) if path.is_file() else None
            if not role:
                continue
            if sum(len(r[1]) for r in runs) + len(records) >= MAX_RECORDS:
                raise ResearchUnavailable("RECORD_LIMIT")
            raw = _read_bytes(root, path)
            sha = hashlib.sha256(raw).hexdigest()
            obj = None
            errors = []
            if path.suffix == ".json":
                try:
                    obj = strict_json(raw)
                    if obj.get("template_only") is True:
                        issue("TEMPLATE_SKIPPED", path)
                        continue
                    inspect(obj, role, ticker)
                    if role in {"ETF_B", "ETF_SOURCES", "ETF_C"}:
                        field = {"ETF_B": "analysis_id", "ETF_SOURCES": "source_snapshot_id", "ETF_C": "forecast_id"}[role]
                        require(path.stem.endswith("_" + obj[field]), "FILENAME_ID_MISMATCH")
                except (ValueError, TypeError, KeyError, OverflowError) as exc:
                    errors.append(str(exc))
                    issue("INVALID_ETF_RECORD", path)
            relative = path.relative_to(root).as_posix()
            meta = {"record_id": "research_" + hashlib.sha256(relative.encode()).hexdigest()[:24],
                    "title": path.name, "source_path": relative, "kind": "ETF_ANALYSIS", "ticker": ticker,
                    "role": role, "cadence": "daily", "analysis_date": None, "period_end": None,
                    "authority": "RESEARCH_ONLY", "execution_authority": False, "policy_binding_verified": False,
                    "author_policy_verified": obj.get("policy_verified") if obj else None,
                    "selected_fields_valid": not errors, "validation_errors": errors,
                    "body_read": False, "readable": True, "sha256": sha, "size_bytes": len(raw),
                    "revision": 0, "selection_state": "REVIEW_REQUIRED",
                    "semantic_completeness_verified": False, "date_basis": "ETF_ANALYSIS_AS_OF"}
            record = ResearchRecord(path, meta, sha)
            records.append(record)
            if obj is not None:
                objects[meta["record_id"]] = obj
        card_bs = [r for r in records if r.metadata["role"] == "ETF_B" and r.metadata["selected_fields_valid"]]
        if len(card_bs) != 1:
            if records:
                issue("ETF_ANALYSIS_ID_AMBIGUOUS_OR_MISSING", folder)
            return
        b_record = card_bs[0]
        card_b = objects[b_record.metadata["record_id"]]
        day = timestamp(card_b["analysis_as_of"]).astimezone(ZoneInfo("Asia/Seoul")).date().isoformat()
        if day[:7] != month.replace(".", "-"):
            issue("ETF_FOLDER_DATE_MISMATCH", folder)
            return
        if (date_from and day < date_from) or (date_to and day > date_to):
            return
        for record in records:
            record.metadata.update(analysis_date=day, period_end=day, analysis_id=card_b["analysis_id"])
        checks, link_errors = [], []
        source_records = [r for r in records if r.metadata["role"] == "ETF_SOURCES"]
        c_records = [r for r in records if r.metadata["role"] == "ETF_C"]
        duplicates = any(sum(r.metadata["role"] == role for r in records) > 1 for role in
                         ("ETF_B", "ETF_SOURCES", "ETF_C", "ETF_DECISION", "ETF_BRIEF", "ETF_QA"))
        if duplicates:
            link_errors.append("DUPLICATE_ETF_ROLE")
        try:
            require(len(source_records) == 1 and source_records[0].metadata["selected_fields_valid"], "SOURCE_MANIFEST_MISSING_OR_INVALID")
            sr = source_records[0]
            sources = objects[sr.metadata["record_id"]]
            source_map = {s["source_id"]: s for s in sources["sources"]}
            for record in records:
                obj = objects.get(record.metadata["record_id"])
                if not obj or not record.metadata["selected_fields_valid"] or record.metadata["role"] == "ETF_SOURCES":
                    continue
                require(obj.get("analysis_id") == card_b["analysis_id"], "ANALYSIS_ID_MISMATCH")
                if "source_ids" in obj:
                    ids = obj["source_ids"]
                    require(ids and all(isinstance(s, str) for s in ids) and len(ids) == len(set(ids)), "INVALID_SOURCE_IDS")
                    require(all(s in source_map and source_map[s]["status"] == "READ" for s in ids), "SOURCE_NOT_READ")
                if record.metadata["role"] == "ETF_C":
                    require(obj["source_snapshot_id"] == sources["source_snapshot_id"], "SOURCE_SNAPSHOT_MISMATCH")
                    require(obj["module_id"] == card_b["module_id"], "MODULE_MISMATCH")
                    forecast_at = timestamp(obj["forecast_as_of"])
                    require(timestamp(card_b["analysis_as_of"]) <= forecast_at, "ANALYSIS_AFTER_FORECAST")
                    for sid in obj["source_ids"]:
                        source = source_map[sid]
                        require(timestamp(source["retrieved_at"]) <= forecast_at, "RETRIEVAL_AFTER_FORECAST")
                        available = source_time(source["available_at"])
                        if available is None or (type(available) is date and available == forecast_at.date()):
                            require(obj["no_lookahead_check"] == "limited", "LOOKAHEAD_LIMIT_NOT_DISCLOSED")
                        if available is not None:
                            require(available <= (forecast_at if isinstance(available, datetime) else forecast_at.date()), "SOURCE_AFTER_FORECAST")
                    if obj["frozen"]:
                        require(timestamp(obj["frozen_at"]) >= forecast_at, "FREEZE_BEFORE_FORECAST")
                        for key, target in (("input_cardB_ref", b_record), ("input_sources_ref", sr)):
                            ref = obj.get(key)
                            require(isinstance(ref, dict), "FROZEN_LINK_REQUIRED")
                            require(ref == {"contract": "chronos.etf.export_link.v1", "algorithm": "SHA256_FILE_BYTES",
                                            "filename": target.path.name, "sha256": target.sha256,
                                            "size_bytes": target.metadata["size_bytes"]}, "FROZEN_LINK_MISMATCH")
                            checks.append({"source_record_id": record.metadata["record_id"],
                                           "target_record_ids": [target.metadata["record_id"]], "state": "RAW_SHA256_MATCH"})
                if record.metadata["role"] == "ETF_DECISION":
                    require(timestamp(obj["decision_as_of"]) >= timestamp(card_b["analysis_as_of"]), "DECISION_BEFORE_ANALYSIS")
                    if obj["forecast_id"] is not None:
                        require(len(c_records) == 1 and obj["forecast_id"] == objects[c_records[0].metadata["record_id"]]["forecast_id"], "FORECAST_ID_MISMATCH")
            require(not duplicates, "DUPLICATE_ETF_ROLE")
            # Selection binds all associated run bytes, including Brief/QA, to inspected inputs.
            checks.extend({"source_record_id": r.metadata["record_id"],
                           "target_record_ids": [other.metadata["record_id"] for other in records if other is not r],
                           "state": "RESOLVED_REFERENCE"} for r in records)
        except (ValueError, TypeError, KeyError) as exc:
            link_errors.append(str(exc))
        missing = sorted({"ETF_B", "ETF_SOURCES", "ETF_DECISION", "ETF_BRIEF", "ETF_QA"} -
                         {r.metadata["role"] for r in records})
        group = {"analysis_date": day, "cadence": "daily", "source_type": "ETF_RESEARCH",
                 "analysis_as_of": card_b["analysis_as_of"],
                 "analysis_id": card_b["analysis_id"], "run_id": folder.name, "state": "PARTIAL",
                 "bound_record_ids": [r.metadata["record_id"] for r in records],
                 "missing_roles": missing, "validation_errors": link_errors,
                 "lineage": {"checks": checks}, "execution_authority": False,
                 "validation_scope": "SELECTED_FIELDS_AND_LOCAL_BYTES_ONLY",
                 "analytical_review_verified": False, "policy_binding_verified": False,
                 "forecast_math_verified": False, "source_authenticity_verified": False}
        runs.append((group, records))

    def walk(folder, level):
        for path in children(folder):
            if not path.is_dir():
                continue
            if level == "root" and re.fullmatch(r"20\d{2}", path.name):
                walk(path, "year")
            elif level in {"root", "year"} and re.fullmatch(r"20\d{2}\.(0[1-9]|1[0-2])", path.name):
                for etf in children(path):
                    if etf.name == "ETF" and etf.is_dir():
                        for asset in children(etf):
                            if asset.name.upper() == ticker and asset.is_dir():
                                for run in children(asset):
                                    if run.is_dir() and re.fullmatch(r"[A-Za-z0-9_.-]{1,160}", run.name):
                                        read_run(run, path.name)
    try:
        walk(root, "root")
    except (OSError, ResearchUnavailable, ValueError) as exc:
        issue(str(exc), root)
    runs.sort(key=lambda item: timestamp(item[0]["analysis_as_of"]), reverse=True)
    instants = sorted({timestamp(group["analysis_as_of"]) for group, _ in runs}, reverse=True)
    chosen_instants = instants[:count + int(compare_previous)]
    selected = [item for item in runs if timestamp(item[0]["analysis_as_of"]) in chosen_instants]
    for instant in chosen_instants:
        tied = [group for group, _ in selected if timestamp(group["analysis_as_of"]) == instant]
        if len(tied) > 1:
            for group in tied:
                group["validation_errors"].append("SAME_TIMESTAMP_RUN_AMBIGUITY")
    groups = [group for group, _ in selected]
    records = [r for _, rows in selected for r in rows]
    return ResearchSelection(root, records, {
        "state": "PARTIAL" if records or issues else "EMPTY", "freshness": "LOCAL_MIRROR",
        "cloud_latest_verified": False, "checked_at": datetime.now(timezone.utc).isoformat(),
        "scanned_entries": scanned, "candidate_count": sum(len(rows) for _, rows in runs),
        "matched_period_count": len(runs), "selected_period_count": len(selected),
        "omitted_period_count": max(0, len(runs) - len(selected)), "selection_limited": len(runs) > len(selected),
        "issues": issues, "latest_claim": "LATEST_IN_SCANNED_LOCAL_SCOPE",
        "filters": dict(kind="ETF_ANALYSIS", cadence=cadence, ticker=ticker, date_from=date_from,
                        date_to=date_to, count=count, compare_previous=compare_previous),
    }, groups)

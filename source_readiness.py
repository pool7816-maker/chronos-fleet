"""Read-only current versus historical lineage readiness. Never repairs dates."""
from datetime import date
from research_observations import ResearchError, digest, instant, read_json
from analyzers.bubble_inputs import read_bubble_inputs
from annex_price_provenance import capture as price_inventory

CONTRACT = "chronos.source_readiness.v1"


def _issues(row, read_at):
    issues = []
    try:
        observed = date.fromisoformat(row.get("observation_date"))
        materialized = date.fromisoformat(row.get("materialization_date"))
        if observed > materialized:
            issues.append("OBSERVATION_FROM_FUTURE")
    except (TypeError, ValueError):
        issues.append("OBSERVATION_UNVERIFIED")
    try:
        if instant(row.get("retrieved_at")) > instant(read_at):
            issues.append("RETRIEVAL_FROM_FUTURE")
    except (TypeError, ValueError):
        issues.append("RETRIEVAL_UNVERIFIED")
    if row.get("fetch_status") != "ok" or not row.get("run_id") or row.get("source") in (None, "", "unknown"):
        issues.append("UPSTREAM_LINEAGE_UNVERIFIED")
    return issues


def capture(con, read_at):
    if not con.in_transaction:
        raise ResearchError("READINESS_OWNER_TRANSACTION_REQUIRED")
    instant(read_at)
    from zoneinfo import ZoneInfo
    today = instant(read_at).astimezone(ZoneInfo("Asia/Seoul")).date().isoformat()
    raw = read_bubble_inputs(today, con)
    rows = con.execute("SELECT date,inputs_json FROM indicator_meta WHERE keyword='BUBBLE_Z' AND date<=? ORDER BY date DESC LIMIT 1", (today,)).fetchone()
    if rows and rows[1] and len(rows[1]) > 4_000_000:
        raise ResearchError("READINESS_TRACE_LIMIT")
    declared = read_json(rows[1].encode("utf-8")) if rows and rows[1] else {}
    if not isinstance(declared, dict):
        raise ResearchError("READINESS_BAD_BUBBLE_TRACE")
    selected = declared.get("series", {})
    if not isinstance(selected,dict):raise ResearchError("READINESS_BAD_BUBBLE_TRACE")
    components = {}
    for keyword in ("BUFFETT_INDICATOR", "NDX_SPY_RATIO", "ERP", "RSP_SPY_3M_CHANGE"):
        values = selected.get(keyword, raw[keyword][-1:])
        if not isinstance(values, list) or len(values)>100 or any(not isinstance(r,dict) for r in values):
            raise ResearchError("READINESS_BAD_BUBBLE_TRACE")
        latest = values[-1] if values else None
        older = values[:-1]
        components[keyword] = {
            "selected_rows": len(values),
            "current_materialization": latest.get("materialization_date") if latest else None,
            "current_observation": latest.get("observation_date") if latest else None,
            "current_issues": _issues(latest, read_at) if latest else ["MISSING"],
            "historical_unverified_rows": sum(bool(_issues(r, read_at)) for r in older),
            "historical_rows": len(older),
            "scope": "STORED_CALCULATION_TRACE_ONLY",
            "repair_authority": False}
    endpoint = raw["RSP_SPY_3M_CHANGE"][-1] if raw["RSP_SPY_3M_CHANGE"] else {}
    upstream = endpoint.get("upstream_inputs_json")
    upstream = read_json(upstream.encode("utf-8")) if isinstance(upstream, str) and upstream else {}
    anchor = {}
    if isinstance(upstream, dict):
        for role in ("current", "base"):
            item = upstream.get(role)
            if isinstance(item, dict):
                anchor[role] = {"materialization_date": item.get("materialization_date"),
                                "observation_date": item.get("observation_date"),
                                "issues": _issues(item, read_at)}
        anchor["anchor_month"] = upstream.get("anchor_month")
    price = price_inventory(con, read_at)
    body = {"contract": CONTRACT, "read_at": read_at, "bubble_materialization": rows[0] if rows else None,
            "components": components, "ratio_anchor": anchor,
            "qqq": {"inventory_sha256": price["sha256"],
                    "unknown_date_rows": sum(r["review_state"] == "UNKNOWN_OR_INVALID_PRICE_ASOF" for r in price["payload"]["rows"]),
                    "unverified_original_lineage_rows": sum(r["review_state"] == "KNOWN_DATE_ORIGINAL_LINEAGE_UNVERIFIED" for r in price["payload"]["rows"]),
                    "missing_sessions": len(price["payload"]["missing_stored_date_sessions"]),
                    "window_start": price["payload"]["window_start"],
                    "window_end": price["payload"]["latest_completed_session"]},
            "scope": "READ_ONLY_READINESS_AND_RECOVERY_SCOPE", "db_writes": False,
            "production_connected": False, "execution_authority": False,
            "repair_candidates_certified": False}
    return {"payload": body, "sha256": digest(body)}


def load_readiness(database=None):
    """Existing file only. Single readonly snapshot, no app-load DDL/network."""
    from pathlib import Path
    import sqlite3
    from datetime import datetime, timezone
    from database import require_database_path
    import annex_sources
    import annex_generation
    path = Path(database or require_database_path()).resolve(strict=True)
    con = sqlite3.connect(path.as_uri()+"?mode=ro", uri=True, timeout=.25)
    try:
        con.execute("PRAGMA query_only=ON")
        con.execute("BEGIN")
        at = datetime.now(timezone.utc).isoformat(timespec="microseconds")
        report = capture(con, at)
        from annex_generation_reference import capture_reference
        report["payload"]["generation_reference"] = capture_reference(con,at)
        raw = annex_sources.capture_raw(con, at)
        from source_page_evidence import compare
        report["payload"]["source_page_comparison"] = compare(raw, at)
        from source_delivery_review import review as delivery_review
        report["payload"]["source_delivery"] = delivery_review(raw, at)
        from pathlib import Path
        from source_delivery_review import with_calendar
        calendar_path = Path(__file__).resolve().parent / "docs" / "evidence" / "SOURCE_RELEASE_REVIEW_20261004.json"
        try:
            with calendar_path.open("rb") as stream:
                data = stream.read(65537)
            if len(data) > 65536:
                raise ResearchError("READINESS_CALENDAR_LIMIT")
            report["payload"]["release_delivery"] = with_calendar(raw, read_json(data), at)
        except (OSError, ResearchError, ValueError, TypeError, KeyError):
            report["payload"]["release_delivery"] = None

        g = annex_generation.descriptor()
        candidate = annex_generation.batch(raw, at, g)["payload"]
        report["payload"]["new_generation"] = {
            "generation_sha256": g["sha256"],
            "quality": candidate["snapshot"]["quality"],
            "weekly_sampling_state": candidate["sampling"]["payload"]["sampling_state"],
            "latest_friday": candidate["sampling"]["payload"]["latest_friday"],
            "policy": "UNSET", "history_published": False}
        report["sha256"] = digest(report["payload"])
        return report
    finally:
        con.rollback()
        con.close()

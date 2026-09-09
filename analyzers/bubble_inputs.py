"""Read-only, frozen input evidence for the existing bubble score calculator."""
from __future__ import annotations

from datetime import date
import hashlib
import json

from numeric_utils import finite_or_none


INPUT_KEYWORDS = (
    "BUFFETT_INDICATOR", "NDX_SPY_RATIO", "ERP",
    "RSP_SPY_RATIO", "RSP_SPY_3M_CHANGE",
)


def read_bubble_inputs(as_of_date: str, con) -> dict[str, list[dict]]:
    """One SELECT freezes values and their metadata in the same SQLite read view.

    Dates are materialization cutoffs, not a claim of real-time vintage replay.
    No writes, date repair, backfill, external fetch, or connection ownership here.
    """
    rows = con.execute("""
        SELECT m.keyword, m.date, m.value,
               i.source, i.source_series, i.observation_date, i.retrieved_at,
               i.run_id, i.fetch_status, i.derivation_version, i.inputs_json
        FROM market_indicators m
        LEFT JOIN indicator_meta i ON i.date=m.date AND i.keyword=m.keyword
        WHERE m.keyword IN (?,?,?,?,?) AND m.date<=?
        ORDER BY m.keyword, m.date
    """, (*INPUT_KEYWORDS, as_of_date)).fetchall()
    inputs = {key: [] for key in INPUT_KEYWORDS}
    for row in rows:
        if row[2] is not None and finite_or_none(row[2]) is None:
            raise ValueError(f"non-finite bubble input: {row[0]} / {row[1]}")
        # Preserve upstream input declarations verbatim; do not invent leaf values.
        inputs[row[0]].append(dict(zip((
            "materialization_date", "value", "source", "source_series",
            "observation_date", "retrieved_at", "run_id", "fetch_status",
            "derivation_version", "upstream_inputs_json",
        ), (row[1], finite_or_none(row[2]), *row[3:]))))
    return inputs


def monthly_input_rows(rows: list[dict], limit: int = 70) -> list[dict]:
    """Preserve the existing latest-non-null-row-per-materialization-month rule."""
    monthly = {}
    for row in rows:
        if row["value"] is not None:
            monthly[row["materialization_date"][:7]] = row
    return [monthly[key] for key in sorted(monthly)][-limit:]


def _observation_date(row: dict) -> str | None:
    value = row.get("observation_date")
    try:
        parsed = date.fromisoformat(value)
        if parsed.isoformat() != value or value > row["materialization_date"]:
            return None
    except (ValueError, TypeError):
        return None
    return value


def build_bubble_lineage(result: dict, inputs: dict, *, as_of_date: str,
                         stage_selection: dict, parameters: dict) -> dict:
    selected = {}
    for component in result["components"]:
        key = component["keyword"]
        rows = inputs[key]
        selected[key] = (
            monthly_input_rows(rows, parameters["history_months"])
            if result["stage"] == "B" else rows[-1:])
    issues = []
    if result["n_used"] < 4:
        issues.append("INCOMPLETE_COMPONENTS")
    for key, rows in selected.items():
        if any(_observation_date(row) is None for row in rows):
            issues.append(f"{key}:OBSERVATION_DATE_UNVERIFIED")
        if any(row.get("fetch_status") != "ok"
               or row.get("source") in (None, "", "unknown")
               or not row.get("retrieved_at") or not row.get("run_id") for row in rows):
            issues.append(f"{key}:UPSTREAM_LINEAGE_DEGRADED")
    endpoints = [_observation_date(rows[-1]) for rows in selected.values() if rows]
    # Historical lookback dates stay in the trace. Aggregate as-of uses each
    # component's endpoint, not the first date of a rolling 5-year window.
    observation_date = min(endpoints) if endpoints and all(endpoints) else None
    payload = {
        "schema_version": "chronos.bubble_inputs.v1",
        "as_of_date": as_of_date,
        "stage": result["stage"],
        "stage_selection": stage_selection,
        "parameters": parameters,
        "series": selected,
        "components": result["components"],
        "n_used": result["n_used"],
        "issues": issues,
    }
    digest = hashlib.sha256(json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        allow_nan=False).encode("utf-8")).hexdigest()
    payload["input_hash"] = digest
    return {
        "source": "derived_bubble_layer1",
        "source_series": "analyzers.bubble_zscore.judge_bubble_layer1",
        "observation_date": observation_date,
        "fetch_status": "degraded" if issues or observation_date is None else "ok",
        "derivation_version": f"bubble_layer1_stage_{result['stage']}_v1",
        "inputs_json": payload,
    }

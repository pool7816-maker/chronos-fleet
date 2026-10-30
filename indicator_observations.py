"""Read-only staged resolver, using only the caller's connection/snapshot.

Manual/candidate modes retain legacy date cutoff and latest-value selection.
No candidate file read, fallback promotion, new TTL or automatic activation.
"""
from datetime import date
import math

from indicator_registry import get_indicator, HISTORICAL_MANUAL_KEYS


def read_effective_observation(connection, keyword, *, as_of, purpose="DISPLAY"):
    if purpose not in ("DISPLAY", "DECISION"):
        raise ValueError("Unknown observation purpose")
    if not isinstance(as_of, str) or date.fromisoformat(as_of).isoformat() != as_of:
        raise ValueError("Exact as-of date required")
    spec = get_indicator(keyword)
    result = {"contract": "chronos.indicator_observation.v1", "keyword": keyword, "unit": spec.unit,
              "input_mode": spec.input_mode, "source_policy_revision": spec.source_policy_revision,
              "as_of": as_of, "purpose": purpose, "value": None, "usable": False,
              "recorded_date": None, "observation_date": None, "publication_at": None, "retrieved_at": None,
              "evidence_sha256": None, "provenance_state": "NOT_LOADED", "candidate_used": False,
              "reason": "AUTO_ROUTE_NOT_ACTIVATED"}
    # Existing wage collection/display stays on its established FRED consumer.
    # An unapproved new AUTO_PRIMARY route cannot accidentally use old manual data.
    if keyword not in HISTORICAL_MANUAL_KEYS or spec.input_mode not in ("MANUAL", "AUTO_CANDIDATE"):
        return result
    row = connection.execute("SELECT value,date FROM manual_indicators WHERE keyword=? AND date <= ? "
                             "ORDER BY date DESC LIMIT 1", (keyword, as_of)).fetchone()
    if row is None:
        return {**result, "reason": "MANUAL_MISSING"}
    try:
        value = float(row[0])
    except (TypeError, ValueError, OverflowError):
        value = None
    valid = value is not None and math.isfinite(value)
    # A legacy row date is NOT proof of observation/publication/retrieval time.
    # Structured manual evidence remains in its existing audit/receipt reader.
    return {**result, "value": value if valid else None, "usable": valid, "recorded_date": row[1],
            "reason": "MANUAL_VALUE" if valid else "MANUAL_NONFINITE_OR_INVALID"}

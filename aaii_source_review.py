"""Pure reference-quality review. Never approves publication or source switching.

Reviewed web transcription, a PC download and a stored manual record have
different authority. Publication-date coincidence cannot prove the same period.
"""
from datetime import date
from decimal import Decimal
import math

from collectors.aaii import _percentage

REFERENCE_KIND = "WEB_REVIEWED_TRANSCRIPTION"


def _day(value):
    if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
        raise ValueError("Exact reference date required")
    return value


def rounded_spread_check(value, bullish, bearish):
    """Necessary rounding bound, not full-precision equality or period proof."""
    if type(value) not in (int, float) or not math.isfinite(value) or not -100 <= value <= 100:
        raise ValueError("Finite manual spread required")
    bull, bull_error = _percentage(bullish, "percent")
    bear, bear_error = _percentage(bearish, "percent")
    spread = bull - bear
    delta = Decimal(str(value)) - spread
    bound = bull_error + bear_error
    return {"display_spread": float(spread), "manual_minus_display": float(delta),
            "component_rounding_bound": float(bound), "within_rounding_bound": abs(delta) <= bound,
            "exact_parity_certified": False}


def review_reference(rows, manual_rows, probes, *, as_of, reference_kind=REFERENCE_KIND):
    """Small reviewed sample, explicit as-of and sample scope; no I/O.

    Never deduce a manual row's observation period from its recording date,
    or deduce publication_at from a publication date/general release schedule.
    """
    _day(as_of)
    if reference_kind != REFERENCE_KIND or not isinstance(rows, list) or not 1 <= len(rows) <= 52:
        raise ValueError("Reviewed reference sample required")
    references = []
    prior = None
    fields = {"week_ending", "publication_date", "bullish", "neutral", "bearish"}
    for row in rows:
        if not isinstance(row, dict) or set(row) != fields:
            raise ValueError("Reference row shape changed")
        week = _day(row["week_ending"])
        published = _day(row["publication_date"]) if row["publication_date"] is not None else None
        if week > as_of or (published is not None and not week <= published <= as_of):
            raise ValueError("Reference dates inconsistent")
        if prior is not None and week >= prior:
            raise ValueError("Duplicate or unordered reference periods")
        prior = week
        values = [_percentage(row[k], "percent") for k in ("bullish", "neutral", "bearish")]
        if abs(sum(v for v, _ in values) - Decimal(100)) > sum(e for _, e in values):
            raise ValueError("Reference percentage sum mismatch")
        references.append({**row, "publication_at": None, "unit": "%p",
                           "display_spread": float(values[0][0] - values[2][0])})
    if not isinstance(manual_rows, list) or len(manual_rows) > 100:
        raise ValueError("Bounded manual sample required")
    comparisons = []
    manual_prior = None
    for manual in manual_rows:
        recorded = _day(manual["recorded_date"])
        if recorded > as_of or (manual_prior is not None and recorded >= manual_prior):
            raise ValueError("Manual dates inconsistent")
        manual_prior = recorded
        observed = manual.get("observation_date")
        if observed is not None:
            _day(observed)
            if observed > recorded:
                raise ValueError("Manual period later than recording date")
        trusted_declaration = observed and manual["provenance_state"] == "USER_DECLARED_NOT_SOURCE_VERIFIED"
        claimed = next((r for r in references if r["week_ending"] == observed), None) if trusted_declaration else None
        coincident = [r for r in references if r["publication_date"] == recorded]
        # A one-day offset is not a period mapping. Show a bounded hypothesis
        # separately when the actual publication date happens to coincide.
        hypothetical = coincident[0] if claimed is None and len(coincident) == 1 else None
        chosen = claimed or hypothetical
        comparisons.append({"recorded_date": recorded, "declared_observation_date": observed,
                            "provenance_state": manual["provenance_state"],
                            "period_basis": ("USER_DECLARED_PERIOD" if claimed else
                                             "PUBLICATION_DATE_COINCIDENCE_ONLY" if hypothetical else "UNVERIFIED"),
                            "reference_week_ending": chosen["week_ending"] if chosen else None,
                            "numeric_reference": rounded_spread_check(manual["value"], chosen["bullish"], chosen["bearish"])
                                                 if chosen else None,
                            "exact_parity_certified": False})
    if not isinstance(probes, list) or len(probes) > 10:
        raise ValueError("Bounded access evidence required")
    statuses = []
    captured = 0
    for probe in probes:
        status = probe.get("status")
        if status is not None and (type(status) is not int or not 100 <= status <= 599):
            raise ValueError("Invalid HTTP status evidence")
        if status is not None:
            statuses.append(status)
        captured += int(probe.get("ok") is True and status == 200)
    blocked = captured == 0 and any(code in (401, 403, 429) for code in statuses)
    unresolved = ["NATURAL_RELEASE_COMPARISON_PENDING", "ORIGINAL_PRECISION_UNVERIFIED", "FRESHNESS_POLICY_UNSET"]
    if not captured:
        unresolved.insert(0, "UNATTENDED_ACCESS_BLOCKED" if blocked else "UNATTENDED_ACCESS_UNVERIFIED")
    if not comparisons or any(c["period_basis"] != "USER_DECLARED_PERIOD" for c in comparisons):
        unresolved.append("MANUAL_PERIOD_UNVERIFIED")
    return {"contract": "chronos.aaii_source_review.v1", "as_of": as_of, "reference_kind": reference_kind,
            "reference_rows": references, "reviewed_periods": len(references), "manual_comparisons": comparisons,
            "access": {"http_statuses": statuses, "captured_samples": captured},
            "status": "BLOCKED_SOURCE_ACCESS" if blocked else "REVIEW_REQUIRED", "unresolved": unresolved,
            "automatic_transition_allowed": False, "canonical_write": False}

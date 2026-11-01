"""Bounded stored-source review and explicit retrospective price comparison.

Never fills missing price dates, chooses a winning duplicate, fetches data or
grants freshness. The owner supplies the snapshot, time and optional file bytes.
"""
from collections import Counter
from datetime import timedelta
import hashlib
from pathlib import Path

import annex_sources
from annex_price_provenance import classify_price
from analyzers.execution_lineage import _is_xnys_session, latest_completed_xnys_session
from qqq_retrospective_research import FILES, run as validate_research
from research_observations import ResearchError, day, digest, encode, instant, keys
from source_delivery_review import review as review_delivery

CONTRACT = "chronos.source_quality_review.v1"
PRICE_STATES = {
    "MISSING_STORED_DATE": "기본 형식이 유효한 가격일의 저장 행 없음",
    "SINGLE_STORED_VALUE": "가격일당 저장 행 하나 · 원본 미인증",
    "REPEATED_SAME_VALUE": "같은 가격일·값의 저장 행 반복",
    "CONFLICTING_STORED_VALUES": "같은 가격일의 저장 값 충돌",
}
COMPARISON_STATES = {
    "NO_CANDIDATE": "선택한 연구 후보 없음",
    "OUTSIDE_CANDIDATE": "선택한 연구 가격 범위에 없음",
    "RETROSPECTIVE_GAP_CANDIDATE": "소급 연구 후보 있음 · 저장 날짜 복구 근거 아님",
    "EXACT_NUMERIC_MATCH": "수치만 정확히 일치 · 가격 의미·원본 미인증",
    "CONFLICT_HAS_EXACT_MATCH": "충돌 값 일부와 일치 · 충돌 미해결",
    "NUMERIC_OR_SEMANTICS_DIFFER": "값 또는 조정 방식 차이 · 대조 필요",
}


def load_candidate(directory, expected_receipt_sha256):
    """Read four explicitly selected files; no directory discovery or acquisition."""
    if (not isinstance(expected_receipt_sha256, str) or len(expected_receipt_sha256) != 64
            or any(c not in "0123456789abcdef" for c in expected_receipt_sha256)):
        raise ResearchError("QUALITY_CANDIDATE_HASH")
    path = Path(directory).absolute()
    for item in (path, *path.parents):
        if item.is_symlink() or item.is_junction():
            raise ResearchError("QUALITY_CANDIDATE_REDIRECT")
    path = path.resolve(strict=True)
    if not path.is_dir() or path.name != expected_receipt_sha256:
        raise ResearchError("QUALITY_CANDIDATE_DIRECTORY")
    files = {}
    for name in FILES:
        file = path / name
        if file.is_symlink() or file.is_junction() or not file.is_file():
            raise ResearchError("QUALITY_CANDIDATE_FILE")
        before = file.stat()
        if before.st_size > 4_000_000:
            raise ResearchError("QUALITY_CANDIDATE_SIZE")
        with file.open("rb") as stream:
            raw = stream.read(4_000_001)
        after = file.stat()
        if (len(raw) > 4_000_000 or before.st_size != len(raw)
                or before.st_size != after.st_size or before.st_mtime_ns != after.st_mtime_ns):
            raise ResearchError("QUALITY_CANDIDATE_CHANGED")
        try:
            files[name] = raw.decode("utf-8")
        except UnicodeError:
            raise ResearchError("QUALITY_CANDIDATE_ENCODING") from None
    return {"receipt_sha256": expected_receipt_sha256, "files": files}


def _validate_raw(raw):
    keys(raw, ("schemas", "rows"))
    keys(raw["schemas"], annex_sources.COLUMNS)
    keys(raw["rows"], annex_sources.COLUMNS)
    if len(encode(raw)) > annex_sources.MAX_BYTES:
        raise ResearchError("QUALITY_SOURCE_SIZE")
    limits = {"market_indicators": 9000, "indicator_meta": 9000,
              "portfolio_etf": 800, "collection_run": 1, "collection_stage": 100}
    for name, columns in annex_sources.COLUMNS.items():
        schema, rows = raw["schemas"][name], raw["rows"][name]
        if (not isinstance(schema, list) or schema != [c for c in columns if c in schema]
                or not isinstance(rows, list) or len(rows) > limits[name]
                or (schema != list(columns) and rows)
                or any(not isinstance(r, list) or len(r) != len(columns) for r in rows)
                or any(v is not None and type(v) not in (str, int, float) for r in rows for v in r)):
            raise ResearchError("QUALITY_SOURCE_CONTRACT")
    ids = [r[0] for r in raw["rows"]["portfolio_etf"]]
    if (any(type(i) is not int or i <= 0 for i in ids) or len(ids) != len(set(ids))
            or any(r[2] != "QQQ" for r in raw["rows"]["portfolio_etf"])):
        raise ResearchError("QUALITY_PRICE_ROW_IDENTITY")


def _rounding_diagnostics(values, close, adjusted):
    """Only mimic the collector's numeric round(..., 2); no lineage inference."""
    return [{"stored_value": v, "equals_unadjusted_close_rounded_2dp": v == round(close, 2),
             "equals_provider_adjusted_close_rounded_2dp": v == round(adjusted, 2),
             "price_semantics_verified": False} for v in values]


def review(raw, read_at, candidate=None):
    """Pure review of the existing 430-day materialization capture.

    The price calendar is the completed-session 365-day window. These are date
    inventory gaps, never a certificate of held-period/account requirements.
    Numeric equality is exact, with no tolerance or inferred adjustment model.
    """
    instant(read_at)
    _validate_raw(raw)
    completed = day(latest_completed_xnys_session(read_at)["latest_completed_session_date"])
    start = completed - timedelta(days=365)
    candidate_rows, candidate_adjusted, candidate_meta = {}, {}, None
    if candidate is not None:
        research = validate_research(candidate, read_at=read_at)["payload"]
        # Reuse existing receipt/CSV/provider validation. Performance metrics are
        # discarded; only the declared unadjusted close enters this comparison.
        candidate_rows = {r["session"]: r["close"] for r in research["rows"]}
        candidate_adjusted = {r["session"]: r["provider_adjusted_close"] for r in research["rows"]}
        candidate_meta = {"receipt_sha256": candidate["receipt_sha256"], "input_sha256": digest(candidate),
                          "file_sha256": {k: hashlib.sha256(v.encode("utf-8")).hexdigest() for k, v in candidate["files"].items()},
                          "known_at": research["known_at"], "period_start": research["period_start"],
                          "period_end": research["period_end"], "sessions": research["sessions"],
                          "price_semantics": "DECLARED_USD_UNADJUSTED_CLOSE",
                          "availability": "RETROSPECTIVE_NOT_HISTORICAL_VINTAGE",
                          "source_authenticity_certified": False}
    delivery = review_delivery(raw, read_at)
    sources = delivery["payload"]["sources"]
    for value in sources.values():
        value["schema_available"] = all(raw["schemas"][t] == list(annex_sources.COLUMNS[t])
            for t in ("market_indicators", "indicator_meta", "collection_run", "collection_stage"))
        if not value["schema_available"]:
            value.update(state="UNAVAILABLE_SCHEMA", label="원천·수집 근거 저장 구조 미지원")
    # Rebind the nested result after adding schema diagnostics, preserving flags.
    delivery["sha256"] = digest(delivery["payload"])
    schema_available = raw["schemas"]["portfolio_etf"] == list(annex_sources.COLUMNS["portfolio_etf"])
    stored, row_reviews, classes = {}, [], Counter()
    for row in raw["rows"]["portfolio_etf"]:
        state, observed = classify_price(row, completed)
        classes[state] += 1
        row_reviews.append({"row_id": row[0], "materialization_date": row[1], "price_asof": row[4],
                            "price": row[3], "row_sha256": digest(row), "classification": state,
                            "date_repair_authorized": False})
        if observed is not None and start <= observed <= completed:
            stored.setdefault(observed.isoformat(), []).append(row)
    sessions, price_counts, comparison_counts = [], Counter(), Counter()
    rounding = {"overlap_sessions": 0, "any_unadjusted_rounded2_match_sessions": 0,
                "all_unadjusted_rounded2_match_sessions": 0, "any_adjusted_rounded2_match_sessions": 0}
    current = start
    while schema_available and current <= completed:
        if _is_xnys_session(current):
            session = current.isoformat()
            rows = stored.get(session, [])
            values = sorted({r[3] for r in rows})
            state = ("MISSING_STORED_DATE" if not rows else "SINGLE_STORED_VALUE" if len(rows) == 1
                     else "REPEATED_SAME_VALUE" if len(values) == 1 else "CONFLICTING_STORED_VALUES")
            close = candidate_rows.get(session)
            comparison = ("NO_CANDIDATE" if candidate is None else "OUTSIDE_CANDIDATE" if close is None
                          else "RETROSPECTIVE_GAP_CANDIDATE" if not rows
                          else "CONFLICT_HAS_EXACT_MATCH" if len(values) > 1 and close in values
                          else "EXACT_NUMERIC_MATCH" if len(values) == 1 and values[0] == close
                          else "NUMERIC_OR_SEMANTICS_DIFFER")
            price_counts[state] += 1
            comparison_counts[comparison] += 1
            diagnostics = _rounding_diagnostics(values, close, candidate_adjusted[session]) if close is not None else None
            if diagnostics:
                rounding["overlap_sessions"] += 1
                rounding["any_unadjusted_rounded2_match_sessions"] += any(d["equals_unadjusted_close_rounded_2dp"] for d in diagnostics)
                rounding["all_unadjusted_rounded2_match_sessions"] += all(d["equals_unadjusted_close_rounded_2dp"] for d in diagnostics)
                rounding["any_adjusted_rounded2_match_sessions"] += any(d["equals_provider_adjusted_close_rounded_2dp"] for d in diagnostics)
            sessions.append({"session": session, "state": state, "label": PRICE_STATES[state],
                "stored_row_ids": [r[0] for r in rows], "stored_values": values,
                "candidate_close": close, "comparison": comparison, "comparison_label": COMPARISON_STATES[comparison],
                "candidate_provider_adjusted_close": candidate_adjusted.get(session),
                "rounding_diagnostics": diagnostics,
                "stored_minus_candidate_usd": [v - close for v in values] if close is not None else None,
                "original_price_semantics_verified": False, "resolution_authorized": False})
        current += timedelta(days=1)
    summary = {"captured_rows": len(row_reviews), "row_classifications": dict(sorted(classes.items())),
               "window_sessions": len(sessions) if schema_available else None,
               "price_states": dict(sorted(price_counts.items())) if schema_available else None,
               "comparison_states": dict(sorted(comparison_counts.items())) if schema_available else None}
    summary["rounding_diagnostics"] = rounding if schema_available else None
    payload = {"contract": CONTRACT, "scope": "STORED_SOURCE_AND_RETROSPECTIVE_CANDIDATE_REVIEW",
               "read_at": read_at, "source_sha256": digest(raw), "window_start": start.isoformat(),
               "latest_completed_session": completed.isoformat(), "capture_materialization_window_days": annex_sources.WINDOW_DAYS,
               "state": "REVIEW_ONLY" if schema_available else "UNAVAILABLE_PRICE_SCHEMA",
               "candidate": candidate_meta, "summary": summary, "price_rows": row_reviews,
               "sessions": sessions, "delivery": delivery, "equality_policy": "EXACT_NUMERIC_COMPARISON_ONLY",
               "rounding_policy": "PYTHON_ROUND_2DP_DIAGNOSTIC_ONLY_NOT_RESOLUTION",
               "freshness_policy_status": "UNSET", "freshness_permission_granted": False,
               "historical_public_availability_certified": False, "source_authenticity_certified": False,
               "price_repair_authorized": False, "backfill_authorized": False,
               "production_connected": False, "execution_authority": False, "db_writes": False,
               "external_network_used": False}
    return {"payload": payload, "sha256": digest(payload)}


def capture(con, read_at, candidate=None):
    return review(annex_sources.capture_raw(con, read_at), read_at, candidate)

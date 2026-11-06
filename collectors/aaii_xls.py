"""Explicit native AAII XLS candidates. No network, file, DB or import-time IO.

Only cached BIFF8 cell values are read. No Excel process, formulas, VBA or
embedded objects execute. Every dated observation remains in the result;
older bad rows are flagged, while an invalid newest row rejects the source.
The diagnostic tolerances below do not authorize a production source policy.
"""
from datetime import datetime, time
from decimal import Decimal
import hashlib
import io
import math
import re
from types import MappingProxyType
from zoneinfo import ZoneInfo

from collectors.aaii import AAIIError, MAX_BYTES, MAX_ROWS, SOURCE_URL, _instant
from indicator_registry import get_indicator

SCHEMA = "NATIVE_XLS_REPORTED_V1"
PARSER_VERSION = "aaii_native_reported_xls_v1"
READER_VERSION = "2.0.2"
OLE_MAGIC = bytes.fromhex("d0cf11e0a1b11ae1")
SUM_DIAGNOSTIC_BOUND = Decimal("0.0000015")
CACHED_SPREAD_BOUND = Decimal("0.000000000001")
MAX_PHYSICAL_ROWS = 5000
MAX_PHYSICAL_COLUMNS = 64
QUALITY_LABELS = MappingProxyType({
    "NATIVE_MISSING_COMPONENT": "비율 성분 빈 값",
    "NATIVE_COMPONENT_ERROR": "비율 성분의 Excel 오류",
    "NATIVE_COMPONENT_NOT_NUMERIC": "비율 성분이 숫자가 아님",
    "NATIVE_COMPONENT_NOT_FINITE": "비율 성분이 유한하지 않음",
    "NATIVE_COMPONENT_OUT_OF_RANGE": "비율 성분이 0~1 범위를 벗어남",
    "NATIVE_SUM_DIAGNOSTIC_CONFLICT": "성분 합이 진단용 가정 범위를 벗어남",
    "NATIVE_CACHED_SPREAD_MISSING": "저장된 스프레드 빈 값",
    "NATIVE_CACHED_SPREAD_ERROR": "저장된 스프레드의 Excel 오류",
    "NATIVE_CACHED_SPREAD_NOT_NUMERIC": "저장된 스프레드가 숫자가 아님",
    "NATIVE_CACHED_SPREAD_NOT_FINITE": "저장된 스프레드가 유한하지 않음",
    "NATIVE_CACHED_SPREAD_CONFLICT": "저장된 스프레드와 성분 차이 불일치",
})
_HEADERS = {(2, 0): "Reported", (3, 0): "Date", (3, 1): "Bullish",
            (3, 2): "Neutral", (3, 3): "Bearish", (2, 6): "Bull-Bear", (3, 6): "Spread"}
_TYPES = {0: "EMPTY", 1: "TEXT", 2: "NUMBER", 3: "DATE", 4: "BOOLEAN", 5: "ERROR", 6: "BLANK"}
_FOOTER_MARKER = "Observations over life of survey"
_FOOTER_LABELS = frozenset(("Avg", "STD", "Avg + Std", "Avg - Std", "Count", "Max", "Min"))
_ANNUAL_FOOTER_LABEL = re.compile(r"(?:Max|Min|Avg\.?|Std Dev|Count) '[0-9]{2}")


def _load_reader():
    try:
        import xlrd
    except ImportError:
        raise AAIIError("NATIVE_XLS_READER_UNAVAILABLE") from None
    if xlrd.__version__ != READER_VERSION:
        raise AAIIError("NATIVE_XLS_READER_VERSION")
    return xlrd


def _cell(sheet, row, column):
    if column >= sheet.row_len(row):
        return 0, ""
    cell = sheet.cell(row, column)
    return cell.ctype, cell.value


def _payload(kind, value, reader):
    if type(kind) is not int or kind not in _TYPES:
        raise AAIIError("NATIVE_CELL_TYPE_INVALID")
    text = repr(value)
    if len(text) > 256:
        raise AAIIError("NATIVE_CELL_VALUE_LIMIT")
    numeric = type(value) in (int, float)
    finite = numeric and math.isfinite(value)
    return {"cell_type": _TYPES[kind], "raw_repr": text,
            "decimal": str(Decimal(str(value))) if finite else None,
            "binary64_hex": float(value).hex() if numeric else None,
            "error_text": reader.error_text_from_code.get(value, "UNKNOWN_EXCEL_ERROR") if kind == 5 else None}


def _fraction(kind, value, *, cached=False):
    prefix = "NATIVE_CACHED_SPREAD" if cached else "NATIVE_COMPONENT"
    if kind in (0, 6):
        return None, "NATIVE_CACHED_SPREAD_MISSING" if cached else "NATIVE_MISSING_COMPONENT"
    if kind == 5:
        return None, prefix + "_ERROR"
    if kind != 2 or type(value) not in (int, float):
        return None, prefix + "_NOT_NUMERIC"
    if not math.isfinite(value):
        return None, prefix + "_NOT_FINITE"
    result = Decimal(str(value))
    if not cached and not 0 <= result <= 1:
        return None, prefix + "_OUT_OF_RANGE"
    return result, None


def _reported_day(reader, value, date_mode, retrieved):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise AAIIError("NATIVE_DATE_INVALID")
    try:
        stamp = reader.xldate_as_datetime(value, date_mode)
        if not isinstance(stamp, datetime) or stamp.time() != time.min or stamp.year < 1900:
            raise ValueError()
    except (ValueError, OverflowError, TypeError):
        raise AAIIError("NATIVE_DATE_INVALID") from None
    day = stamp.date()
    if day > retrieved.astimezone(ZoneInfo("America/New_York")).date():
        raise AAIIError("FUTURE_REPORTED_DATE")
    return day


def _observation(sheet, row, day, reader):
    cells = {letter: _cell(sheet, row, column) for letter, column in (("B", 1), ("C", 2), ("D", 3), ("G", 6))}
    payloads = {letter: _payload(*cell, reader) for letter, cell in cells.items()}
    values, codes = [], []
    for letter in ("B", "C", "D"):
        value, code = _fraction(*cells[letter])
        values.append(value)
        if code:
            codes.append(code)
    component_valid = all(value is not None for value in values)
    total_error = sum(values) - Decimal(1) if component_valid else None
    if total_error is not None and abs(total_error) > SUM_DIAGNOSTIC_BOUND:
        codes.append("NATIVE_SUM_DIAGNOSTIC_CONFLICT")
    cached, code = _fraction(*cells["G"], cached=True)
    if code:
        codes.append(code)
    spread = values[0] - values[2] if values[0] is not None and values[2] is not None else None
    cached_delta = cached - spread if cached is not None and spread is not None else None
    if cached_delta is not None and abs(cached_delta) > CACHED_SPREAD_BOUND:
        codes.append("NATIVE_CACHED_SPREAD_CONFLICT")
    codes = sorted(set(codes))
    usable = not codes
    return {"reported_date": day.isoformat(), "reported_date_text": day.isoformat(),
            "year_basis": "SOURCE_FULL_DATE", "observation_date": None, "publication_at": None,
            "bullish": float(values[0] * 100) if usable else None,
            "neutral": float(values[1] * 100) if usable else None,
            "bearish": float(values[2] * 100) if usable else None,
            "value": float(spread * 100) if usable else None, "unit": "%p", "source_row": row + 1,
            "source_values": [payloads[letter]["error_text"] or payloads[letter]["decimal"]
                              or payloads[letter]["raw_repr"] for letter in ("B", "C", "D")],
            "unknown_reasons": ["SURVEY_PERIOD_UNCONFIRMED", "PUBLICATION_TIME_UNCONFIRMED", *codes],
            "valid_candidate": usable,
            "native_row": {"sheet": "SENTIMENT", "cells": payloads, "quality_codes": codes,
                           "components_valid": component_valid,
                           "sum_error_fraction": str(total_error) if total_error is not None else None,
                           "spread_pp_from_components": str(spread * 100) if spread is not None else None,
                           "cached_spread_delta_fraction": str(cached_delta) if cached_delta is not None else None}}


def parse_native_candidate(raw, *, retrieved_at, reported_year=None):
    """Parse a caller-pinned native XLS into a non-production candidate.

    Full source dates always win; a caller-supplied year is rejected. The
    newest dated row must pass all declared diagnostics.
    Older problematic rows remain present with null public values and their
    original cell representations, rather than becoming valid zeroes.
    """
    if not isinstance(raw, bytes) or not 0 < len(raw) <= MAX_BYTES:
        raise AAIIError("SOURCE_SIZE_LIMIT")
    if len(raw) < 512 or not raw.startswith(OLE_MAGIC) or len(raw) % 512:
        raise AAIIError("NATIVE_OLE_BIFF8_REQUIRED")
    if reported_year is not None:
        raise AAIIError("NATIVE_REPORTED_YEAR_NOT_APPLICABLE")
    retrieved = _instant(retrieved_at)
    reader = _load_reader()
    book, observations = None, []
    try:
        diagnostic = io.StringIO()
        book = reader.open_workbook(file_contents=raw, formatting_info=True, on_demand=True,
                                    ragged_rows=True, logfile=diagnostic)
        if type(book.biff_version) is not int or book.biff_version != 80:
            raise AAIIError("NATIVE_OLE_BIFF8_REQUIRED")
        names = book.sheet_names()
        if len(names) > 16 or names.count("SENTIMENT") != 1 or type(book.datemode) is not int or book.datemode not in (0, 1):
            raise AAIIError("NATIVE_SHEET_OR_DATE_MODE_INVALID")
        sheet = book.sheet_by_name("SENTIMENT")
        if (type(sheet.nrows) is not int or not 6 <= sheet.nrows <= MAX_PHYSICAL_ROWS
                or type(sheet.ncols) is not int or not 7 <= sheet.ncols <= MAX_PHYSICAL_COLUMNS):
            raise AAIIError("NATIVE_SHEET_SIZE_LIMIT")
        if any(_cell(sheet, row, col) != (1, text) for (row, col), text in _HEADERS.items()):
            raise AAIIError("NATIVE_HEADERS_CHANGED")
        dated = [row for row in range(5, sheet.nrows) if _cell(sheet, row, 0)[0] == 3]
        if not 1 <= len(dated) <= MAX_ROWS:
            raise AAIIError("NATIVE_DATED_ROW_LIMIT")
        previous = None
        for row in range(5, dated[-1] + 1):
            kind, value = _cell(sheet, row, 0)
            if kind != 3:
                if all(_cell(sheet, row, col)[0] in (0, 6) for col in (0, 1, 2, 3, 6)):
                    continue
                raise AAIIError("NATIVE_DATE_CELL_REQUIRED")
            day = _reported_day(reader, value, book.datemode, retrieved)
            if previous is not None and day <= previous:
                raise AAIIError("DUPLICATE_OR_UNORDERED_REPORTED_DATE")
            previous = day
            observations.append(_observation(sheet, row, day, reader))
        # Only the observed, explicitly labelled footer is outside the date
        # table. Blank separators never terminate this check: a newer text or
        # malformed date cannot hide behind a blank and expose an older value.
        footer_started = False
        for row in range(dated[-1] + 1, sheet.nrows):
            kind, value = _cell(sheet, row, 0)
            empty_components = all(_cell(sheet, row, col)[0] in (0, 6) for col in (1, 2, 3, 6))
            if kind in (0, 6) and empty_components:
                continue
            if kind == 1 and value == _FOOTER_MARKER:
                if footer_started or not empty_components:
                    raise AAIIError("NATIVE_DATE_CELL_REQUIRED")
                footer_started = True
                continue
            if footer_started and kind == 1 and isinstance(value, str) and (
                    value in _FOOTER_LABELS or _ANNUAL_FOOTER_LABEL.fullmatch(value)):
                continue
            raise AAIIError("NATIVE_DATE_CELL_REQUIRED")
        if diagnostic.getvalue():
            raise AAIIError("NATIVE_WORKBOOK_DIAGNOSTIC")
        observations.reverse()
        if not observations[0]["valid_candidate"]:
            raise AAIIError("NATIVE_LATEST_ROW_INVALID")
        def count(code):
            return sum(code in row["native_row"]["quality_codes"] for row in observations)
        quality = {"contract": "chronos.aaii_native_quality.v1", "sheet": "SENTIMENT", "biff_version": 80,
                   "date_mode": book.datemode, "physical_rows": sheet.nrows, "physical_columns": sheet.ncols,
                   "dated_rows": len(observations),
                   "component_rows": sum(row["native_row"]["components_valid"] for row in observations),
                   "candidate_valid_rows": sum(row["valid_candidate"] for row in observations),
                   "flagged_rows": sum(not row["valid_candidate"] for row in observations),
                   "missing_component_rows": count("NATIVE_MISSING_COMPONENT"),
                   "invalid_component_rows": sum(any(code.startswith("NATIVE_COMPONENT_") for code in row["native_row"]["quality_codes"]) for row in observations),
                   "sum_diagnostic_conflict_rows": count("NATIVE_SUM_DIAGNOSTIC_CONFLICT"),
                   "cached_spread_conflict_rows": count("NATIVE_CACHED_SPREAD_CONFLICT"),
                   "latest_candidate_valid": True,
                   "history_complete_without_flags": all(row["valid_candidate"] for row in observations),
                   "diagnostic_assumptions_not_approved_policy": True,
                   "sum_diagnostic_bound_fraction": str(SUM_DIAGNOSTIC_BOUND),
                   "sum_diagnostic_assumption": "AT_MOST_SIX_DECIMAL_FRACTION_ROUNDING_NOT_APPROVED_PRODUCTION_POLICY",
                   "cached_spread_tolerance_fraction": str(CACHED_SPREAD_BOUND),
                   "quality_codes": sorted({code for row in observations for code in row["native_row"]["quality_codes"]}),
                   "dependency": {"name": "xlrd", "version": READER_VERSION},
                   "formulas_recalculated": False, "macros_executed": False,
                   "automatic_transition_allowed": False, "manual_form_removal_allowed": False}
        return {"contract": "chronos.aaii_candidate.v1", "authority": "CANDIDATE_ONLY", "canonical_write": False,
                "keyword": "Bull-Bear Spread", "source_id": "AAII", "source_url": SOURCE_URL,
                "source_policy_revision": get_indicator("Bull-Bear Spread").source_policy_revision,
                "parser_version": PARSER_VERSION, "schema": SCHEMA, "scale": "fraction",
                "raw_sha256": hashlib.sha256(raw).hexdigest(), "raw_bytes": len(raw),
                "retrieved_at": retrieved.isoformat(), "reported_year": reported_year,
                "origin_authenticated": False, "selected": observations[0], "observations": observations,
                "native_quality": quality}
    except AAIIError:
        raise
    except Exception:
        raise AAIIError("NATIVE_WORKBOOK_INVALID") from None
    finally:
        if book is not None:
            try:
                book.release_resources()
            except Exception:
                pass

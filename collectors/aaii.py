"""Pure AAII candidate parsers. Never fetch, write or certify publication dates."""
import csv
from datetime import date, datetime, timezone
from decimal import Decimal
import hashlib
import io
import re
from zoneinfo import ZoneInfo

from indicator_registry import get_indicator

SOURCE_URL = "https://www.aaii.com/sentimentsurvey/sent_results"
PARSER_VERSION = "aaii_reported_table_v1"
MAX_BYTES = 2 * 1024**2
MAX_ROWS = 2600
HEADERS = ("Reported Date", "Bullish", "Neutral", "Bearish")
_MONTHS = {name: i for i, name in enumerate(("Jan", "Feb", "Mar", "Apr", "May", "Jun",
                                           "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"), 1)}


class AAIIError(ValueError):
    """Stable code only. Do not attach payload, URL arguments or credentials."""


def _instant(value):
    try:
        if not isinstance(value, str):
            raise ValueError
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if result.utcoffset() is None or result > datetime.now(timezone.utc):
            raise ValueError
        return result.astimezone(timezone.utc)
    except (ValueError, TypeError, OverflowError):
        raise AAIIError("INVALID_RETRIEVED_AT") from None


def _reported_date(text, reported_year):
    """A Reported Date is not automatically a survey-end/publication date."""
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            day = date.fromisoformat(text)
            return day, "SOURCE_FULL_DATE"
        match = re.fullmatch(r"([A-Z][a-z]{2}) (\d{1,2})(?:, (\d{4}))?", text)
        if not match or match[1] not in _MONTHS:
            raise ValueError
        if match[3]:
            return date(int(match[3]), _MONTHS[match[1]], int(match[2])), "SOURCE_FULL_DATE"
        if reported_year is None:
            raise AAIIError("REPORTED_YEAR_REQUIRED")
        return date(reported_year, _MONTHS[match[1]], int(match[2])), "CALLER_ASSERTED_YEAR"
    except (ValueError, OverflowError) as exc:
        if isinstance(exc, AAIIError):
            raise
        raise AAIIError("INVALID_REPORTED_DATE") from None


def _percentage(text, scale):
    if not re.fullmatch(r"(?:0|[1-9]\d{0,2})(?:\.\d{1,4})?%?", text):
        raise AAIIError("INVALID_PERCENTAGE")
    if scale == "fraction" and text.endswith("%"):
        raise AAIIError("PERCENT_MARK_IN_FRACTION_SCHEMA")
    number = text.removesuffix("%")
    if scale == "fraction" and "." not in number:
        raise AAIIError("FRACTION_PRECISION_REQUIRED")
    factor = Decimal(100) if scale == "fraction" else Decimal(1)
    value = Decimal(number) * factor
    if not 0 <= value <= 100:
        raise AAIIError("PERCENTAGE_OUT_OF_RANGE")
    decimals = len(number.split(".")[1]) if "." in number else 0
    return value, Decimal(1).scaleb(-decimals) * factor / 2


def parse_candidate(raw, *, schema, scale, retrieved_at, reported_year=None):
    """Explicit HTML/CSV/native-XLS source, always a non-publishing candidate.

    All results are CANDIDATE_ONLY, including data fetched from the official
    origin. Caller-supplied years are marked; no year rollover is guessed.
    """
    if not isinstance(raw, bytes) or not 0 < len(raw) <= MAX_BYTES:
        raise AAIIError("SOURCE_SIZE_LIMIT")
    if schema not in ("HTML_REPORTED_V1", "CSV_EXPORT_V1", "NATIVE_XLS_REPORTED_V1") or scale not in ("percent", "fraction"):
        raise AAIIError("UNSUPPORTED_SCHEMA_OR_SCALE")
    if schema == "NATIVE_XLS_REPORTED_V1":
        if scale != "fraction":
            raise AAIIError("NATIVE_FRACTION_SCHEMA_REQUIRED")
        from collectors.aaii_xls import parse_native_candidate
        return parse_native_candidate(raw, retrieved_at=retrieved_at, reported_year=reported_year)
    if reported_year is not None and (type(reported_year) is not int or not 1900 <= reported_year <= 9999):
        raise AAIIError("INVALID_REPORTED_YEAR")
    instant = _instant(retrieved_at)
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeError:
        raise AAIIError("UNSUPPORTED_SOURCE_ENCODING") from None
    if schema == "HTML_REPORTED_V1":
        if scale != "percent":
            raise AAIIError("HTML_PERCENT_SCHEMA_REQUIRED")
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(text, "html.parser")
        title = soup.title.get_text(" ", strip=True).lower() if soup.title else ""
        if any(word in title for word in ("access denied", "just a moment", "captcha", "log in", "login")):
            raise AAIIError("ACCESS_DOCUMENT")
        headings = [h.get_text(" ", strip=True) for h in soup.find_all(("h1", "h2"))]
        if "Sentiment Survey Historical Data" not in headings:
            raise AAIIError("SOURCE_HEADING_CHANGED")
        tables = []
        for table in soup.find_all("table"):
            rows = [[cell.get_text(" ", strip=True) for cell in row.find_all(("td", "th"), recursive=False)]
                    for row in table.find_all("tr")]
            if rows and tuple(rows[0]) == HEADERS:
                tables.append(rows)
        if len(tables) != 1:
            raise AAIIError("SOURCE_TABLE_MISSING_OR_AMBIGUOUS")
        rows = tables[0]
    else:
        try:
            rows = list(csv.reader(io.StringIO(text), strict=True))
        except csv.Error:
            raise AAIIError("INVALID_CSV_EXPORT") from None
    if not rows or tuple(rows[0]) != HEADERS or not 1 <= len(rows) - 1 <= MAX_ROWS:
        raise AAIIError("SOURCE_HEADERS_OR_ROW_COUNT_CHANGED")
    observations = []
    previous = None
    for source_row, row in enumerate(rows[1:], 2):
        if len(row) != 4 or any(not item.strip() for item in row):
            raise AAIIError("SOURCE_ROW_SHAPE_CHANGED")
        row = [item.strip() for item in row]
        day, year_basis = _reported_date(row[0], reported_year)
        if day > instant.astimezone(ZoneInfo("America/New_York")).date():
            raise AAIIError("FUTURE_REPORTED_DATE")
        if previous is not None and day >= previous:
            raise AAIIError("DUPLICATE_OR_UNORDERED_REPORTED_DATE")
        previous = day
        parsed = [_percentage(item, scale) for item in row[1:]]
        values, errors = zip(*parsed)
        if abs(sum(values) - Decimal(100)) > sum(errors):
            raise AAIIError("PERCENTAGE_SUM_MISMATCH")
        unknown = ["SURVEY_PERIOD_UNCONFIRMED", "PUBLICATION_TIME_UNCONFIRMED"]
        if year_basis == "CALLER_ASSERTED_YEAR":
            unknown.append("REPORTED_YEAR_CALLER_ASSERTED")
        observations.append({"reported_date": day.isoformat(), "reported_date_text": row[0],
                             "year_basis": year_basis, "observation_date": None, "publication_at": None,
                             "bullish": float(values[0]), "neutral": float(values[1]), "bearish": float(values[2]),
                             "value": float(values[0] - values[2]), "unit": "%p", "source_row": source_row,
                             "source_values": row[1:], "unknown_reasons": unknown})
    return {"contract": "chronos.aaii_candidate.v1", "authority": "CANDIDATE_ONLY", "canonical_write": False,
            "keyword": "Bull-Bear Spread", "source_id": "AAII", "source_url": SOURCE_URL,
            "source_policy_revision": get_indicator("Bull-Bear Spread").source_policy_revision,
            "parser_version": PARSER_VERSION, "schema": schema, "scale": scale,
            "raw_sha256": hashlib.sha256(raw).hexdigest(), "raw_bytes": len(raw),
            "retrieved_at": instant.isoformat(), "reported_year": reported_year,
            "origin_authenticated": False, "selected": observations[0], "observations": observations}

"""Compare protected broker observations with the combined USD trade ledger.

All rows retain their input positions. Equality identifies review candidates
only. The caller supplies independently verified source coverage and scope.
"""
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation
from itertools import chain, islice
import re

from record_taxonomy import TRADE_ACTIONS


CONTRACT = "chronos.broker_history_reconciliation.v1"
STATE_LABELS = {
    "POSSIBLE_MATCH": "기존 원장과 가능한 일치",
    "AMBIGUOUS_MATCH": "일치 후보 여러 개",
    "SOURCE_ONLY": "동일 조건 원장 후보 없음",
    "NON_TRADE": "비매매 관측",
    "UNVERIFIED": "대조 근거 미확인",
    "CANCELLATION": "취소 관측",
    "LEDGER_ONLY": "동일 조건 증권사 후보 없음",
}
KIND_LABELS = {
    "TRADE": "매매", "ORDER": "주문", "EXECUTION": "체결",
    "DEPOSIT": "입금", "WITHDRAWAL": "출금", "DIVIDEND": "배당",
    "INTEREST": "이자", "FX": "환전", "RP": "RP", "TAX": "세금",
    "FEE": "수수료", "TRANSFER": "이체", "CORPORATE_ACTION": "기업행사",
    "CASH": "기타 현금", "OTHER": "기타", "UNKNOWN": "유형 미확인",
}
_TRADE_KINDS = ("TRADE", "ORDER", "EXECUTION")
_NON_TRADE_KINDS = frozenset(KIND_LABELS).difference(_TRADE_KINDS, ("UNKNOWN",))
_ACTIONS = (*TRADE_ACTIONS, "OTHER")
_AMOUNTS = ("amount", "net_amount", "amount_krw", "commission", "tax")
MAX_ROWS = 50_000
MAX_DATE_CANDIDATES = 7
MAX_MATCH_IDS = 100


class HistoryReconciliationError(ValueError):
    """A fixed diagnostic without supplied data."""


def _day(value):
    if isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        try:
            return date.fromisoformat(value).isoformat()
        except ValueError:
            pass
    return None


def _dates(values):
    if not isinstance(values, list) or len(values) > MAX_DATE_CANDIDATES:
        return [], False
    parsed = [_day(value) for value in values]
    return list(dict.fromkeys(day for day in parsed if day is not None)), None not in parsed


def _ticker(value):
    if isinstance(value, str) and re.fullmatch(r"(?:[A-Z][A-Z0-9.^-]{0,20}|[0-9]{6})", value):
        return value
    return None


def _decimal(value, *, ledger=False):
    if isinstance(value, str):
        if len(value) <= 512 and re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)", value):
            return value
    elif ledger and type(value) in (int, float, Decimal):
        try:
            number = Decimal(str(value))
        except (InvalidOperation, ValueError):
            return None
        # Bound expansion before formatting scientific notation.
        if number.is_finite() and abs(number.adjusted()) <= 320 and abs(number.as_tuple().exponent) <= 512:
            text = format(number, "f")
            if len(text) <= 512:
                return text
    return None


def _trade_fields_usable(row):
    quantity, price = row["quantity"], row["unit_price"]
    return (row["action"] in TRADE_ACTIONS and row["ticker"] is not None and bool(row["day_candidates"])
            and quantity is not None and price is not None and Decimal(quantity) > 0 and Decimal(price) > 0)


def _source_row(value, index):
    if not isinstance(value, dict):
        value = {}
    provider, action, kind = (value.get(name) for name in ("provider", "action", "kind"))
    currency, cancellation, pin = (value.get(name) for name in ("currency", "cancellation", "evidence_ref"))
    days, valid_dates = _dates(value.get("day_candidates"))
    row = {
        "provider": provider if provider in ("meritz", "toss") else None,
        "state": "UNVERIFIED",
        "day_candidates": days,
        "ticker": _ticker(value.get("ticker")),
        "action": action if action in _ACTIONS else None,
        "quantity": _decimal(value.get("quantity")),
        "unit_price": _decimal(value.get("unit_price")),
        "currency": currency if isinstance(currency, str) and re.fullmatch(r"[A-Z]{3}", currency) else None,
        "kind": kind if isinstance(kind, str) and kind in KIND_LABELS else "UNKNOWN",
        "cancellation": cancellation if type(cancellation) is bool else None,
        "evidence_ref": pin if isinstance(pin, str) and re.fullmatch(r"[0-9a-f]{64}", pin) else None,
        "source_index": index,
        "ledger_id": None,
        "candidate_count": 0,
        "possible_ledger_ids": [],
        **{name: _decimal(value.get(name)) for name in _AMOUNTS},
    }
    if (row["provider"] is None or row["evidence_ref"] is None or row["cancellation"] is None
            or not valid_dates):
        return row
    if row["cancellation"]:
        row["state"] = "CANCELLATION"
    elif row["action"] == "OTHER" and row["kind"] in _NON_TRADE_KINDS and days:
        row["state"] = "NON_TRADE"
    elif row["kind"] in _TRADE_KINDS and row["currency"] == "USD" and _trade_fields_usable(row):
        row["state"] = "SOURCE_ONLY"
    return row


def _ledger_row(value):
    if not isinstance(value, dict):
        value = {}
    ident, action, day = value.get("id"), value.get("action"), _day(value.get("date"))
    return {
        "provider": "ledger",
        "state": "UNVERIFIED",
        "day_candidates": [day] if day is not None else [],
        "ticker": _ticker(value.get("ticker")),
        "action": action if action in _ACTIONS else None,
        "quantity": _decimal(value.get("quantity"), ledger=True),
        "unit_price": _decimal(value.get("price"), ledger=True),
        "currency": "USD",
        "kind": "TRADE",
        "cancellation": None,
        "evidence_ref": None,
        "source_index": None,
        "ledger_id": ident if type(ident) is int and 0 < ident < 2**63 else None,
        "candidate_count": 0,
        "possible_ledger_ids": [],
        **dict.fromkeys(_AMOUNTS),
    }


def _trade_keys(row):
    terms = row["ticker"], row["action"], Decimal(row["quantity"]), Decimal(row["unit_price"])
    return [(day, *terms) for day in row["day_candidates"]]


def _apply_matches(sources, ledger):
    ledger_ids = Counter(row["ledger_id"] for row in ledger)
    ledger_by_key = defaultdict(list)
    for row in ledger:
        ident = row["ledger_id"]
        if ident is not None and ledger_ids[ident] == 1 and _trade_fields_usable(row):
            key, = _trade_keys(row)
            ledger_by_key[key].append(row)
            row["state"] = "LEDGER_ONLY"

    # Count collisions by key, without expanding the source×ledger product
    # when many rows share a price, quantity, date and symbol.
    matched = []
    sources_per_key = Counter()
    for row in sources:
        if row["state"] == "SOURCE_ONLY":
            keys = [key for key in _trade_keys(row) if key in ledger_by_key]
            if keys:
                matched.append((row, keys))
                sources_per_key.update(keys)

    ambiguous_keys = set()
    for row, keys in matched:
        count = sum(len(ledger_by_key[key]) for key in keys)
        ambiguous = count > 1 or any(sources_per_key[key] > 1 for key in keys)
        row["state"] = "AMBIGUOUS_MATCH" if ambiguous else "POSSIBLE_MATCH"
        row["candidate_count"] = count
        matches = chain.from_iterable(ledger_by_key[key] for key in keys)
        row["possible_ledger_ids"] = [match["ledger_id"] for match in islice(matches, MAX_MATCH_IDS)]
        if ambiguous:
            ambiguous_keys.update(keys)

    for key, count in sources_per_key.items():
        for row in ledger_by_key[key]:
            row["state"] = "AMBIGUOUS_MATCH" if key in ambiguous_keys else "POSSIBLE_MATCH"
            row["candidate_count"] = count


def reconcile_history(source_rows, ledger_rows):
    """Return exact numeric/date candidates while keeping original row grain."""
    if (not isinstance(source_rows, list) or not isinstance(ledger_rows, list)
            or len(source_rows) > MAX_ROWS or len(ledger_rows) > MAX_ROWS):
        raise HistoryReconciliationError("HISTORY_RECONCILIATION_LIMIT")
    sources = [_source_row(row, index) for index, row in enumerate(source_rows)]
    ledger = [_ledger_row(row) for row in ledger_rows]
    _apply_matches(sources, ledger)
    source_counts = Counter(row["state"] for row in sources)
    ledger_counts = Counter(row["state"] for row in ledger)
    return {
        "contract": CONTRACT,
        "status": "PARTIAL" if source_counts["UNVERIFIED"] or ledger_counts["UNVERIFIED"] else "COMPLETE",
        "summary": {
            "source_row_count": len(sources),
            "ledger_row_count": len(ledger),
            "source_state_counts": {state: source_counts[state] for state in STATE_LABELS},
            "ledger_state_counts": {state: ledger_counts[state] for state in STATE_LABELS},
        },
        "source_rows": sources,
        "ledger_rows": ledger,
        "canonical_write": False,
        "financial_import_allowed": False,
        "completeness_certified": False,
    }

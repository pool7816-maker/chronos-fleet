"""Compare protected securities movements without inferring transfer identity or tax lots."""

from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal, localcontext
import re

from broker_history_projection import MERITZ_KINDS
from broker_history_reconciliation import _decimal
from broker_meritz_history import _number
from broker_meritz_settlement import text
from research_observations import digest


_US_MERITZ_VENUES = {"AX", "NY", "OQ"}
_TICKER = re.compile(r"[A-Z0-9][A-Z0-9.-]{0,20}")
_TOSS_TRANSFER = {"SECURITIES_TRANSFER_IN", "SECURITIES_TRANSFER_OUT"}
_TOSS_ACTIVITY = _TOSS_TRANSFER | {"BUY", "SELL"}
_TOSS_DISPOSAL = {"SELL", "SECURITIES_TRANSFER_OUT"}
_SPLIT_DIRECTIONS = {"229030": "IN", "229040": "OUT"}
_RECEIPT = ("004010", "타사대체입고")
_PAIR_WINDOW = timedelta(days=3)

ACQUISITION_STATUS_LABELS = {
    "COVERED_IN_OBSERVATIONS": "관측 수량이 대체 수량에 도달",
    "SHORT_IN_OBSERVATIONS": "관측 수량 부족",
    "NO_REPORTED_BUYS": "이전 매수 근거 미확인",
    "HISTORY_AMBIGUOUS": "누락·중복·순서 대조 필요",
    "SPLIT_BASIS_REVIEW": "분할 전후 수량 기준 확인 필요",
}
SPLIT_VALUE_STATUS_LABELS = {"MATCH": "일치", "DIFFERENT": "차이 있음", "UNAVAILABLE": "미확인"}
SPLIT_BOOK_STATUS_LABELS = {
    "OUT_SIDE": "출고 수량과 일치",
    "IN_SIDE": "입고 수량과 일치",
    "OTHER": "양쪽 보고 수량과 다름",
    "NO_POSITION": "기존 보유 없음",
    "UNAVAILABLE": "원장 수량 미확인",
}


def _us_isin(value):
    if not isinstance(value, str) or not re.fullmatch(r"US[A-Z0-9]{9}[0-9]", value):
        return False
    digits = "".join(char if char.isdigit() else str(ord(char) - 55) for char in value)
    total = 0
    for index, char in enumerate(reversed(digits)):
        digit = int(char) * (2 if index % 2 else 1)
        total += digit if digit < 10 else digit - 9
    return total % 10 == 0


def _meritz_positive(value):
    try:
        quantity = _number(value)
    except ValueError:
        return None
    if 0 < quantity < Decimal("10000000000000000000") and quantity.as_tuple().exponent >= -12:
        return quantity
    return None


def _meritz_observations(days, symbols):
    us_mapping = Counter(ticker for code, ticker in symbols.items()
                         if code.rpartition(".")[2] in _US_MERITZ_VENUES)
    receipts, splits = [], defaultdict(list)
    observed_receipts, split_counts = 0, Counter()
    for day, rows in days.items():
        cancelled = {(row["smcd"], row["iscd"]) for row in rows if row["cncl_yn"] == "Y"}
        for row in rows:
            key = row["smcd"], row["smcd_name"]
            code = row["iscd"]
            if row["smcd"] in _SPLIT_DIRECTIONS:
                split_counts[day, code] += 1
            is_receipt = key == _RECEIPT
            is_split = (row["smcd"] in _SPLIT_DIRECTIONS and MERITZ_KINDS.get(key) == "CORPORATE_ACTION")
            if not (is_receipt or is_split):
                continue
            observed_receipts += is_receipt
            ticker = symbols.get(code)
            quantity = _meritz_positive(row.get("if_tr_qty"))
            if (row["tr_date"] != day.replace("-", "") or row["cncl_yn"] != "N"
                    or (row["smcd"], code) in cancelled or not ticker or not _TICKER.fullmatch(ticker)):
                continue
            if is_receipt and row["io_cls_code"] == "1" and code.rpartition(".")[2] in _US_MERITZ_VENUES:
                if us_mapping[ticker] == 1:
                    receipts.append((date.fromisoformat(day), ticker, quantity))
            if is_split and quantity is not None and not any(
                (candidate, code) in cancelled for candidate in _SPLIT_DIRECTIONS
            ):
                direction = _SPLIT_DIRECTIONS[row["smcd"]]
                if row["io_cls_code"] == ("1" if direction == "IN" else "2"):
                    splits[day, code].append(
                        (direction, ticker, quantity, _meritz_positive(row.get("byng_unpr")), row.get("crcd") or None)
                    )
    return receipts, splits, observed_receipts, split_counts


def _toss_deliveries(days):
    identities = defaultdict(set)
    deliveries = []
    observed_deliveries = 0
    for day, rows in days.items():
        cancelled = {row.get("symbol") for row in rows
                     if row["transactionType"] in _TOSS_TRANSFER and row["isCancellation"] is True}
        for row in rows:
            code = row["transactionType"]
            if code not in _TOSS_TRANSFER:
                continue
            observed_deliveries += code == "SECURITIES_TRANSFER_OUT"
            ticker, isin = row.get("symbol"), row.get("isinCode")
            if (row["settlementDate"] != day or row["currency"] != "USD"
                    or row["marketCountry"] not in {"US", "USA"} or not ticker or not _TICKER.fullmatch(ticker)):
                continue
            identities[ticker].add(isin if _us_isin(isin) else None)
            if (code != "SECURITIES_TRANSFER_OUT" or row["settled"] is not True
                    or row["isCancellation"] is not False or ticker in cancelled or not _us_isin(isin)):
                continue
            reported = _decimal(row.get("quantity"))
            quantity = Decimal(reported) if reported is not None else None
            deliveries.append((date.fromisoformat(day), ticker, quantity if quantity and quantity > 0 else None, isin))
    return [row for row in deliveries if len(identities[row[1]]) == 1], observed_deliveries


def _transfer_pairs(receipts, deliveries):
    by_security_quantity = defaultdict(list)
    by_ticker = defaultdict(list)
    for index, (day, ticker, quantity, _) in enumerate(deliveries):
        by_security_quantity[ticker, quantity].append((index, day))
        by_ticker[ticker].append((index, day))
    links = []
    seen = Counter()
    for arrival, ticker, quantity in receipts:
        # Unreported quantities can compete for a match, but cannot prove equality.
        pool = (by_ticker[ticker] if quantity is None
                else by_security_quantity[ticker, quantity] + by_security_quantity[ticker, None])
        candidates = [index for index, delivery in pool
                      if timedelta(0) <= arrival - delivery <= _PAIR_WINDOW]
        links.append(candidates)
        seen.update(candidates)

    pairs = []
    for (arrival, ticker, quantity), candidates in zip(receipts, links):
        if quantity is not None and len(candidates) == 1 and seen[candidates[0]] == 1:
            delivery, _, delivered_quantity, isin = deliveries[candidates[0]]
            if delivered_quantity is None:
                continue
            pairs.append(({"ticker": ticker, "toss_day": delivery.isoformat(), "meritz_day": arrival.isoformat(),
                           "quantity": text(quantity)}, isin))
    return sorted(pairs, key=lambda entry: (entry[0]["meritz_day"], entry[0]["ticker"]), reverse=True)


def _toss_activity_by_identity(days):
    activity = []
    by_ticker, by_isin = defaultdict(set), defaultdict(set)
    for day, rows in days.items():
        for row in rows:
            if row["transactionType"] not in _TOSS_ACTIVITY or row["settlementDate"] != day:
                continue
            ticker, isin = row.get("symbol"), row.get("isinCode")
            if ticker:
                by_ticker[ticker].add(len(activity))
            if isin:
                by_isin[isin].add(len(activity))
            activity.append(row)
    return activity, by_ticker, by_isin


def _positive_toss_value(value):
    parsed = _decimal(value)
    if parsed is None:
        return None
    amount = Decimal(parsed)
    return amount if amount > 0 else None


def _acquisition_inventory(pair, isin, activity, split_days):
    """Compare a documented subset of earlier observations without choosing lots."""
    departure = pair["toss_day"]
    same_day = sum(row["settlementDate"] == departure for row in activity)
    ambiguous = same_day != 1
    seen = set()
    buys, disposals = [], []
    inbound = 0
    for row in activity:
        if row["settlementDate"] >= departure:
            continue
        quantity = _positive_toss_value(row.get("quantity"))
        row_pin = digest(row)
        if (row.get("symbol") != pair["ticker"] or row.get("isinCode") != isin
                or row["currency"] != "USD" or row["marketCountry"] not in {"US", "USA"}
                or row["settled"] is not True
                or row["isCancellation"] is not False or quantity is None or row_pin in seen):
            ambiguous = True
            continue
        seen.add(row_pin)
        kind = row["transactionType"]
        if kind == "BUY":
            if _positive_toss_value(row.get("netAmount")) is None:
                ambiguous = True
                continue
            buys.append((row["settlementDate"], quantity))
        elif kind in _TOSS_DISPOSAL:
            disposals.append(quantity)
        else:
            inbound += 1

    if ambiguous:
        status = "HISTORY_AMBIGUOUS"
    elif not buys:
        status = "NO_REPORTED_BUYS"
    elif any(min(day for day, _ in buys) <= split <= departure for split in split_days):
        status = "SPLIT_BASIS_REVIEW"
    else:
        with localcontext() as context:
            context.prec = 64
            observed = sum(quantity for _, quantity in buys) - sum(disposals)
        status = "COVERED_IN_OBSERVATIONS" if observed >= Decimal(pair["quantity"]) else "SHORT_IN_OBSERVATIONS"
    return {"reported_buy_rows": len(buys), "prior_inbound_rows": inbound,
            "prior_disposal_rows": len(disposals), "quantity_status": status}


def _split_source_check(on_receipt, on_delivery):
    in_quantity, in_price, in_currency = on_receipt
    out_quantity, out_price, out_currency = on_delivery
    value_status = "UNAVAILABLE"
    if in_price is not None and out_price is not None and in_currency == out_currency:
        # Compare the reported products in their source units, without assigning basis.
        with localcontext() as context:
            context.prec = 64
            value_status = "MATCH" if in_price * in_quantity == out_price * out_quantity else "DIFFERENT"
    return {"value_status": value_status, "has_fractional_quantity": any(
        quantity != quantity.to_integral_value() for quantity in (in_quantity, out_quantity)
    )}


def build_security_review(meritz, toss, symbols, *, meritz_complete, toss_complete):
    receipts, splits, receipt_count, split_counts = _meritz_observations(meritz, symbols)
    deliveries, delivery_count = _toss_deliveries(toss)
    transfers, split_pairs = [], []
    transfers_complete = meritz_complete and toss_complete
    if transfers_complete:
        activity, by_ticker, by_isin = _toss_activity_by_identity(toss)
        split_days = defaultdict(set)
        for day, code in split_counts:
            if ticker := symbols.get(code):
                split_days[ticker].add(day)
        for pair, isin in _transfer_pairs(receipts, deliveries):
            ticker = pair["ticker"]
            relevant = [activity[index] for index in sorted(by_ticker[ticker] | by_isin[isin])]
            pair["acquisition"] = _acquisition_inventory(pair, isin, relevant, split_days[ticker])
            transfers.append(pair)
    if meritz_complete:
        for (day, code), rows in sorted(splits.items(), reverse=True):
            if split_counts[day, code] != 2 or {row[0] for row in rows} != {"IN", "OUT"}:
                continue
            sides = {direction: (quantity, price, currency) for direction, _, quantity, price, currency in rows}
            split_pairs.append({"day": day, "ticker": rows[0][1], "out_quantity": text(sides["OUT"][0]),
                                "in_quantity": text(sides["IN"][0]),
                                "source_check": _split_source_check(sides["IN"], sides["OUT"])})
    return {
        "status": "READY" if transfers_complete else "INCOMPLETE",
        "split_status": "READY" if meritz_complete else "INCOMPLETE",
        "transfer_pairs": transfers, "split_pairs": split_pairs,
        "counts": {"transfer_candidates": len(transfers), "unpaired_meritz": receipt_count - len(transfers),
                   "unpaired_toss": delivery_count - len(transfers), "split_candidates": len(split_pairs),
                   "unpaired_split_rows": sum(split_counts.values()) - 2 * len(split_pairs)},
    }

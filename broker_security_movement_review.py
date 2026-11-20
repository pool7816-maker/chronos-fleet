"""Compare protected securities movements without inferring transfer identity or tax lots."""

from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal
import re

from broker_history_projection import MERITZ_KINDS
from broker_history_reconciliation import _decimal
from broker_meritz_history import _number
from broker_meritz_settlement import text


_US_MERITZ_VENUES = {"AX", "NY", "OQ"}
_TICKER = re.compile(r"[A-Z0-9][A-Z0-9.-]{0,20}")
_TOSS_TRANSFER = {"SECURITIES_TRANSFER_IN", "SECURITIES_TRANSFER_OUT"}
_SPLIT_DIRECTIONS = {"229030": "IN", "229040": "OUT"}
_RECEIPT = ("004010", "타사대체입고")
_PAIR_WINDOW = timedelta(days=3)


def _us_isin(value):
    if not isinstance(value, str) or not re.fullmatch(r"US[A-Z0-9]{9}[0-9]", value):
        return False
    digits = "".join(char if char.isdigit() else str(ord(char) - 55) for char in value)
    total = 0
    for index, char in enumerate(reversed(digits)):
        digit = int(char) * (2 if index % 2 else 1)
        total += digit if digit < 10 else digit - 9
    return total % 10 == 0


def _meritz_quantity(row):
    try:
        quantity = _number(row.get("if_tr_qty"))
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
            quantity = _meritz_quantity(row)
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
                    splits[day, code].append((direction, ticker, quantity))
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
            deliveries.append((date.fromisoformat(day), ticker, quantity if quantity and quantity > 0 else None))
    return [row for row in deliveries if len(identities[row[1]]) == 1], observed_deliveries


def _transfer_pairs(receipts, deliveries):
    by_security_quantity = defaultdict(list)
    by_ticker = defaultdict(list)
    for index, (day, ticker, quantity) in enumerate(deliveries):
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
            delivery, _, delivered_quantity = deliveries[candidates[0]]
            if delivered_quantity is None:
                continue
            pairs.append({"ticker": ticker, "toss_day": delivery.isoformat(), "meritz_day": arrival.isoformat(),
                          "quantity": text(quantity)})
    return sorted(pairs, key=lambda pair: (pair["meritz_day"], pair["ticker"]), reverse=True)


def build_security_review(meritz, toss, symbols, *, complete):
    receipts, splits, receipt_count, split_counts = _meritz_observations(meritz, symbols)
    deliveries, delivery_count = _toss_deliveries(toss)
    transfers, split_pairs = [], []
    if complete:
        transfers = _transfer_pairs(receipts, deliveries)
        for (day, code), rows in sorted(splits.items(), reverse=True):
            if split_counts[day, code] != 2 or {row[0] for row in rows} != {"IN", "OUT"}:
                continue
            quantities = {direction: quantity for direction, _, quantity in rows}
            split_pairs.append({"day": day, "ticker": rows[0][1], "out_quantity": text(quantities["OUT"]),
                                "in_quantity": text(quantities["IN"])})
    return {
        "status": "READY" if complete else "INCOMPLETE",
        "transfer_pairs": transfers, "split_pairs": split_pairs,
        "counts": {"transfer_candidates": len(transfers), "unpaired_meritz": receipt_count - len(transfers),
                   "unpaired_toss": delivery_count - len(transfers), "split_candidates": len(split_pairs),
                   "unpaired_split_rows": sum(split_counts.values()) - 2 * len(split_pairs)},
    }

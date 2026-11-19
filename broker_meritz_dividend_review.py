"""Compare actual Meritz dividend evidence with existing cash ledger entries."""

from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal
import re
import sqlite3

from broker_meritz_history import _integer, _number, _transaction
from broker_history_projection import MERITZ_KINDS


REVIEW_LABELS = {
    "EXISTING_OVERLAP": "기존 기록과 날짜·잔고 차액 일치",
    "POSSIBLE_OVERLAP": "기존 기록 중복 가능",
    "SOURCE_ONLY": "증권사 원문만 확인",
    "UNCONFIRMED": "확인 보류",
    "LINK_CONFIRMED": "원거래 참조번호 일치",
    "LINK_UNVERIFIED": "원천징수 연결 미확인",
    "CANCELLED": "취소 기록 확인",
    "NO_LINK_OBSERVED": "연결된 원천징수 내역 미확인",
}
_TICKER = re.compile(r"[A-Z][A-Z0-9.-]{0,11}")
_DAY_NEAR = timedelta(days=2)
_USD_RP = {"112050", "112040"}


def _amount(value):
    """Retain exact source precision; invalid and absent are both unknown."""
    if value is None or value == "":
        return None
    try:
        amount = _number(value)
    except ValueError:
        return None
    if abs(amount) > Decimal("1000000000000") or amount.as_tuple().exponent < -18:
        return None
    return amount


def _text(value):
    if value is None:
        return None
    if value == 0:
        return "0"
    exact = format(value, "f")
    return exact.rstrip("0").rstrip(".") if "." in exact else exact


def _ticker(symbols, row):
    value = symbols.get(row.get("iscd"))
    return value if isinstance(value, str) and value != "CASH" and _TICKER.fullmatch(value) else None


def _kind(row):
    return MERITZ_KINDS.get((row["smcd"], row["smcd_name"]))


def _sequence(row):
    return _integer(row["tran_srno"])


def _prior_usd(row):
    value = row.get("crcd")
    if value not in (None, ""):
        return value == "USD"
    return (row.get("smcd") in _USD_RP
            and str(row.get("kor_isnm", "")).replace(" ", "").upper() in {"USDRP", "슈퍼365-USDRP"})


def _delta(rows, index, sequential):
    if not sequential or index == 0:
        return None
    prior, row = rows[index - 1], rows[index]
    if prior["cncl_yn"] != "N" or _sequence(prior) + 1 != _sequence(row):
        return None
    if prior.get("crcd") and row.get("crcd") and prior["crcd"] != row["crcd"]:
        return None
    before, after = (_amount(item.get("frcr_tfam_nwrm")) for item in (prior, row))
    if before is None or after is None:
        return None
    return after - before


def _legacy_matches(day, ticker, delta, ledger, *, eligible, nearby_source_count):
    if not eligible or not ticker:
        return "UNCONFIRMED"
    nearby = [(when, source, amount) for when, source, amount in ledger
              if abs(when - day) <= _DAY_NEAR and source in (None, ticker)]
    if not nearby:
        return "SOURCE_ONLY"
    if len(nearby) == 1 and nearby_source_count == 1 and delta is not None and delta > 0:
        when, source, amount = nearby[0]
        if when == day and source == ticker and amount == delta:
            return "EXISTING_OVERLAP"
    return "POSSIBLE_OVERLAP"


def _ledger_rows(con, days):
    if not days:
        return []
    bounds = ((min(days) - _DAY_NEAR).isoformat(), (max(days) + _DAY_NEAR).isoformat())
    result = []
    for day, ticker, action, quantity, memo in con.execute(
        "SELECT date,ticker,action,quantity,memo FROM trades "
        "WHERE leg_type='DIVIDEND' AND date BETWEEN ? AND ?",
        bounds,
    ):
        parts = memo.split(maxsplit=2) if isinstance(memo, str) else []
        source = parts[1] if (ticker, action) == ("CASH", "BUY") and len(parts) > 1 and parts[0] == "[배당]" else None
        if not source or source == "CASH" or not _TICKER.fullmatch(source):
            source = None
        result.append((date.fromisoformat(day), source, _amount(quantity)))
    return result


def _tax_fields_total(row):
    if row["io_cls_code"] != "2" or row["cncl_yn"] != "N":
        return None
    income, local = (_amount(row.get(col)) for col in ("intx", "rstx"))
    if income is None or local is None or min(income, local) < 0 or income + local <= 0:
        return None
    return income + local


def build_review(rows_by_day, symbols, con, *, through_day, missing_native_days=0):
    """Review pinned days, without attributing unsigned balance deltas to USD."""
    dated_days = {date.fromisoformat(day): rows for day, rows in rows_by_day.items()}
    ledger = _ledger_rows(con, dated_days)
    source_days = defaultdict(list)
    for day, rows in dated_days.items():
        for row in rows:
            _transaction(row, day, day)
            if _kind(row) == "DIVIDEND":
                source_days[_ticker(symbols, row)].append(day)

    dividends = []
    withholding = []
    for day, rows in sorted(dated_days.items(), reverse=True):
        serials = [_sequence(row) for row in rows]
        occurrences = Counter(serials)
        sequential = sorted(set(serials)) == serials
        cancelled = {
            (_kind(row), row["iscd"], _integer(row["rcpy_srno"]))
            for row in rows
            if row["cncl_yn"] == "Y"
        }
        day_dividends = {}
        for index, row in enumerate(rows):
            if _kind(row) != "DIVIDEND":
                continue
            ticker = _ticker(symbols, row)
            emitted_amount = _amount(row.get("frcr_tr_amt"))
            ref = _sequence(row)
            eligible = (row["cncl_yn"] == "N" and row["io_cls_code"] == "1"
                        and ref > 0 and occurrences[ref] == 1 and ticker is not None
                        and ("DIVIDEND", row["iscd"], ref) not in cancelled
                        and ("DIVIDEND", row["iscd"], 0) not in cancelled)
            delta = _delta(rows, index, sequential) if eligible else None
            confirmed_net = None
            if (delta is not None and emitted_amount is not None and 0 < delta <= emitted_amount
                    and row.get("crcd") == "USD" and _prior_usd(rows[index - 1])):
                confirmed_net = delta
            nearby_count = sum(abs(other - day) <= _DAY_NEAR for other in source_days[ticker])
            comparable_delta = delta if row.get("crcd") in (None, "", "USD") else None
            result = {
                "day": day.isoformat(), "ticker": ticker, "observed_foreign_amount": _text(emitted_amount),
                "foreign_balance_delta": _text(delta), "confirmed_net_usd": _text(confirmed_net),
                "ledger_match": _legacy_matches(day, ticker, comparable_delta, ledger, eligible=eligible,
                                                nearby_source_count=nearby_count),
                "withholding_match": "NO_LINK_OBSERVED",
            }
            dividends.append(result)
            if eligible:
                day_dividends[ref] = (row["iscd"], result)
        for row in rows:
            if _kind(row) != "TAX":
                continue
            ticker = _ticker(symbols, row)
            amount = _tax_fields_total(row)
            currency = "KRW" if amount is not None and row.get("crcd") == "KRW" else None
            ref = _integer(row["rcpy_srno"])
            linked = day_dividends.get(ref)
            status = "LINK_UNVERIFIED"
            serial = _sequence(row)
            if row["cncl_yn"] == "Y" or ("TAX", row["iscd"], serial) in cancelled:
                status = "CANCELLED"
            elif (linked and ticker and row["io_cls_code"] == "2" and serial > ref
                  and occurrences[serial] == 1 and row["iscd"] == linked[0]
                  and ("TAX", row["iscd"], 0) not in cancelled):
                status = "LINK_CONFIRMED"
                linked[1]["withholding_match"] = status
            withholding.append({
                "day": day.isoformat(), "ticker": ticker, "link_status": status,
                "reported_krw_tax": _text(amount) if currency == "KRW" else None,
                "reported_tax_fields_total": _text(amount), "tax_currency": currency,
            })
    return {
        "status": "READY", "read_only": True, "through_day": through_day,
        "counts": {
            "dividend": len(dividends), "withholding": len(withholding),
            "existing_overlap": sum(row["ledger_match"] == "EXISTING_OVERLAP" for row in dividends),
            "source_only": sum(row["ledger_match"] == "SOURCE_ONLY" for row in dividends),
            "confirmed_usd_net": sum(row["confirmed_net_usd"] is not None for row in dividends),
            "confirmed_tax_link": sum(row["link_status"] == "LINK_CONFIRMED" for row in withholding),
            "missing_native_days": missing_native_days,
        },
        "dividends": dividends, "withholding": withholding,
    }


def load_review():
    """Load a protected publication and the current ledger in a read-only snapshot."""
    from broker_meritz_native_history import load_native_days
    from decision_snapshot import active_connection
    from platform_api_core import readonly_snapshot

    try:
        rows, symbols, through, missing = load_native_days(event_kinds={"DIVIDEND", "TAX"})
        con = active_connection()
        if con is not None:
            return build_review(rows, symbols, con, through_day=through, missing_native_days=missing)
        with readonly_snapshot() as snapshot:
            return build_review(rows, symbols, snapshot.connection, through_day=through, missing_native_days=missing)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError, RuntimeError, sqlite3.Error):
        return {"status": "UNAVAILABLE", "read_only": True, "through_day": None,
                "counts": None, "dividends": [], "withholding": []}

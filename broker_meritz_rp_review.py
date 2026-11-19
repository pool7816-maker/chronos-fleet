"""Review USD RP cash movement and reported interest in verified daily API history."""

import re

from broker_history_projection import MERITZ_KINDS
from broker_meritz_history import _day, _integer, _transaction
from broker_meritz_settlement import number, text


RP_STATUS_LABELS = {
    "DEBIT_CONFIRMED": "USD 차감 확인",
    "CREDIT_CONFIRMED": "USD 환매 입금 확인",
    "PREDECESSOR_UNVERIFIED": "직전 USD 잔고 확인 필요",
    "AMOUNT_MISMATCH": "거래액과 차감액 대조 필요",
    "TRANSACTION_UNVERIFIED": "거래 근거 확인 필요",
    "CANCELLED": "취소 기록 확인",
    "REDEMPTION_UNVERIFIED": "환매 입금·원금·이자 확인 필요",
}
INTEREST_KIND_LABELS = {
    "RP_REDEMPTION": "USD RP 환매",
    "FOREIGN_DEPOSIT": "외화예탁금이용료",
    "DEPOSIT": "예탁금이용료",
}
INTEREST_STATUS_LABELS = {
    "CANCELLED": "취소 기록 확인",
    "AMOUNT_UNREPORTED": "보고 외화 이자 미확인",
    "CURRENCY_UNVERIFIED": "통화·실제 순입금 확인 필요",
    "NET_UNVERIFIED": "실제 순입금·세금 확인 필요",
}
_SIDES = {"112050": "BUY", "112040": "REDEEM"}
_USD_NAMES = {"USDRP", "슈퍼365-USDRP"}
_DEPOSIT_INTEREST = {"015170": "FOREIGN_DEPOSIT", "015110": "DEPOSIT"}


def _side(row):
    if MERITZ_KINDS.get((row["smcd"], row["smcd_name"])) == "RP":
        return _SIDES.get(row["smcd"])
    return None


def _usd(row):
    currency = row.get("crcd")
    if currency not in (None, ""):
        return currency == "USD"
    return (_side(row) is not None
            and str(row.get("kor_isnm", "")).replace(" ", "").upper() in _USD_NAMES)


def _reported_amount(raw):
    try:
        return number(raw, zero=True)
    except ValueError:
        return None


def _cash_movement(rows, serials, index, reported, *, ordered, cancellation, outbound):
    row = rows[index]
    if cancellation or row["io_cls_code"] != ("2" if outbound else "1") or not _usd(row) or not reported:
        return "TRANSACTION_UNVERIFIED", None
    if not ordered or index == 0 or serials[index - 1] + 1 != serials[index]:
        return "PREDECESSOR_UNVERIFIED", None
    previous = rows[index - 1]
    if previous["cncl_yn"] != "N" or not _usd(previous):
        return "PREDECESSOR_UNVERIFIED", None
    before = _reported_amount(previous.get("frcr_tfam_nwrm"))
    after = _reported_amount(row.get("frcr_tfam_nwrm"))
    if before is None or after is None:
        return "PREDECESSOR_UNVERIFIED", None
    delta = before - after if outbound else after - before
    if delta != reported:
        return "AMOUNT_MISMATCH", None
    return ("DEBIT_CONFIRMED" if outbound else "CREDIT_CONFIRMED"), text(reported)


def _interest_observation(day, row, kind):
    interest = _reported_amount(row.get("frcr_int_amt"))
    raw_currency = row.get("crcd")
    currency = raw_currency if isinstance(raw_currency, str) and re.fullmatch("[A-Z]{3}", raw_currency) else None
    if row["cncl_yn"] == "Y":
        status = "CANCELLED"
    elif interest is None:
        status = "AMOUNT_UNREPORTED"
    elif currency is None:
        status = "CURRENCY_UNVERIFIED"
    else:
        status = "NET_UNVERIFIED"
    return {"day": day, "kind": kind, "status": status, "reported_currency": currency,
            "reported_foreign_interest": None if interest is None else text(interest)}


def build_review(rows_by_day, *, through_day, missing_native_days):
    """Confirm exact cash changes separately from reported interest and principal."""
    observations = []
    interest_rows = []
    for day, rows in sorted(rows_by_day.items(), reverse=True):
        native_day = _day(day)
        for row in rows:
            _transaction(row, native_day, native_day)
        serials = [_integer(row["tran_srno"]) for row in rows]
        ordered = all(serials) and sorted(set(serials)) == serials
        # Cancellation descriptions can differ from the underlying trade description.
        cancellation = any(row["smcd"] in _SIDES and row["cncl_yn"] == "Y" for row in rows)
        for index, row in enumerate(rows):
            side = _side(row)
            if side is None:
                interest_kind = _DEPOSIT_INTEREST.get(row["smcd"])
                if interest_kind and MERITZ_KINDS.get((row["smcd"], row["smcd_name"])) == "INTEREST":
                    interest_rows.append(_interest_observation(day, row, interest_kind))
                continue
            amount = _reported_amount(row["frcr_tr_amt"])
            movement = None
            if row["cncl_yn"] == "Y":
                status = "CANCELLED"
            else:
                status, movement = _cash_movement(rows, serials, index, amount, ordered=ordered,
                                                  cancellation=cancellation, outbound=side == "BUY")
                if side == "REDEEM" and movement is None:
                    status = "REDEMPTION_UNVERIFIED"
            if side == "REDEEM":
                interest_rows.append(_interest_observation(day, row, "RP_REDEMPTION"))
            observations.append({"day": day, "side": side, "status": status,
                                 "reported_foreign_amount": None if amount is None else text(amount),
                                 "confirmed_debit_usd": movement if side == "BUY" else None,
                                 "confirmed_credit_usd": movement if side == "REDEEM" else None})

    purchases = sum(row["side"] == "BUY" for row in observations)
    confirmed = sum(row["status"] == "DEBIT_CONFIRMED" for row in observations)
    credits = sum(row["status"] == "CREDIT_CONFIRMED" for row in observations)
    return {"status": "READY", "read_only": True, "through_day": through_day,
            "counts": {"purchases": purchases, "confirmed_debits": confirmed,
                       "held_purchases": purchases - confirmed, "redemptions": len(observations) - purchases,
                       "confirmed_credits": credits, "missing_native_days": missing_native_days},
            "rows": observations, "interest_rows": interest_rows}


def load_review():
    """Replay only published, protection-checked source history."""
    from broker_meritz_native_history import load_native_days

    try:
        rows, _, through, missing = load_native_days(event_kinds={"RP", "INTEREST"})
        return build_review(rows, through_day=through, missing_native_days=missing)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError, RuntimeError):
        return {"status": "UNAVAILABLE", "read_only": True, "through_day": None,
                "counts": None, "rows": [], "interest_rows": []}

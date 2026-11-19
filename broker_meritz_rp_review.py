"""Review observed USD RP cash debits in verified, complete daily API history."""

from broker_history_projection import MERITZ_KINDS
from broker_meritz_history import _day, _integer, _transaction
from broker_meritz_settlement import number, text


RP_STATUS_LABELS = {
    "DEBIT_CONFIRMED": "USD 차감 확인",
    "PREDECESSOR_UNVERIFIED": "직전 USD 잔고 확인 필요",
    "AMOUNT_MISMATCH": "거래액과 차감액 대조 필요",
    "TRANSACTION_UNVERIFIED": "거래 근거 확인 필요",
    "CANCELLED": "취소 기록 확인",
    "REDEMPTION_UNVERIFIED": "환매 입금·원금·이자 확인 필요",
}
_SIDES = {"112050": "BUY", "112040": "REDEEM"}
_USD_NAMES = {"USDRP", "슈퍼365-USDRP"}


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


def _purchase(rows, serials, index, reported, *, ordered, cancellation):
    row = rows[index]
    if cancellation or row["io_cls_code"] != "2" or not _usd(row) or not reported:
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
    if before - after != reported:
        return "AMOUNT_MISMATCH", None
    return "DEBIT_CONFIRMED", text(reported)


def build_review(rows_by_day, *, through_day, missing_native_days):
    """Keep redemption observations separate from purchase cash debit proof."""
    observations = []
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
                continue
            amount = _reported_amount(row["frcr_tr_amt"])
            debit = None
            if row["cncl_yn"] == "Y":
                status = "CANCELLED"
            elif side == "BUY":
                status, debit = _purchase(rows, serials, index, amount,
                                          ordered=ordered, cancellation=cancellation)
            else:
                status = "REDEMPTION_UNVERIFIED"
            observations.append({"day": day, "side": side, "status": status,
                                 "reported_foreign_amount": None if amount is None else text(amount),
                                 "confirmed_debit_usd": debit})

    purchases = sum(row["side"] == "BUY" for row in observations)
    confirmed = sum(row["status"] == "DEBIT_CONFIRMED" for row in observations)
    return {"status": "READY", "read_only": True, "through_day": through_day,
            "counts": {"purchases": purchases, "confirmed_debits": confirmed,
                       "held_purchases": purchases - confirmed, "redemptions": len(observations) - purchases,
                       "missing_native_days": missing_native_days}, "rows": observations}


def load_review():
    """Replay only published, protection-checked source history."""
    from broker_meritz_native_history import load_native_days

    try:
        rows, _, through, missing = load_native_days(event_kinds={"RP"})
        return build_review(rows, through_day=through, missing_native_days=missing)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError, RuntimeError):
        return {"status": "UNAVAILABLE", "read_only": True, "through_day": None, "counts": None, "rows": []}

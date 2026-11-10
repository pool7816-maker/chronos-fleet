"""Review imported broker observations before any ledger synchronization."""

from collections import defaultdict
from decimal import Decimal
import json

from broker_rollforward_store import load_published
from broker_rollforward_views import load_fx_view, load_history_view


CONTRACT = "chronos.broker_ledger_sync_review.v1"
DETAIL_LIMIT = 250
KIND_LABELS = {
    "TRADE": "매매", "DIVIDEND": "배당", "EXTERNAL_CASH": "입출금", "FX": "환전",
    "RP": "RP", "TRANSFER": "증권 이체", "CORPORATE_ACTION": "기업행사",
    "INTEREST": "이자", "TAX": "세금", "FEE": "수수료", "OTHER": "기타",
}
STATE_LABELS = {
    "POSSIBLE_MATCH": "기존 원장과 가능한 일치", "AMBIGUOUS_MATCH": "중복·대응 확인",
    "NEEDS_EVIDENCE": "원장 반영 근거 필요", "CANCELLATION": "취소 검토",
    "UNVERIFIED": "원천 또는 기존 기록 미확인",
}
REASON_LABELS = {
    "IDENTITY": "영구 거래 식별과 기존 원장 중복 확인",
    "TRADE_SETTLEMENT": "실제 결제·수수료·현금 차감 확인",
    "BOOKING_FX": "원화 기장 기준 확인",
    "DIVIDEND_NET": "배당 통화와 순입금 확인",
    "CASH_BOUNDARY": "계좌 간 이체와 외부 자금 구분",
    "FX_PAIR": "원화·외화 두 행의 연결 근거 필요",
    "FX_SETTLEMENT": "환전의 실제 완료와 양쪽 현금 반영 확인",
    "RP_SEPARATE": "RP와 예수금 구분",
    "CANCELLATION_LINK": "원래 기록과 취소·정정의 관계 확인",
    "OTHER_EVIDENCE": "이 사건의 원장 반영 기준 확인",
    "LEDGER_ONLY": "증권사 원천과의 대응 미확인",
}
AMOUNT_LABELS = {
    "ORDER_AMOUNT": "주문 원천의 체결대금",
    "BROKER_REPORTED_NET": "증권사 보고 순액",
    "BROKER_REPORTED_AMOUNT": "증권사 관측액",
    "BROKER_FOREIGN_AMOUNT": "메리츠 외화 관측액",
    "BROKER_KRW_AMOUNT": "증권사 보고 원화액",
    "LEDGER_USD_RECEIPT": "원장 USD 순입금",
    "FX_CURRENCY_LEG": "환전 통화별 관측액",
}
_DIVIDEND_STATES = {
    "TOSS_NET_POSSIBLE_MATCH": "POSSIBLE_MATCH", "TOSS_NET_DIFFERENT": "NEEDS_EVIDENCE",
    "MERITZ_AMOUNT_REVIEW": "NEEDS_EVIDENCE", "BROKER_AMOUNT_UNVERIFIED": "NEEDS_EVIDENCE",
    "AMBIGUOUS_MATCH": "AMBIGUOUS_MATCH", "SOURCE_ONLY": "NEEDS_EVIDENCE",
    "LEDGER_ONLY": "UNVERIFIED", "CANCELLATION": "CANCELLATION", "UNVERIFIED": "UNVERIFIED",
}
_PROVIDERS = {"meritz", "toss", "ledger"}


def _empty(status, *, through=None, published_at=None):
    return {"contract": CONTRACT, "status": status, "through": through, "published_at": published_at,
            "financial_import_allowed": False, "automatic_write_eligible_count": 0,
            "groups": [], "items": [], "detail_truncated": False, "archive_order_count": 0}


def _item(kind, provider, day, state, reasons, *, ticker=None, quantity=None,
          amount=None, currency=None, amount_basis=None):
    if provider not in _PROVIDERS:
        provider, state = None, "UNVERIFIED"
    if state == "CANCELLATION":
        reasons = ["CANCELLATION_LINK", *reasons]
    return {"kind": kind, "provider": provider, "day": day, "ticker": ticker, "state": state,
            "quantity": quantity, "amount": amount, "currency": currency,
            "amount_basis": amount_basis if amount is not None else None, "reason_codes": reasons}


def _history_item(row):
    kind, provider = row["kind"], row["provider"]
    if kind in {"TRADE", "ORDER", "EXECUTION"}:
        kind = "TRADE"
        reasons = ["IDENTITY", "TRADE_SETTLEMENT", "BOOKING_FX"]
    elif kind in {"DEPOSIT", "WITHDRAWAL"}:
        kind = "EXTERNAL_CASH"
        reasons = ["IDENTITY", "CASH_BOUNDARY", "BOOKING_FX"]
    else:
        kind = kind if kind in KIND_LABELS else "OTHER"
        reasons = ["IDENTITY", "RP_SEPARATE" if kind == "RP" else "OTHER_EVIDENCE"]
    state = row["state"] if row["state"] in STATE_LABELS else "NEEDS_EVIDENCE"
    if row["net_amount"] is not None:
        amount, currency, basis = row["net_amount"], row["currency"], "BROKER_REPORTED_NET"
    elif row["amount"] is not None:
        amount, currency = row["amount"], row["currency"]
        basis = "ORDER_AMOUNT" if row["resource"] == "meritz.overseas_orders" else "BROKER_REPORTED_AMOUNT"
        if provider == "meritz" and currency is None:
            basis = "BROKER_FOREIGN_AMOUNT"
    else:
        amount, currency, basis = row["amount_krw"], "KRW", "BROKER_KRW_AMOUNT"
    return _item(kind, provider, row["source_day"], state, reasons, ticker=row["ticker"],
                 quantity=row["quantity"], amount=amount, currency=currency if amount is not None else None,
                 amount_basis=basis)


def _unfilled_order(row):
    return (row["resource"] == "meritz.overseas_orders" and row["cancellation"] is False
            and row["quantity"] is not None and Decimal(row["quantity"]).is_zero())


def _dividend_item(row):
    provider = row["provider"]
    amount = row["ledger_amount"] if provider == "ledger" else row["broker_amount"]
    basis = {"TOSS_REPORTED_NET": "BROKER_REPORTED_NET", "MERITZ_FOREIGN_AMOUNT": "BROKER_FOREIGN_AMOUNT",
             "LEDGER_USD_RECEIPT": "LEDGER_USD_RECEIPT"}.get(row["basis"])
    reasons = ["LEDGER_ONLY"] if provider == "ledger" else ["IDENTITY", "DIVIDEND_NET", "BOOKING_FX"]
    return _item("DIVIDEND", provider, row["day"], _DIVIDEND_STATES[row["status"]], reasons,
                 ticker=row["ticker"], amount=amount, currency=row["currency"], amount_basis=basis)


def _fx_item(row):
    provider = row["provider"]
    amount = row["amount_krw"] if row["currency"] == "KRW" else row["amount_fx"]
    state = "CANCELLATION" if row["state"] == "CANCELLATION_REVIEW" else "NEEDS_EVIDENCE"
    reasons = ["IDENTITY", "FX_PAIR" if provider == "toss" else "FX_SETTLEMENT"]
    return _item("FX", provider, row["day"], state, reasons,
                 amount=amount, currency=row["currency"], amount_basis="FX_CURRENCY_LEG")


def build_sync_review(history, fx):
    """Produce a bounded projection from the same protected source publication."""
    for view in (history, fx):
        if view["canonical_write"] is not False or view["financial_import_allowed"] is not False:
            raise ValueError("BROKER_SYNC_OBSERVATION_REQUIRED")
    through, published = history["to_date"], history["rollforward"]["collection_at"]
    if through != fx["to_date"] or published != fx["rollforward"]["collection_at"]:
        raise ValueError("BROKER_SYNC_PUBLICATION_MISMATCH")
    if any(view["rollforward"]["status"] != "CURRENT" for view in (history, fx)):
        return _empty("SOURCE_STALE", through=through, published_at=published)
    observations = history["source_rows"]
    # Dividends have their own ledger comparison. FX has its own source
    # projection. Archived Toss orders duplicate some transaction evidence.
    archived = sum(row["resource"] == "toss.closed_orders" for row in observations)
    items = [_history_item(row) for row in observations if row["resource"] != "toss.closed_orders"
             and row["kind"] not in {"DIVIDEND", "FX"} and not _unfilled_order(row)]
    items.extend(_dividend_item(row) for row in history["dividend_review"])
    items.extend(_fx_item(row) for row in fx["rows"])
    groups = defaultdict(lambda: {"count": 0, "possible_matches": 0, "confirmation_required": 0, "cancelled": 0})
    for item in items:
        counts = groups[(item["kind"], item["provider"])]
        counts["count"] += 1
        state = item["state"]
        bucket = ("possible_matches" if state == "POSSIBLE_MATCH" else
                  "cancelled" if state == "CANCELLATION" else "confirmation_required")
        counts[bucket] += 1
    summary = [{"kind": kind, "provider": provider, **counts}
               for (kind, provider), counts in sorted(groups.items(), key=lambda entry: (entry[0][0], entry[0][1] or ""))]
    items.sort(key=lambda item: item["day"] or "", reverse=True)
    return {**_empty("READY_FOR_REVIEW", through=through, published_at=published),
            "groups": summary, "items": items[:DETAIL_LIMIT], "detail_truncated": len(items) > DETAIL_LIMIT,
            "archive_order_count": archived}


def load_sync_review():
    """Read the current publication and one existing ledger review snapshot."""
    config, generation, current = load_published()
    if generation is None:
        return _empty("UNAVAILABLE")
    if not current:
        return _empty("SOURCE_STALE", through=generation["merged"]["to_day"],
                      published_at=generation["published_at"])
    return build_sync_review(load_history_view(config, generation, current),
                             load_fx_view(config, generation, current))


if __name__ == "__main__":
    try:
        result = load_sync_review()
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, AttributeError):
        print(json.dumps({"status": "FAILED", "reason": "BROKER_SYNC_REVIEW_UNAVAILABLE"}))
        raise SystemExit(1) from None
    print(json.dumps({key: value for key, value in result.items() if key != "items"}, sort_keys=True))

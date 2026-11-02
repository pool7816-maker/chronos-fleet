"""Candidate-only USD opening review. No ledger, checkpoint, file, clock or network IO."""
from datetime import timedelta
import re

from analyzers.execution_lineage import _is_xnys_session, latest_completed_xnys_session
from analyzers.usd_account_replay import prepare_opening
from research_observations import ResearchError, day, digest, encode, instant, keys, number

CONTRACT = "chronos.usd_account_startpoint_candidate.v1"
RESULT_CONTRACT = "chronos.usd_account_startpoint_review.v1"
CURRENCY = "USD"
PRICE_BASIS = "UNADJUSTED_CLOSE_WITH_EXPLICIT_ACTIONS"
HOLDING_STATES = {"UNCONFIRMED":"확인 전", "CASH_ONLY":"보유 종목 없음 확인", "ITEMIZED":"보유 종목 전부 입력"}
PENDING_STATES = {"UNCONFIRMED":"확인 전", "NONE":"미결제 금액 없음 확인", "ITEMIZED":"미결제 내역 전부 입력"}
SOURCE_KINDS = {"UNCONFIRMED":"근거 확인 전", "USER_DECLARED":"직접 확인한 잔고 선언", "DOCUMENT_HASH":"선택한 근거 파일과 연결"}
PENDING_KINDS = {"UNCONFIRMED":"유형 선택", "RECEIVABLE":"받을 금액", "PAYABLE":"지급할 금액"}
ISSUES = {"DATE":"기준일을 선택해 주세요.", "CASH":"결제된 현금 금액을 입력해 주세요.",
          "HOLDINGS":"보유 종목 유무와 전체 수량·기준일 종가를 확인해 주세요.",
          "PENDING":"미결제 유무와 전체 금액·결제일을 확인해 주세요.",
          "EVIDENCE":"근거 종류와 선택한 파일을 확인해 주세요.",
          "CONFIRMATIONS":"현금·종가·계좌 범위와 검토 내용을 직접 확인해 주세요."}
CONFIRMATIONS = ("settled_cash", "closing_values", "one_account_complete", "reviewed")


def _hash(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise ResearchError("STARTPOINT_SOURCE_HASH")
    return value


def review(candidate, reviewed_at):
    """Unknown is not zero. Complete confirmations enable valuation, never storage."""
    instant(reviewed_at)
    keys(candidate, ("contract", "scope", "currency", "price_basis", "as_of_date", "cash_usd", "holdings", "pending", "evidence", "confirmations"))
    if (candidate["contract"] != CONTRACT or candidate["scope"] != "ONE_USD_LONG_ONLY_ACCOUNT"
            or candidate["currency"] != CURRENCY or candidate["price_basis"] != PRICE_BASIS
            or len(encode(candidate)) > 200_000):
        raise ResearchError("STARTPOINT_SCOPE_OR_SIZE")
    holdings, pending, evidence, confirmations = (candidate[k] for k in ("holdings", "pending", "evidence", "confirmations"))
    keys(holdings, ("state", "items")); keys(pending, ("state", "items"))
    keys(evidence, ("kind", "document_sha256")); keys(confirmations, CONFIRMATIONS)
    for value, choices in ((holdings["state"], HOLDING_STATES), (pending["state"], PENDING_STATES), (evidence["kind"], SOURCE_KINDS)):
        if not isinstance(value, str) or value not in choices: raise ResearchError("STARTPOINT_CLASSIFICATION")
    if any(type(v) is not bool for v in confirmations.values()): raise ResearchError("STARTPOINT_CONFIRMATION_TYPE")
    if any(not isinstance(v["items"], list) or len(v["items"]) > 100 for v in (holdings, pending)):
        raise ResearchError("STARTPOINT_ITEM_LIMIT")
    if holdings["state"] != "ITEMIZED" and holdings["items"] or pending["state"] != "ITEMIZED" and pending["items"]:
        raise ResearchError("STARTPOINT_STATE_ITEMS_MISMATCH")
    issues = []
    if candidate["as_of_date"] is None: issues.append("DATE")
    else:
        anchor = day(candidate["as_of_date"])
        completed = day(latest_completed_xnys_session(reviewed_at)["latest_completed_session_date"])
        if not _is_xnys_session(anchor) or anchor > completed: raise ResearchError("STARTPOINT_COMPLETED_CLOSE_REQUIRED")
    if candidate["cash_usd"] is None: issues.append("CASH")
    else: number(candidate["cash_usd"], 0, 1e15)
    positions, prices, seen = {}, {}, set()
    if holdings["state"] == "UNCONFIRMED" or holdings["state"] == "ITEMIZED" and not holdings["items"]:
        issues.append("HOLDINGS")
    for item in holdings["items"]:
        keys(item, ("ticker", "quantity", "close_usd"))
        ticker = item["ticker"]
        if ticker in (None, "") or item["quantity"] is None or item["close_usd"] is None:
            issues.append("HOLDINGS"); continue
        if (not isinstance(ticker, str) or not re.fullmatch(r"[A-Z][A-Z0-9.-]{0,11}", ticker)
                or ticker in ("CASH", "CASH_EQUIV") or ticker in seen):
            raise ResearchError("STARTPOINT_TICKER_DUPLICATE_OR_INVALID")
        seen.add(ticker)
        positions[ticker] = number(item["quantity"], 1e-12, 1e12)
        prices[ticker] = number(item["close_usd"], 1e-12, 1e12)
    if pending["state"] == "UNCONFIRMED" or pending["state"] == "ITEMIZED" and not pending["items"]:
        issues.append("PENDING")
    prepared_pending, pending_ids = [], set()
    for item in pending["items"]:
        keys(item, ("id", "kind", "amount_usd", "settlement_date"))
        if item["kind"] == "UNCONFIRMED" or item["amount_usd"] is None or item["settlement_date"] is None:
            issues.append("PENDING"); continue
        if (not isinstance(item["id"], str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", item["id"])
                or item["id"] in pending_ids or item["kind"] not in ("RECEIVABLE", "PAYABLE")):
            raise ResearchError("STARTPOINT_PENDING_ID_OR_KIND")
        pending_ids.add(item["id"])
        number(item["amount_usd"], 1e-12, 1e15)
        due = day(item["settlement_date"])
        if not _is_xnys_session(due) or candidate["as_of_date"] is not None and due <= day(candidate["as_of_date"]):
            raise ResearchError("STARTPOINT_PENDING_SETTLEMENT")
        prepared_pending.append(dict(item))
    if evidence["kind"] == "UNCONFIRMED": issues.append("EVIDENCE")
    if evidence["kind"] == "DOCUMENT_HASH":
        if evidence["document_sha256"] is None: issues.append("EVIDENCE")
        else: _hash(evidence["document_sha256"])
    elif evidence["document_sha256"] is not None:
        raise ResearchError("STARTPOINT_DOCUMENT_KIND_MISMATCH")
    if not all(confirmations.values()): issues.append("CONFIRMATIONS")
    issues = sorted(set(issues), key=list(ISSUES).index)
    payload = {"contract":RESULT_CONTRACT, "state":"NEEDS_INPUT_OR_CONFIRMATION" if issues else "REVIEWED_DECLARED_STARTPOINT",
        "input_sha256":digest(candidate), "reviewed_at":reviewed_at, "as_of_date":candidate["as_of_date"],
        "scope":candidate["scope"], "currency":CURRENCY, "price_basis":PRICE_BASIS,
        "issues":[{"code":code,"label":ISSUES[code]} for code in issues],
        "evidence":dict(evidence), "initial":None, "opening_valuation":None, "earliest_next_session":None,
        "historical_initial_capital_reconstructed":False, "historical_public_availability_certified":False,
        "source_authenticity_certified":False, "account_return_certified":False, "tax_cost_basis_changed":False,
        "operating_checkpoint_written":False, "performance_tracking_started":False,
        "db_writes":False, "production_connected":False, "external_network_used":False}
    if not issues:
        declaration_sha = digest({"candidate":candidate,"reviewed_at":reviewed_at})
        initial = {"date":candidate["as_of_date"], "cash_usd":candidate["cash_usd"], "positions":positions,
                   "prices":prices, "pending":[{**p,"source_sha256":declaration_sha} for p in prepared_pending],
                   "source_sha256":declaration_sha}
        prepared = prepare_opening(initial)
        following = day(initial["date"]) + timedelta(days=1)
        while not _is_xnys_session(following): following += timedelta(days=1)
        payload.update(initial=prepared["initial"], opening_valuation=prepared["valuation"], earliest_next_session=following.isoformat())
    return {"payload":payload, "sha256":digest(payload)}

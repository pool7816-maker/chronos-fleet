"""Pure USD book replay from explicit normalized facts, never a broker certificate.

Unadjusted prices plus explicit actions; external flows are placed AFTER trading
and valuation at day end. No ledger adapter, inferred starting balances, source
downloads, policy decisions, FX estimates, price filling or operational writes.
"""
from copy import deepcopy
from datetime import timedelta
import math
import re

from research_observations import ResearchError, day, digest, encode, keys, number
from analyzers.execution_lineage import _is_xnys_session

CONTRACT = "chronos.usd_account_replay.v1"
MAX_BYTES, MAX_SESSIONS, MAX_EVENTS = 8_000_000, 3660, 50_000
EPS = 1e-8


def _ref(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise ResearchError("USD_SOURCE_HASH_REQUIRED")


def _ticker(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Z][A-Z0-9.-]{0,11}", value) or value == "CASH":
        raise ResearchError("USD_TICKER")
    return value


def _id(value, seen):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", value) or value in seen:
        raise ResearchError("USD_EVENT_ID_DUPLICATE_OR_INVALID")
    seen.add(value)


def _prices(value):
    if not isinstance(value, dict) or len(value) > 100:
        raise ResearchError("USD_PRICE_SHAPE")
    return {_ticker(t): number(p, 1e-12, 1e12) for t, p in value.items()}


def _nav(cash, positions, prices, pending):
    if any(q > 0 and t not in prices for t, q in positions.items()):
        raise ResearchError("USD_HELD_PRICE_MISSING")
    assets = math.fsum(q * prices[t] for t, q in positions.items() if q > 0)
    receivable = math.fsum(p["amount_usd"] for p in pending if p["kind"] == "RECEIVABLE")
    payable = math.fsum(p["amount_usd"] for p in pending if p["kind"] == "PAYABLE")
    nav = math.fsum([cash, assets, receivable, -payable])
    number(nav, 0, 1e18)
    return {"nav_usd": nav, "cash_usd": cash, "assets_usd": assets,
            "receivable_usd": receivable, "payable_usd": payable,
            "available_cash_usd": max(0., cash - payable)}


def _cash_check(cash, pending):
    payable = math.fsum(p["amount_usd"] for p in pending if p["kind"] == "PAYABLE")
    if not math.isfinite(cash) or cash < -EPS or cash - payable < -EPS:
        raise ResearchError("USD_SETTLED_CASH_OR_RESERVED_PAYABLE_SHORTFALL")
    return max(0., cash)


def _settle(cash, pending, on):
    remaining = []
    for p in pending:
        if p["settlement_date"] <= on:
            cash += p["amount_usd"] * (1 if p["kind"] == "RECEIVABLE" else -1)
        else:
            remaining.append(p)
    return _cash_check(cash, remaining), remaining


def _due(value, earliest):
    result = day(value)
    if result < day(earliest) or not _is_xnys_session(result):
        raise ResearchError("USD_EXPLICIT_SETTLEMENT_DATE")
    return value


def prepare_opening(initial):
    """Validate a declared closing balance without inventing a future session."""
    if len(encode(initial)) > MAX_BYTES:
        raise ResearchError("USD_REPLAY_SIZE")
    keys(initial, ("date", "cash_usd", "positions", "prices", "pending", "source_sha256"))
    _ref(initial["source_sha256"])
    opening_day = day(initial["date"])
    if not _is_xnys_session(opening_day):
        raise ResearchError("USD_OPENING_SESSION")
    if not isinstance(initial["positions"], dict) or len(initial["positions"]) > 100:
        raise ResearchError("USD_POSITION_SHAPE")
    positions = {_ticker(t): number(q, 0, 1e12) for t, q in initial["positions"].items()}
    cash, seen, pending = number(initial["cash_usd"], 0, 1e15), set(), []
    if not isinstance(initial["pending"], list) or len(initial["pending"]) > MAX_EVENTS:
        raise ResearchError("USD_PENDING_SHAPE")
    for p in initial["pending"]:
        keys(p, ("id", "kind", "amount_usd", "settlement_date", "source_sha256"))
        _id(p["id"], seen)
        _ref(p["source_sha256"])
        if p["kind"] not in ("RECEIVABLE", "PAYABLE") or day(p["settlement_date"]) <= opening_day:
            raise ResearchError("USD_OPENING_PENDING")
        _due(p["settlement_date"], initial["date"])
        number(p["amount_usd"], 1e-12, 1e15)
        pending.append(deepcopy(p))
    cash = _cash_check(cash, pending)
    prices = _prices(initial["prices"])
    opening = _nav(cash, positions, prices, pending)
    if opening["nav_usd"] <= EPS:
        raise ResearchError("USD_POSITIVE_OPENING_NAV_REQUIRED")
    return {"initial": {"date":initial["date"], "cash_usd":cash, "positions":positions,
                        "prices":prices, "pending":pending, "source_sha256":initial["source_sha256"]},
            "valuation":opening}


def replay(spec):
    """Daily NAV/net P&L and EOD-flow-assumption linked return, declared facts only.

    Initial holdings and pending items are explicit closing balances. No FIFO,
    realized/unrealized attribution, IRR, KRW return or QQQ equivalence is claimed.
    """
    keys(spec, ("contract", "currency", "price_basis", "flow_timing", "initial", "sessions"))
    if (spec["contract"] != CONTRACT or spec["currency"] != "USD"
            or spec["price_basis"] != "UNADJUSTED_CLOSE_WITH_EXPLICIT_ACTIONS"
            or spec["flow_timing"] != "END_OF_DAY_AFTER_INTERNAL_EVENTS"):
        raise ResearchError("USD_REPLAY_ASSUMPTIONS")
    try:
        input_size = len(encode(spec))
    except (ValueError, TypeError):
        raise ResearchError("USD_REPLAY_NONFINITE_OR_TYPE") from None
    if input_size > MAX_BYTES:
        raise ResearchError("USD_REPLAY_SIZE")
    initial, sessions = spec["initial"], spec["sessions"]
    prepared = prepare_opening(initial)
    opening_day = day(initial["date"])
    cash, positions, pending = (prepared["initial"][k] for k in ("cash_usd", "positions", "pending"))
    seen, opening = {p["id"] for p in pending}, prepared["valuation"]
    if not isinstance(sessions, list) or not 1 <= len(sessions) <= MAX_SESSIONS:
        raise ResearchError("USD_SESSION_LIMIT")
    previous_date, previous_nav = opening_day, opening["nav_usd"]
    index, peak, mdd, total_flow = 100., 100., 0., 0.
    totals = {k: 0. for k in ("trade_fees_usd", "gross_distributions_usd", "withholding_usd", "other_fees_usd", "other_taxes_usd")}
    rows, event_count = [], len(pending)
    for frame in sessions:
        keys(frame, ("date", "prices", "price_source_sha256", "events"))
        on = day(frame["date"])
        expected = previous_date + timedelta(days=1)
        while not _is_xnys_session(expected):
            expected += timedelta(days=1)
        if on != expected:
            raise ResearchError("USD_SESSION_GAP_OR_ORDER")
        _ref(frame["price_source_sha256"])
        prices = _prices(frame["prices"])
        if not isinstance(frame["events"], list):
            raise ResearchError("USD_EVENTS_SHAPE")
        event_count += len(frame["events"])
        if event_count > MAX_EVENTS:
            raise ResearchError("USD_EVENT_LIMIT")
        cash, pending = _settle(cash, pending, frame["date"])
        flows = []
        for event in frame["events"]:
            keys(event, ("id", "kind", "source_sha256"), ("ticker", "quantity", "price_usd", "fee_usd", "settlement_date", "gross_usd", "withholding_usd", "pay_date", "ratio", "amount_usd"))
            _id(event["id"], seen)
            _ref(event["source_sha256"])
            kind = event["kind"]
            common = {"id", "kind", "source_sha256"}
            shape = {"BUY": {"ticker", "quantity", "price_usd", "fee_usd", "settlement_date"},
                     "SELL": {"ticker", "quantity", "price_usd", "fee_usd", "settlement_date"},
                     "DIVIDEND": {"ticker", "gross_usd", "withholding_usd", "pay_date"},
                     "SPLIT": {"ticker", "ratio"}, "FEE": {"amount_usd"}, "TAX": {"amount_usd"},
                     "DEPOSIT": {"amount_usd"}, "WITHDRAWAL": {"amount_usd"}}
            if not isinstance(kind, str) or kind not in shape or set(event) != common | shape[kind]:
                raise ResearchError("USD_UNSUPPORTED_OR_AMBIGUOUS_EVENT")
            if kind in ("DEPOSIT", "WITHDRAWAL"):
                number(event["amount_usd"], 1e-12, 1e15)
                flows.append(event)
                continue
            if kind in ("BUY", "SELL"):
                t = _ticker(event["ticker"])
                q, p, fee = number(event["quantity"], 1e-12, 1e12), number(event["price_usd"], 1e-12, 1e12), number(event["fee_usd"], 0, 1e15)
                gross = number(q * p, 1e-12, 1e15)
                due = _due(event["settlement_date"], frame["date"])
                old = positions.get(t, 0.)
                if kind == "SELL" and (q > old or fee > gross):
                    raise ResearchError("USD_SELL_HOLDINGS_OR_NET_PROCEEDS")
                positions[t] = number(old + q if kind == "BUY" else old - q, 0, 1e12)
                amount = gross + fee if kind == "BUY" else gross - fee
                pending.append({"id": event["id"], "kind": "PAYABLE" if kind == "BUY" else "RECEIVABLE",
                                "amount_usd": amount, "settlement_date": due})
                totals["trade_fees_usd"] += fee
            elif kind == "DIVIDEND":
                _ticker(event["ticker"])
                gross, tax = number(event["gross_usd"], 0, 1e15), number(event["withholding_usd"], 0, 1e15)
                if tax > gross:
                    raise ResearchError("USD_DIVIDEND_WITHHOLDING")
                due = _due(event["pay_date"], frame["date"])
                pending.append({"id": event["id"], "kind": "RECEIVABLE", "amount_usd": gross-tax, "settlement_date": due})
                totals["gross_distributions_usd"] += gross
                totals["withholding_usd"] += tax
            elif kind == "SPLIT":
                t, ratio = _ticker(event["ticker"]), number(event["ratio"], 1e-8, 1e8)
                positions[t] = number(positions.get(t, 0.) * ratio, 0, 1e12)
            else:
                amount = number(event["amount_usd"], 0, 1e15)
                cash -= amount
                totals["other_fees_usd" if kind == "FEE" else "other_taxes_usd"] += amount
            cash, pending = _settle(cash, pending, frame["date"])
        before_flow = _nav(cash, positions, prices, pending)
        if previous_nav <= EPS:
            raise ResearchError("USD_ZERO_NAV_RESTART_UNSUPPORTED")
        daily_return = before_flow["nav_usd"] / previous_nav - 1
        number(daily_return, -1, 1e12)
        external = 0.
        for flow in flows:
            amount = flow["amount_usd"] * (1 if flow["kind"] == "DEPOSIT" else -1)
            cash = _cash_check(cash + amount, pending)
            external += amount
        closing = _nav(cash, positions, prices, pending)
        index = number(index * (1 + daily_return), 0, 1e18)
        peak = max(peak, index)
        mdd = min(mdd, index/peak - 1)
        total_flow += external
        rows.append({"date": frame["date"], **closing, "nav_before_external_flow_usd": before_flow["nav_usd"],
                     "external_flow_usd": external, "daily_return_decimal": daily_return,
                     "linked_index_base_100": index, "positions": dict(sorted(positions.items()))})
        previous_date, previous_nav = on, closing["nav_usd"]
    payload = {"contract": CONTRACT, "state": "CALCULATED_DECLARED_INPUTS", "input_sha256": digest(spec),
               "scope": "USD_NORMALIZED_BOOK_EOD_FLOW_ASSUMPTION_NOT_CERTIFIED_ACCOUNT_RETURN",
               "opening": {"date": initial["date"], **opening}, "rows": rows,
               "ending_pending": deepcopy(pending), "external_flow_total_usd": total_flow,
               "net_investment_pnl_usd": previous_nav - opening["nav_usd"] - total_flow,
               "linked_return_pct": index - 100, "mdd_pct": mdd * 100, "costs_and_distributions": totals,
               "account_return_certified": False, "source_authenticity_verified": False,
               "execution_authority": False, "db_writes": False, "external_network_used": False,
               "limitations": ["명시한 초기 잔고·사건·비조정 가격의 계산이며 실제 원장의 완전성 인증은 아닙니다.",
                               "내부 사건 뒤 일말 외부 흐름을 배치합니다. 일말 입금은 당일 매수 재원이 아니며 장중 정밀 TWR이 아닙니다.",
                               "배당 사건은 수급권 발생일에 순액 미수금을 인식하고 명시 지급일에 현금으로 옮깁니다.",
                               "분할은 분수 수량을 유지합니다. 단주 현금정산·현물 입출고·환전·공매도·신용은 미지원입니다.",
                               "금액가중 수익률·KRW·FIFO 실현/미실현 기여·동일 조건 QQQ 비교는 미구현입니다."]}
    return {"payload": payload, "sha256": digest(payload)}

"""Pure verification of API-reported Meritz USD cash settlement.

Broker transaction dates and currency codes do not by themselves certify a
settlement. The proof binds exact cash rows, their before/after balances and
every USD RP row in the closed day. Separate statements are not required for
the protected API-reported cash-settlement path.
No credentials, collection, database access or inferred FX rates live here.
"""
from datetime import date
from datetime import datetime, timezone
from decimal import Decimal
import re
import uuid

from broker_collection_sources import MAX_PARTITION_ATTEMPTS
from platform_api_core import digest

CONTRACT = "chronos.meritz_settlement_review.v1"
STATEMENT_BASIS = "OWNER_REVIEWED_BROKER_STATEMENT"
RP_BASIS = "EXCLUDED_INTERNAL_SWEEP"
API_BASIS = "BROKER_REPORTED_CASH_SETTLEMENT"
COMMANDS = frozenset({"BROKER_MERITZ_TRADE_IMPORT", "BROKER_MERITZ_TRADE_REVISE", "BROKER_MERITZ_TRADE_VOID"})
# Several catch-up or retry runs can be committed on the same day.
MAX_SOURCE_RUNS = 64
# Each retained run contributes at most one window per resource. A split
# window cannot contain more completed segments than partition attempts.
MAX_SOURCE_PARTS = 1 + MAX_SOURCE_RUNS * MAX_PARTITION_ATTEMPTS
_RP = {"112050", "112040"}
_CASH = {"BUY": {"255060", "255070"}, "SELL": {"255030", "255040"}}


def _require(condition, code):
    if not condition:
        raise ValueError("MERITZ_SETTLEMENT_" + code)


def pin(value):
    _require(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value), "PIN")
    return value


def identifier(value):
    try:
        _require(isinstance(value, str) and str(uuid.UUID(value)) == value, "ID")
    except (ValueError, AttributeError):
        raise ValueError("MERITZ_SETTLEMENT_ID") from None
    return value


def day(value, *, compact=False):
    _require(isinstance(value, str) and re.fullmatch(r"[0-9]{8}" if compact else r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value), "DAY")
    if compact:
        value = f"{value[:4]}-{value[4:6]}-{value[6:]}"
    return date.fromisoformat(value).isoformat()


def number(value, *, zero=False):
    _require(type(value) in (str, int) and re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,12})?", str(value)), "NUMBER")
    parsed = Decimal(str(value))
    _require(0 <= parsed <= Decimal("1000000000") and (zero or parsed > 0), "NUMBER")
    return parsed


def text(value):
    result = format(value, "f")
    return result.rstrip("0").rstrip(".") if "." in result else result


def verify(bundle, *, today):
    """Return source facts only after a whole reviewed settlement balances.

`transactions` is the complete statement-day list, not an amount-matched
selection. Identical rows remain distinct and an ambiguous selected row fails.
The explicit owner review certifies the broker statement's USD/date meaning;
this function certifies its binding and arithmetic, not document authenticity.
"""
    _require(type(bundle) is dict and bundle.get("contract") == CONTRACT, "CONTRACT")
    account = identifier(bundle.get("account_uuid"))
    account_pin = pin(bundle.get("account_scope_sha256"))
    review = bundle["review"]
    _require(type(review) is dict and review.get("basis") in (STATEMENT_BASIS, API_BASIS)
             and review.get("currency") == "USD" and review.get("confirmed") is True
             and review.get("closed_day_complete") is True, "REVIEW_REQUIRED")
    api_basis = review["basis"] == API_BASIS
    if api_basis:
        rebuilt = api_bundle(bundle["api_history"], account_uuid=account,
                             account_scope_sha256=account_pin, source_manifest_sha256=bundle["api_manifest_sha256"],
                             order_day=day(bundle["order"]["oder_date"], compact=True), order_no=bundle["order"]["oder_no"],
                             symbols={bundle["source_symbol"]: bundle["ticker"]})
        _require(digest(bundle) == digest(rebuilt), "API_BINDING")
    statement = None if api_basis else pin(review.get("statement_sha256"))
    operation = review.get("operation")
    _require(operation in COMMANDS, "OPERATION")
    order, fills, transactions = bundle["order"], bundle["fills"], bundle["transactions"]
    _require(type(order) is dict and type(fills) is list and 1 <= len(fills) <= 1000
             and type(transactions) is list and 1 <= len(transactions) <= 5000, "ROWS")
    _require(order.get("crcd") == "USD" and order.get("seln_byov_clcd") in ("1", "2"), "CURRENCY_ACTION")
    action = {"1": "SELL", "2": "BUY"}[order["seln_byov_clcd"]]
    order_day = day(order.get("oder_date"), compact=True)
    order_no = number(order.get("oder_no"))
    _require(order_no == int(order_no), "ORDER_ID")
    ticker = bundle.get("ticker")
    _require(isinstance(ticker, str) and re.fullmatch(r"[A-Z][A-Z0-9.-]{0,11}", ticker)
             and ticker != "CASH" and bundle.get("source_symbol") == order.get("iscd")
             and review.get("symbol_confirmed") is True, "SYMBOL")
    trade_day, settlement_day = day(review.get("trade_day")), day(review.get("settlement_day"))
    _require(order_day <= trade_day <= settlement_day < day(today), "CLOSED_DAY")
    root_day = day(review.get("root_order_day"))
    root_no = number(review.get("root_order_no"))
    _require(root_no == int(root_no) and root_day <= order_day, "ROOT")
    original = number(order.get("orgl_oder_no"), zero=True)
    _require((root_day == order_day and root_no == order_no and original == 0)
             or (api_basis and root_day == order_day and original > 0), "REVISION_CHAIN")
    if operation == "BROKER_MERITZ_TRADE_IMPORT":
        _require(api_basis or (original == 0 and order.get("oder_rctf_cncl_cls_code") == "0"), "REVISION_CHAIN")
    quantity, gross = number(order["cntg_dqty"]), number(order["cntg_camt"])
    price = number(order["cntg_crnc_prc"])
    _require(abs(quantity * price - gross) <= Decimal("0.0001") + quantity * Decimal("0.000000005"), "GROSS")
    seen, fill_qty, fill_gross = set(), Decimal(0), Decimal(0)
    for fill in fills:
        _require(type(fill) is dict and all(fill.get(key) == order.get(key) for key in
                 ("oder_date", "oder_no", "iscd", "crcd", "seln_byov_clcd")), "FILL_BINDING")
        ident = number(fill.get("cntg_no"))
        _require(ident == int(ident) and ident not in seen, "FILL_ID")
        seen.add(ident)
        fill_qty += number(fill.get("cntg_dqty"))
        fill_gross += number(fill.get("cntg_camt"))
    _require(fill_qty == quantity and abs(fill_gross - gross) <= Decimal("0.0001"), "FILL_TOTAL")
    selected_pin = pin(review.get("cash_row_sha256"))
    selected = [row for row in transactions if digest(row) == selected_pin]
    _require(len(selected) == 1, "CASH_ROW_AMBIGUOUS")
    cash = selected[0]
    _require(cash.get("smcd") in _CASH[action] and day(cash.get("tr_date"), compact=True) == settlement_day
             and cash.get("iscd") == order.get("iscd"), "CASH_BINDING")
    void = operation == "BROKER_MERITZ_TRADE_VOID"
    _require(cash.get("cncl_yn") == ("Y" if void else "N"), "CASH_CANCELLATION")
    fees = number(review.get("fees_usd"), zero=True)
    net = number(review.get("net_cash_usd"))
    _require(abs(number(cash.get("frcr_tr_amt")) - gross) <= Decimal("0.001")
             and (api_basis or number(cash.get("if_fee_excl_amt")) == net)
             and net == (gross + fees if action == "BUY" else gross - fees), "CASH_AMOUNT")
    before = number(review.get("cash_before_usd"), zero=True)
    after = number(cash.get("frcr_tfam_nwrm"), zero=True)
    change = net * (-1 if action == "BUY" else 1) * (-1 if void else 1)
    _require(after - before == change, "CASH_BALANCE")
    rp_rows = [row for row in transactions if row.get("smcd") in _RP]
    rp_pins = sorted(digest(row) for row in rp_rows)
    _require(all(day(row.get("tr_date"), compact=True) == settlement_day and row.get("cncl_yn") == "N"
                 for row in rp_rows) and review.get("rp_basis") == RP_BASIS
             and review.get("rp_row_sha256s") == rp_pins, "RP_REVIEW")
    # RP principal transfers stay out of portfolio external flows. They must
    # never create a second debit in addition to this settled trade cash leg.
    return {"account_uuid": account, "account_scope_sha256": account_pin,
            "event_key": f"{root_day}:{int(root_no)}", "operation": operation,
            "order_day": order_day, "order_no": int(order_no), "ticker": ticker, "action": action,
            "trade_day": trade_day, "settlement_day": settlement_day, "currency": "USD",
            "quantity": text(quantity), "price": text(price), "gross_usd": text(gross),
            "fees_usd": text(fees), "net_cash_usd": text(net), "cash_row_sha256": selected_pin,
            "statement_sha256": statement, "rp_row_sha256s": rp_pins,
            "settlement_basis": review["basis"],
            "krw_basis": "UNVERIFIED", "amount_krw": None,
            "fill_ids": sorted(int(value) for value in seen)}


def api_bundle(history, *, account_uuid, account_scope_sha256, source_manifest_sha256,
               order_day, order_no, symbols):
    """Derive settlement from a unique executed USD order and actual cash debit.

The transaction's foreign balance must change by the filled USD amount, from
an adjacent independently USD-bound row. `if_fee_excl_amt` is deliberately not
used as USD: the live source reports a different unit there. RP principal is
kept as internal movement. Neither an order nor estimated cash is settlement.
The caller binds these raw pages to the authenticated protected source store.
"""
    from broker_trade_candidates import _source_resource
    from broker_meritz_history import _order, _transaction
    from broker_collection_plan import KST
    combined = history.get("contract") == "chronos.meritz_settlement_sources.v1"
    _require(type(history) is dict and (combined or history.get("contract") == "chronos.broker_meritz_history.v1")
             and history.get("provider") == "meritz" and history.get("summary", {}).get("status") == "COMPLETE", "API_SOURCE")
    start, end = (date.fromisoformat(history["scope"][key]) for key in ("from_date", "to_date"))
    resources, observed_days, coverage = {}, {}, {}
    for name in ("orders", "details", "transactions"):
        parts = history["resources"][name] if combined else [
            {"from_day": start.isoformat(), "to_day": end.isoformat(), "resource": history["resources"][name]}]
        if name == "details":
            parts = [part for part in parts if part["from_day"] <= order_day <= part["to_day"]]
        _require(type(parts) is list and (0 if name == "details" else 1) <= len(parts) <= MAX_SOURCE_PARTS,
                 "API_SOURCE")
        days, read_days = {}, {}
        for part in parts:
            lo, hi = date.fromisoformat(part["from_day"]), date.fromisoformat(part["to_day"])
            _require(start <= lo <= hi <= end and (hi-lo).days <= 32, "API_SCOPE")
            rows, issues = _source_resource(part["resource"], datetime.now(timezone.utc))
            _require(not issues and len(rows) <= 5000, "API_SOURCE")
            selected_days = {date.fromordinal(ordinal).isoformat(): [] for ordinal in range(lo.toordinal(), hi.toordinal()+1)}
            for row in rows:
                (_transaction if name == "transactions" else _order)(row, lo, hi)
                selected_days[day(row["tr_date" if name == "transactions" else "oder_date"], compact=True)].append(row)
            days.update(selected_days)  # later complete windows replace the whole day, including zero rows
            pages = part["resource"]["raw_pages"]
            if pages:
                earliest = min(datetime.fromisoformat(page["read_at"].replace("Z", "+00:00")).astimezone(KST).date()
                               for page in pages)
                read_days.update({key: earliest for key in selected_days})
        resources[name] = [row for key in sorted(days) for row in days[key]]
        observed_days[name] = read_days
        coverage[name] = set(days)
    orders, txs = resources["orders"], resources["transactions"]
    selected = [row for row in orders if day(row["oder_date"], compact=True) == order_day
                and number(row["oder_no"]) == number(order_no)]
    _require(len(selected) == 1, "ORDER_ID")
    order = selected[0]
    _require(order["crcd"] == "USD" and order["seln_byov_clcd"] in ("1", "2"), "CURRENCY_ACTION")
    action = {"1": "SELL", "2": "BUY"}[order["seln_byov_clcd"]]
    root, chain = order, set()
    while number(root["orgl_oder_no"], zero=True) > 0:
        _require(root["oder_rctf_cncl_cls_code"] == "1" and len(chain) < 8
                 and root["oder_no"] not in chain, "REVISION_CHAIN")
        chain.add(root["oder_no"])
        parents = [row for row in orders if row["oder_date"] == order["oder_date"]
                   and number(row["oder_no"]) == number(root["orgl_oder_no"])]
        _require(len(parents) == 1, "REVISION_CHAIN")
        root = parents[0]
        _require(all(root[key] == order[key] for key in ("iscd", "crcd", "seln_byov_clcd"))
                 and number(root["cntg_dqty"], zero=True) == 0 and number(root["cntg_camt"], zero=True) == 0, "PARTIAL_PARENT_FILL")
    _require(root["oder_rctf_cncl_cls_code"] == "0", "REVISION_CHAIN")
    qty, gross = number(order["cntg_dqty"]), number(order["cntg_camt"])
    candidates = [(index, row) for index, row in enumerate(txs) if row.get("smcd") in _CASH[action]
                  and row.get("iscd") == order["iscd"] and number(row["frcr_tr_amt"], zero=True) == gross
                  and 0 <= (date.fromisoformat(day(row["tr_date"], compact=True))-date.fromisoformat(order_day)).days <= 32
                  and (row.get("if_tr_qty") in (None, "") or number(row["if_tr_qty"], zero=True) in (0, qty))]
    _require(len(candidates) == 1, "CASH_ROW_AMBIGUOUS")
    index, cash = candidates[0]
    _require(index > 0 and all(txs[i]["tr_date"] <= txs[i+1]["tr_date"] for i in range(len(txs)-1)), "API_BALANCE_ORDER")
    # A common amount cannot identify an order when another same-symbol order
    # can consume the same cash observation.
    competing = [row for row in orders if row["crcd"] == "USD" and row["iscd"] == order["iscd"]
                 and row["seln_byov_clcd"] == order["seln_byov_clcd"]
                 and number(row["cntg_camt"], zero=True) == gross and number(row["cntg_dqty"], zero=True) == qty
                 and 0 <= (date.fromisoformat(day(cash["tr_date"], compact=True))
                           -date.fromisoformat(day(row["oder_date"], compact=True))).days <= 32]
    _require(len(competing) == 1, "API_AMBIGUOUS_ORDER")
    previous = txs[index - 1]
    prior_usd = (previous.get("smcd") in _RP
                 and previous.get("kor_isnm", "").replace(" ", "").upper() in {"USDRP", "슈퍼365-USDRP"})
    if not prior_usd:
        prior_usd = any(row["crcd"] == "USD" and row["iscd"] == previous.get("iscd")
                        and number(row["cntg_camt"], zero=True) == number(previous["frcr_tr_amt"], zero=True)
                        for row in orders) and previous.get("smcd") in _CASH["BUY"] | _CASH["SELL"]
    _require(prior_usd and previous.get("cncl_yn") == "N", "API_PREVIOUS_CURRENCY")
    before = number(previous["frcr_tfam_nwrm"], zero=True)
    after = number(cash["frcr_tfam_nwrm"], zero=True)
    void = cash.get("cncl_yn") == "Y"
    net = (before - after) * (1 if action == "BUY" else -1) * (-1 if void else 1)
    expected_io = "2" if (action == "BUY") != void else "1"
    costs = net-gross if action == 'BUY' else gross-net
    reported = [number(cash.get(key), zero=True) for key in
                ("deal_fee", "fee", "ovsc_deal_fee", "intx", "rstx", "srtx", "trtx")]
    _require(net > 0 and costs >= 0 and cash.get("io_cls_code") == expected_io, "API_CASH_DEBIT")
    # These fee fields do not all declare the same currency. Use the exact
    # adjacent USD balance movement to measure the execution cost; never sum
    # KRW/foreign fee fields as USD. A mismatch without reported costs is held.
    _require((costs == 0 and not any(reported)) or (costs > 0 and any(reported)), "API_FEES")
    fills = [row for row in resources["details"] if row["oder_date"] == order["oder_date"]
             and row["oder_no"] == order["oder_no"] and number(row["cntg_dqty"], zero=True) > 0]
    if not fills and number(order.get("cntg_no"), zero=True) > 0:
        fills = [order.copy()]
    _require(bool(fills), "FILL_ID")
    fill_days = {day(row["cntg_ymdh"][:10]) for row in fills}
    _require(len(fill_days) == 1, "MULTIDAY_FILLS")
    settlement_day = day(cash["tr_date"], compact=True)
    _require(start.isoformat() <= settlement_day <= end.isoformat(), "API_SCOPE")
    lo, hi = date.fromisoformat(order_day), date.fromisoformat(settlement_day)
    _require(0 <= (hi-lo).days <= 32, "API_SCOPE")
    required = {date.fromordinal(ordinal).isoformat() for ordinal in range(lo.toordinal(),hi.toordinal()+1)}
    _require(all(required.issubset(coverage[name]) for name in ("orders","transactions")), "API_COVERAGE_GAP")
    _require(observed_days["transactions"].get(settlement_day, date.min) > date.fromisoformat(settlement_day), "API_CLOSED_DAY")
    rp_pins = sorted(digest(row) for row in txs if row.get("smcd") in _RP and row["tr_date"] == cash["tr_date"])
    selected_day = [row for row in txs if row["tr_date"] == cash["tr_date"]]
    review = {"operation": "BROKER_MERITZ_TRADE_VOID" if void else "BROKER_MERITZ_TRADE_IMPORT",
              "basis": API_BASIS, "currency": "USD", "confirmed": True, "closed_day_complete": True,
              "symbol_confirmed": True, "api_history_sha256": digest(history),
              "root_order_day": day(root["oder_date"], compact=True), "root_order_no": int(number(root["oder_no"])),
              "trade_day": next(iter(fill_days)), "settlement_day": settlement_day,
              "cash_row_sha256": digest(cash), "cash_before_usd": text(before),
              "net_cash_usd": text(net), "fees_usd": text(costs), "rp_basis": RP_BASIS, "rp_row_sha256s": rp_pins}
    return {"contract": CONTRACT, "account_uuid": identifier(account_uuid),
            "account_scope_sha256": pin(account_scope_sha256), "ticker": symbols[order["iscd"]],
            "source_symbol": order["iscd"], "order": order, "fills": fills, "transactions": selected_day,
            "api_history": history, "api_manifest_sha256": pin(source_manifest_sha256), "review": review}

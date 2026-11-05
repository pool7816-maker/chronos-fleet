"""Pure, user-declared event preparation bound to an unchanged RO capture.

Rows and receipts are evidence to review, never normalized accounting facts.
There is no storage, connection, network, default cost, inferred date or authority.
"""
from copy import deepcopy

from account_followup_preparation import CONTRACT as PREPARATION_CONTRACT, prepare
from analyzers.usd_account_replay import _due, _id, _ticker
from declared_account_report import CONFIRMATIONS, template, verify_opening
from research_observations import ResearchError, digest, encode, instant, keys, number, text_field

CONTRACT = "chronos.account_followup_events.v1"
MAX_EVENTS, MAX_OBSERVATIONS, MAX_PRICE_INPUTS, MAX_INPUT_BYTES = 100, 200, 1000, 500_000
EVENT_KINDS = {"UNREVIEWED": "미검토", "BUY": "매수", "SELL": "매도",
               "DIVIDEND": "배당 수급권 발생", "SPLIT": "분할",
               "FEE": "별도 계좌 비용", "TAX": "별도 계좌 세금",
               "DEPOSIT": "계좌 밖에서 입금", "WITHDRAWAL": "계좌 밖으로 출금"}
DISPOSITIONS = {"UNREVIEWED": "미검토", "LINK_EVENT": "아래의 실제 사건 하나에 연결",
                "IN_OPENING": "선택한 시작점에 이미 포함됨", "OUTSIDE_PERIOD": "검토 구간 밖의 사실",
                "NON_ACCOUNT_EVENT": "계좌 금액·수량을 바꾸지 않는 기록",
                "REVIEWED_CONTEXT": "묶음 확인서 등 별도로 검토한 참고 자료"}
DATE_LABELS = {"BUY": "실제 매수 체결일", "SELL": "실제 매도 체결일",
               "DIVIDEND": "배당 수급권 발생일", "SPLIT": "분할 효력 발생일",
               "FEE": "계좌 비용 발생일", "TAX": "계좌 세금 발생일",
               "DEPOSIT": "외부 입금일", "WITHDRAWAL": "외부 출금일"}
FIELD_LABELS = {"ticker": "사건의 티커", "quantity": "실제 수량", "price_usd": "실제 체결 단가 (USD)",
                "fee_usd": "실제 매매 수수료 (USD)", "settlement_date": "명시 결제일",
                "gross_usd": "세전 배당 총액 (USD)", "withholding_usd": "실제 배당 원천세 (USD)",
                "pay_date": "명시 지급일", "ratio": "분할 후 수량 / 분할 전 수량",
                "amount_usd": "실제 금액 (USD)"}
EVENT_FIELDS = {"BUY": ("ticker", "quantity", "price_usd", "fee_usd", "settlement_date"),
                "SELL": ("ticker", "quantity", "price_usd", "fee_usd", "settlement_date"),
                "DIVIDEND": ("ticker", "gross_usd", "withholding_usd", "pay_date"),
                "SPLIT": ("ticker", "ratio"), "FEE": ("amount_usd",), "TAX": ("amount_usd",),
                "DEPOSIT": ("amount_usd",), "WITHDRAWAL": ("amount_usd",)}
RESOLVABLE_ISSUES = {"PERIOD_RECORDS_NEED_EVENT_REVIEW", "SUBSEQUENT_RECORDS_NEED_REVIEW"}


def verify_preparation(document, prepared, reviewed_at):
    keys(prepared, ("payload", "sha256"))
    body = prepared["payload"]
    if (not isinstance(body, dict) or body.get("contract") != PREPARATION_CONTRACT
            or prepared["sha256"] != digest(body)
            or body.get("startpoint_document_sha256") != digest(document)
            or instant(body["read_at"]) > instant(reviewed_at)):
        raise ResearchError("FOLLOWUP_EVENTS_PREPARATION_BINDING")
    rebuilt = prepare(document, body["through_date"], body["read_at"], body["sources"])
    if rebuilt != prepared or not body["required_sessions"]:
        raise ResearchError("FOLLOWUP_EVENTS_PREPARATION_CHANGED")
    return body


def observations(prepared):
    """Stable references include the entire captured projection, not parsed memos."""
    body, result = prepared["payload"], []
    for table, rows in (("trades", body["observed_period_trades"]),
                        ("receipts", body["subsequent_records"])):
        for index, row in enumerate(rows):
            result.append({"reference": digest([table, index, row]), "table": row.get("table", table),
                           "row": deepcopy(row)})
    if len(result) > MAX_OBSERVATIONS:
        raise ResearchError("FOLLOWUP_EVENTS_OBSERVATION_LIMIT")
    return result


def blank_inputs(prepared):
    return {"event_count": None, "events": [], "observations": [
        {"reference": row["reference"], "disposition": "UNREVIEWED", "event_id": None, "memo": ""}
        for row in observations(prepared)], "additional_prices": []}


def _event(value, sessions, issues):
    keys(value, ("id", "kind", "date", "facts", "evidence"))
    _id(value["id"], set())
    text_field(value["evidence"], optional=True, limit=2000)
    kind = value["kind"]
    if kind == "UNREVIEWED":
        issues.append({"code": "EVENT_KIND_UNREVIEWED", "event_id": value["id"]})
        return None
    if not isinstance(kind, str) or kind not in EVENT_FIELDS:
        raise ResearchError("FOLLOWUP_EVENTS_KIND")
    keys(value["facts"], EVENT_FIELDS[kind])
    if value["date"] is None or not value["evidence"].strip() or any(
            item is None or item == "" for item in value["facts"].values()):
        issues.append({"code": "EVENT_FACTS_MISSING", "event_id": value["id"]})
        return None
    if value["date"] not in sessions:
        raise ResearchError("FOLLOWUP_EVENTS_COMPLETED_EVENT_DATE")
    text_field(value["evidence"], limit=2000)
    facts = value["facts"]
    for field, item in facts.items():
        if field == "ticker":
            _ticker(item)
        elif field in ("settlement_date", "pay_date"):
            # Explicit scheduled dates may extend past the report end as pending.
            _due(item, value["date"])
        else:
            low = 1e-8 if field == "ratio" else 1e-12 if field in ("quantity", "price_usd") else 0
            if field == "amount_usd" and kind in ("DEPOSIT", "WITHDRAWAL"):
                low = 1e-12
            high = 1e8 if field == "ratio" else 1e12 if field in ("quantity", "price_usd") else 1e15
            number(item, low, high)
    if kind == "DIVIDEND" and facts["withholding_usd"] > facts["gross_usd"]:
        raise ResearchError("FOLLOWUP_EVENTS_DIVIDEND_WITHHOLDING")
    return {"id": value["id"], "kind": kind, **deepcopy(facts)}


def review(document, prepared, inputs, reviewed_at):
    """Build only an unconfirmed draft. No performance calculation is triggered."""
    body = verify_preparation(document, prepared, reviewed_at)
    keys(inputs, ("event_count", "events", "observations", "additional_prices"))
    if len(encode(inputs)) > MAX_INPUT_BYTES or len(encode([prepared, inputs])) > 4_000_000:
        raise ResearchError("FOLLOWUP_EVENTS_INPUT_LIMIT")
    if (not isinstance(inputs["events"], list) or len(inputs["events"]) > MAX_EVENTS
            or not isinstance(inputs["observations"], list) or len(inputs["observations"]) > MAX_OBSERVATIONS
            or not isinstance(inputs["additional_prices"], list) or len(inputs["additional_prices"]) > MAX_PRICE_INPUTS):
        raise ResearchError("FOLLOWUP_EVENTS_INPUT_LIMIT")
    observed = {row["reference"]: row for row in observations(prepared)}
    issues = [deepcopy(item) for item in body["issues"] if item["code"] not in RESOLVABLE_ISSUES]
    count = inputs["event_count"]
    if count is None:
        issues.append({"code": "EVENT_COUNT_UNREVIEWED"})
    elif type(count) is not int or not 0 <= count <= MAX_EVENTS or count != len(inputs["events"]):
        raise ResearchError("FOLLOWUP_EVENTS_COUNT")
    events, identities, event_ids = {}, set(), set()
    for value in inputs["events"]:
        normalized = _event(value, body["required_sessions"], issues)
        if value["id"] in event_ids:
            raise ResearchError("FOLLOWUP_EVENTS_DUPLICATE_ID")
        event_ids.add(value["id"])
        if normalized is not None:
            identity = (value["kind"], value["date"], value["evidence"].strip())
            if identity in identities:
                raise ResearchError("FOLLOWUP_EVENTS_DUPLICATE_ECONOMIC_REFERENCE")
            identities.add(identity)
            events[value["id"]] = (value, normalized)
    seen, linked = set(), {key: [] for key in event_ids}
    for decision in inputs["observations"]:
        keys(decision, ("reference", "disposition", "event_id", "memo"))
        ref, disposition = decision["reference"], decision["disposition"]
        if ref not in observed or ref in seen or disposition not in DISPOSITIONS:
            raise ResearchError("FOLLOWUP_EVENTS_OBSERVATION_DUPLICATE_OR_BINDING")
        seen.add(ref)
        text_field(decision["memo"], optional=True, limit=2000)
        if disposition == "UNREVIEWED":
            issues.append({"code": "OBSERVATION_UNREVIEWED", "reference": ref})
        elif disposition == "LINK_EVENT":
            # A source row/receipt can link to one event. One event can combine
            # many source rows/receipts without becoming multiple cash movements.
            target = decision["event_id"]
            if not isinstance(target, str) or target not in event_ids:
                issues.append({"code": "OBSERVATION_EVENT_REQUIRED", "reference": ref})
            else:
                linked[target].append(ref)
        elif not decision["memo"].strip():
            issues.append({"code": "OBSERVATION_REASON_REQUIRED", "reference": ref})
        if disposition != "LINK_EVENT" and decision["event_id"] is not None:
            raise ResearchError("FOLLOWUP_EVENTS_AMBIGUOUS_LINK")
    if seen != set(observed):
        raise ResearchError("FOLLOWUP_EVENTS_OBSERVATIONS_INCOMPLETE")
    by_date = {on: [] for on in body["required_sessions"]}
    for value, normalized in events.values():
        normalized["source_sha256"] = digest({"preparation_sha256": prepared["sha256"],
            "declaration": value, "captured_references": sorted(linked[value["id"]])})
        by_date[value["date"]].append(normalized)
    # Price requirements follow the explicitly declared holdings. Source prices
    # for a new ticker were not captured and cannot be obtained on passive reruns.
    positions = verify_opening(document, reviewed_at)["positions"]
    opening_tickers = {ticker for ticker, quantity in positions.items() if quantity > 0}
    stored = {(row["date"], row["ticker"]): row for row in body["price_candidates"]
              if row["state"] == "SINGLE_NUMERIC_CANDIDATE"}
    required = []
    for on, values in by_date.items():
        for event in values:
            kind = event["kind"]
            if kind in ("BUY", "SELL"):
                ticker = event["ticker"]
                positions[ticker] = positions.get(ticker, 0.) + event["quantity"] * (1 if kind == "BUY" else -1)
                if positions[ticker] < 0:
                    raise ResearchError("FOLLOWUP_EVENTS_SELL_HOLDINGS")
            elif kind == "SPLIT":
                ticker = event["ticker"]
                positions[ticker] = positions.get(ticker, 0.) * event["ratio"]
        required.extend({"date": on, "ticker": ticker} for ticker, quantity in sorted(positions.items())
                        if quantity > 0 and ticker not in opening_tickers and (on, ticker) not in stored)
    if len(required) > MAX_PRICE_INPUTS:
        raise ResearchError("FOLLOWUP_EVENTS_PRICE_LIMIT")
    required_keys = {(row["date"], row["ticker"]) for row in required}
    supplied, seen_prices = {}, set()
    for value in inputs["additional_prices"]:
        keys(value, ("date", "ticker", "price_usd", "evidence"))
        slot = (value["date"], value["ticker"])
        if slot not in required_keys or slot in seen_prices:
            raise ResearchError("FOLLOWUP_EVENTS_PRICE_DUPLICATE_OR_BINDING")
        seen_prices.add(slot)
        text_field(value["evidence"], optional=True, limit=2000)
        if value["price_usd"] is None or not value["evidence"].strip():
            continue
        number(value["price_usd"], 1e-12, 1e12)
        text_field(value["evidence"], limit=2000)
        supplied[slot] = value
    for on, ticker in sorted(required_keys - set(supplied)):
        issues.append({"code": "ADDITIONAL_PRICE_REQUIRED", "date": on, "ticker": ticker})
    draft = None
    if not issues:
        draft = template(document, reviewed_at)
        frames = []
        for on, event_rows in by_date.items():
            prices = {ticker: row["values"][0] for (date, ticker), row in stored.items() if date == on}
            extra = [value for (date, _), value in supplied.items() if date == on]
            prices.update({value["ticker"]: value["price_usd"] for value in extra})
            source = {"stored_row_sha256": [ref for (date, _), row in stored.items() if date == on
                                              for ref in row["row_sha256"]], "user_declared_prices": extra}
            frames.append({"date": on, "prices": prices, "price_source_sha256": digest(source), "events": event_rows})
        draft.update(through_date=body["through_date"], sessions=frames)
    payload = {"contract": CONTRACT, "state": "UNCONFIRMED_DECLARED_EVENTS_DRAFT" if draft else "NEEDS_EVENT_FACTS_OR_SOURCE_REVIEW",
               "reviewed_at": reviewed_at, "preparation": deepcopy(prepared), "inputs": deepcopy(inputs),
               "input_sha256": digest(inputs), "startpoint_document_sha256": digest(document),
               "required_additional_prices": required, "issues": issues, "draft": draft,
               "account_events_complete": False, "prices_semantics_verified": False,
               "source_authenticity_certified": False, "production_connected": False,
               "performance_tracking_started": False, "db_writes": False, "external_network_used": False,
               "execution_authority": False}
    if len(encode(payload)) > 4_000_000:
        raise ResearchError("FOLLOWUP_EVENTS_INPUT_LIMIT")
    return {"payload": payload, "sha256": digest(payload)}


def confirm_draft(document, reviewed, confirmations, reviewed_at):
    keys(reviewed, ("payload", "sha256"))
    body = reviewed["payload"]
    if (reviewed["sha256"] != digest(body) or body["contract"] != CONTRACT
            or body["state"] != "UNCONFIRMED_DECLARED_EVENTS_DRAFT"
            or instant(body["reviewed_at"]) > instant(reviewed_at)
            or set(confirmations) != set(CONFIRMATIONS)
            or any(value is not True for value in confirmations.values())):
        raise ResearchError("FOLLOWUP_EVENTS_EXPLICIT_CONFIRMATION_REQUIRED")
    rebuilt = review(document, body["preparation"], body["inputs"], body["reviewed_at"])
    if rebuilt != reviewed:
        raise ResearchError("FOLLOWUP_EVENTS_REVIEW_CHANGED")
    draft = deepcopy(body["draft"])
    draft["confirmations"] = dict(confirmations)
    return draft

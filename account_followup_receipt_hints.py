"""Selected DIVIDEND_RECORD evidence only; never infer entitlement or write facts."""
from copy import deepcopy
from zoneinfo import ZoneInfo

from account_followup_events import observations, verify_preparation
from declared_account_report import CONFIRMATIONS
from research_observations import ResearchError, day, digest, encode, instant, keys, read_json

CONTRACT = "chronos.account_followup_receipt_hint.v1"
BUNDLE_CONTRACT = "chronos.account_followup_receipt_hints_review.v1"
COMMAND = "DIVIDEND_RECORD"
MAX_RECORD_BYTES, MAX_HINTS = 262_144, 20


def choices(prepared):
    return [item for item in observations(prepared) if item["table"] == "platform_command_receipt"
            and item["row"].get("command") == COMMAND]


def _selected(prepared, reference):
    selected = [item for item in choices(prepared) if item["reference"] == reference]
    if len(selected) != 1:
        raise ResearchError("RECEIPT_HINT_EXPLICIT_DIVIDEND_SELECTION")
    row = selected[0]["row"]
    if sum(item["row"]["request_id"] == row["request_id"] for item in observations(prepared)
           if item["table"] in ("platform_command_receipt", "platform_record_receipt")) != 1:
        raise ResearchError("RECEIPT_HINT_AMBIGUOUS_REQUEST")
    return row


def _json(raw):
    if not isinstance(raw, str) or len(raw.encode("utf-8")) > MAX_RECORD_BYTES:
        raise ResearchError("RECEIPT_HINT_SOURCE_SIZE")
    return read_json(raw.encode("utf-8"))


def capture(con, document, prepared, reference, reviewed_at):
    """Caller-owned RO snapshot, bounded exact-ID reads; no latest fallback."""
    if not con.in_transaction:
        raise ResearchError("RECEIPT_HINT_OWNER_SNAPSHOT_REQUIRED")
    verify_preparation(document, prepared, reviewed_at)
    selected = _selected(prepared, reference)
    from decision_snapshot import capture_read_segment
    import platform_api_core as core
    from platform_commands import dividend_values, find
    core._request_id(selected["request_id"])
    with capture_read_segment(con):
        rows = con.execute("SELECT principal,command,request_sha256,recorded_at,response_json,response_sha256 "
            "FROM platform_command_receipt WHERE request_id=? LIMIT 2", (selected["request_id"],)).fetchall()
        legacy = con.execute("SELECT request_id FROM platform_record_receipt WHERE request_id=? LIMIT 1",
                             (selected["request_id"],)).fetchall()
        if len(rows) != 1 or legacy:
            raise ResearchError("RECEIPT_HINT_AMBIGUOUS_REQUEST")
        principal, command, request_sha, recorded_at, raw, response_sha = rows[0]
        if (command != COMMAND or response_sha != selected["response_sha256"] or recorded_at != selected["recorded_at"]
                or instant(recorded_at) > instant(reviewed_at)):
            raise ResearchError("RECEIPT_HINT_CHANGED_OR_FUTURE")
        receipt = _json(raw)
        audits = con.execute("SELECT sequence,object_type,object_key,before_json,before_sha256,after_json,after_sha256,reason "
            "FROM platform_command_audit WHERE principal=? AND request_id=? ORDER BY sequence LIMIT 2",
            (principal, selected["request_id"])).fetchall()
        if len(audits) != 1:
            raise ResearchError("RECEIPT_HINT_AUDIT_NOT_UNIQUE")
        sequence, kind, object_key, before_raw, before_sha, after_raw, after_sha, reason = audits[0]
        before, after = _json(before_raw), _json(after_raw)
        found = find(con, principal, selected["request_id"])
        if (found is None or found != (COMMAND, request_sha, receipt) or core.digest(receipt) != response_sha
                or receipt.get("contract") != "chronos.platform.command.v1" or receipt.get("saved") is not True
                or receipt.get("recorded_at") != recorded_at or sequence != 0 or kind != "CASH_EVENT"
                or object_key != selected["request_id"] or core.digest(before) != before_sha or core.digest(after) != after_sha):
            raise ResearchError("RECEIPT_HINT_REQUEST_AUDIT_BINDING")
        request = receipt["request"]
        keys(request, ("contract_version", "command", "request_id", "target", "expected_state_token",
                       "expected_target_sha256", "confirmed", "body"))
        if (type(request["contract_version"]) is not int or request["contract_version"] != 1
                or request["command"] != COMMAND or request["request_id"] != selected["request_id"]
                or request["target"] != {"kind": "NEW"} or request["confirmed"] is not True
                or request["expected_target_sha256"] is not None):
            raise ResearchError("RECEIPT_HINT_REQUEST_AUDIT_BINDING")
        value = dividend_values(request["body"])
        facts = receipt["facts"]
        expected = {key: value[key] for key in ("source_ticker", "net_cash_usd", "fx_rate", "amount_krw",
                                                "gross_usd", "withholding_usd", "source_ref")}
        if (not isinstance(facts, dict) or after.get("facts") != facts or reason != value["memo"]
                or any(facts.get(key) != item for key, item in expected.items())
                or type(facts.get("trade_id")) is not int or facts["trade_id"] < 1
                or day(value["date"]) > instant(recorded_at).astimezone(ZoneInfo("Asia/Seoul")).date()):
            raise ResearchError("RECEIPT_HINT_SAVED_FACTS_CHANGED")
        # The original cash row remains a cash row. Verify its exact projection;
        # do not parse its memo or convert it into a second distribution.
        from account_followup_preparation import COLUMNS
        columns = COLUMNS["trades"]
        trade_rows = con.execute(f"SELECT {','.join(columns)} FROM trades WHERE id=? LIMIT 2",
                                 (facts["trade_id"],)).fetchall()
        original = [row for row in prepared["payload"]["sources"]["trades"]["rows"] if row[0] == facts["trade_id"]]
        if len(trade_rows) != 1 or original != [list(trade_rows[0])]:
            raise ResearchError("RECEIPT_HINT_SAVED_CASH_ROW_CHANGED")
        trade = dict(zip(columns, trade_rows[0]))
        if any(trade[key] != item for key, item in {"date": value["date"], "ticker": "CASH", "action": "BUY",
                "quantity": value["net_cash_usd"], "price": 1., "amount_krw": value["amount_krw"], "leg_type": "DIVIDEND"}.items()):
            raise ResearchError("RECEIPT_HINT_SAVED_CASH_ROW_CHANGED")
        material = {"receipt_row": list(rows[0]), "audit_row": list(audits[0]), "trade_row": list(trade_rows[0])}
        candidate = {"kind": "DIVIDEND", "date": None, "evidence": "receipt:" + selected["request_id"],
                     "facts": {"ticker": value["source_ticker"], "gross_usd": value["gross_usd"],
                               "withholding_usd": value["withholding_usd"], "pay_date": value["date"]}}
        payload = {"contract": CONTRACT, "state": "UNCONFIRMED_STORED_DIVIDEND_HINT", "read_at": reviewed_at,
                   "preparation_sha256": prepared["sha256"], "source_sha256": prepared["payload"]["source_sha256"],
                   "reference": reference, "request_id": selected["request_id"], "response_sha256": response_sha,
                   "receipt_read_sha256": digest(material), "captured_material": material,
                   "candidate": candidate, "stored_net_cash_usd": value["net_cash_usd"],
                   "confirmations": {key: False for key in CONFIRMATIONS},
                   "entitlement_date_verified": False, "account_events_complete": False,
                   "source_authenticity_certified": False, "db_writes": False, "external_network_used": False,
                   "performance_tracking_started": False, "execution_authority": False}
        return {"payload": payload, "sha256": digest(payload)}


def validate_hint(prepared, hint):
    keys(hint, ("payload", "sha256"))
    body = hint["payload"]
    if (hint["sha256"] != digest(body) or body["contract"] != CONTRACT
            or body["preparation_sha256"] != prepared["sha256"]
            or body["source_sha256"] != prepared["payload"]["source_sha256"]
            or body["receipt_read_sha256"] != digest(body["captured_material"])
            or body["request_id"] != _selected(prepared, body["reference"])["request_id"]):
        raise ResearchError("RECEIPT_HINT_BINDING")
    return body


def bundle(event_review, bindings):
    """New envelope preserves the original event-review/hash contract verbatim."""
    prepared = event_review["payload"]["preparation"]
    seen_ids, seen_targets = set(), set()
    targets = {item["id"]: item for item in event_review["payload"]["inputs"]["events"]}
    if not isinstance(bindings, list) or not bindings or len(bindings) > MAX_HINTS:
        raise ResearchError("RECEIPT_HINT_BINDINGS_LIMIT")
    for binding in bindings:
        keys(binding, ("event_id", "hint"))
        body = validate_hint(prepared, binding["hint"])
        if (body["request_id"] in seen_ids or binding["event_id"] in seen_targets
                or binding["event_id"] not in targets or targets[binding["event_id"]]["kind"] != "DIVIDEND"):
            raise ResearchError("RECEIPT_HINT_DUPLICATE_USE")
        for item in event_review["payload"]["inputs"]["observations"]:
            if (item["reference"] == body["reference"] and item["disposition"] == "LINK_EVENT"
                    and item["event_id"] != binding["event_id"]):
                raise ResearchError("RECEIPT_HINT_AMBIGUOUS_EVENT_LINK")
        seen_ids.add(body["request_id"])
        seen_targets.add(binding["event_id"])
    payload = {"contract": BUNDLE_CONTRACT, "event_review": deepcopy(event_review), "bindings": deepcopy(bindings)}
    if len(encode(payload)) > 4_000_000:
        raise ResearchError("RECEIPT_HINT_BINDINGS_LIMIT")
    return {"payload": payload, "sha256": digest(payload)}


def unbundle(value):
    keys(value, ("payload", "sha256"))
    body = value["payload"]
    if (value["sha256"] != digest(body) or body["contract"] != BUNDLE_CONTRACT
            or bundle(body["event_review"], body["bindings"]) != value):
        raise ResearchError("RECEIPT_HINT_BINDING")
    return body["event_review"], body["bindings"]

"""Explicit commands. Facts, audit and receipt share the caller's writer transaction."""
from datetime import datetime, timezone
import json
import re

import platform_api_core as core
from write_authority import service_writer


def available(con):
    return bool(con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='platform_command_receipt'").fetchone())


def find(con, principal, request_id):
    if not available(con):
        return None
    row = con.execute("SELECT command,request_sha256,response_json,response_sha256 FROM platform_command_receipt "
                      "WHERE principal=? AND request_id=?", (principal, request_id)).fetchone()
    if row is None:
        return None
    try:
        receipt = json.loads(row[2])
        if (core.digest(receipt) != row[3] or receipt["request_id"] != request_id
                or receipt["command"] != row[0] or receipt["request_sha256"] != row[1]
                or core.digest(receipt["request"]) != row[1]):
            raise ValueError("receipt")
        audits = con.execute("SELECT object_type,object_key,before_json,before_sha256,after_json,after_sha256,reason "
                             "FROM platform_command_audit WHERE principal=? AND request_id=? ORDER BY sequence",
                             (principal, request_id)).fetchall()
        if len(audits) != 1:
            raise ValueError("audit count")
        kind, key, before, before_hash, after, after_hash, reason = audits[0]
        before, after = json.loads(before), json.loads(after)
        audit = dict(object_type=kind, object_key=key, before=before, after=after, reason=reason)
        if core.digest(before) != before_hash or core.digest(after) != after_hash or core.digest(audit) != receipt["audit_sha256"]:
            raise ValueError("audit")
    except (ValueError, TypeError, KeyError):
        raise core.APIError("RECEIPT_INTEGRITY", "저장 확인서·감사 이력 검증이 필요합니다.", 503) from None
    return row[0], row[1], receipt


def _cash_snapshot(con):
    from database import load_cash_ledger_evidence, kst_today
    rows = con.execute("SELECT date,keyword,value,memo,created_at FROM manual_indicators WHERE date=? AND "
        "keyword IN ('BROKER_CASH_USD','BROKER_CASH_KRW','BROKER_SETTLED_CASH_USD','BROKER_CASH_CONFIRMATION_SOURCE') "
        "ORDER BY keyword", (kst_today().isoformat(),)).fetchall()
    return {"cash": load_cash_ledger_evidence(connection=con), "today_confirmation_rows": rows}


def dividend_values(body):
    """Shared, pure validation for the dividend preview and final transaction."""
    from database import validate_kst_iso_date
    core._fields(body, ("date", "source_ticker", "net_cash_usd", "fx_rate"),
                 ("gross_usd", "withholding_usd", "source_ref", "memo"))
    day = validate_kst_iso_date(body["date"], field_name="dividend date")
    ticker = body["source_ticker"]
    if not isinstance(ticker, str) or not re.fullmatch(r"[A-Z][A-Z0-9.-]{0,11}", ticker) or ticker == "CASH":
        raise ValueError("배당 원천 티커를 확인하세요.")
    net, fx = core._number(body["net_cash_usd"]), core._number(body["fx_rate"])
    krw = core._number(net * fx)
    gross, tax = body.get("gross_usd"), body.get("withholding_usd")
    if (gross is None) != (tax is None):
        raise ValueError("총배당과 원천세는 함께 입력하거나 모두 미확인으로 남겨주세요.")
    if gross is not None:
        gross, tax = core._number(gross), core._number(tax, zero=True)
        if abs(gross - tax - net) > 0.00000001:
            raise ValueError("총배당에서 원천세를 뺀 금액이 실제 순입금과 다릅니다.")
    return {"date": day, "source_ticker": ticker, "net_cash_usd": net, "fx_rate": fx,
            "amount_krw": krw, "gross_usd": gross, "withholding_usd": tax,
            "source_ref": core._memo(body.get("source_ref", "")), "memo": core._memo(body.get("memo", ""))}


def cash_values(command, body):
    """Pure shared cash validation; preview never calls a transaction writer."""
    from database import validate_kst_iso_date, kst_today
    from record_taxonomy import EXTERNAL_CASH_DIRECTIONS, CASH_ADJUSTMENTS
    if command == "EXTERNAL_CASH_RECORD":
        core._fields(body, ("date", "direction", "amount_usd", "fx_rate"), ("amount_krw", "memo"))
        day = validate_kst_iso_date(body["date"], field_name="cash event date")
        if not isinstance(body["direction"], str) or body["direction"] not in EXTERNAL_CASH_DIRECTIONS:
            raise ValueError("입금·출금 유형을 선택하세요.")
        usd, fx = core._number(body["amount_usd"]), core._number(body["fx_rate"])
        krw = core._number(body["amount_krw"]) if "amount_krw" in body else core._number(usd * fx)
        if abs(krw / fx - usd) > max(0.01, usd * 0.01):
            raise ValueError("실제 USD·원화 금액·환율을 확인하세요.")
        return {"date": day, "direction": body["direction"], "amount_usd": usd, "fx_rate": fx,
                "amount_krw": krw, "memo": core._memo(body.get("memo", ""))}
    if command != "AVAILABLE_CASH_CONFIRM":
        raise ValueError("지원하지 않는 현금 입력입니다.")
    core._fields(body, ("as_of_date", "available_cash_usd", "adjustment_type"), ("memo",))
    if body["as_of_date"] != kst_today().isoformat():
        raise ValueError("사용 가능 현금은 한국시간 오늘의 실제 금액을 확인하세요.")
    if not isinstance(body["adjustment_type"], str) or body["adjustment_type"] not in CASH_ADJUSTMENTS:
        raise ValueError("정본 현금 대사 유형을 선택하세요.")
    return {"as_of_date": body["as_of_date"], "available_cash_usd": core._number(body["available_cash_usd"], zero=True),
            "adjustment_type": body["adjustment_type"], "memo": core._memo(body.get("memo", ""))}


def cash_preview(con, command, body):
    values = cash_values(command, body)
    before = _cash_snapshot(con)
    after = dict(values)
    if command == "AVAILABLE_CASH_CONFIRM":
        ledger = before["cash"].get("ledger_cash_usd")
        if ledger is None:
            raise ValueError("현재 현금 원장 근거를 먼저 확인하세요.")
        after["ledger_adjustment_usd"] = values["available_cash_usd"] - ledger
    return {"before": before, "after": after, "scope": "PORTFOLIO",
            "notice": "실제 입출금과 사용 가능 잔고 확인을 구분합니다. 변경 전후 현금과 날짜를 확인하세요."}


def _apply(con, command, body):
    from database import (save_external_cash_in_transaction, save_available_cash_balance_in_transaction,
                          save_dividend_in_transaction)
    memo = core._memo(body.get("memo", ""))
    if command == "EXTERNAL_CASH_RECORD":
        value = cash_values(command, body)
        facts = save_external_cash_in_transaction(con, date_str=value["date"], direction=value["direction"],
            amount_usd=value["amount_usd"], fx_rate=value["fx_rate"], amount_krw=value["amount_krw"], memo=value["memo"])
        return facts, body["date"]
    if command == "AVAILABLE_CASH_CONFIRM":
        value = cash_values(command, body)
        facts = save_available_cash_balance_in_transaction(con, **value)
        return facts, facts["as_of_date"]
    if command != "DIVIDEND_RECORD":
        raise ValueError("이 명령의 저장 처리는 아직 구현되지 않았습니다.")
    value = dividend_values(body)
    from broker_dividend_import import guard_manual_dividend
    guard_manual_dividend(con, day=value["date"], ticker=value["source_ticker"])
    facts = save_dividend_in_transaction(con, value["date"], value["source_ticker"],
                                         value["net_cash_usd"], value["fx_rate"], value["memo"])
    facts.update(gross_usd=value["gross_usd"], withholding_usd=value["withholding_usd"], source_ref=value["source_ref"])
    return facts, body["date"]


def _effect(con, principal, request_id, status, result):
    row = con.execute("SELECT COALESCE(MAX(attempt_no),-1)+1 FROM platform_command_effect "
                      "WHERE principal=? AND request_id=?", (principal, request_id)).fetchone()
    con.execute("INSERT INTO platform_command_effect VALUES(?,?,?,?,?,?,?,?)",
                (principal, request_id, row[0], result.get("scope", "PORTFOLIO"), status, datetime.now(timezone.utc).isoformat(),
                 core.canonical(result), core.digest(result)))


def get_effect(principal, request_id):
    principal, request_id = core._principal(principal), core._request_id(request_id)
    with core.readonly_snapshot() as scope:
        con = scope.connection
        from platform_effects import latest
        return latest(con, principal, request_id)


@service_writer("API")
def execute(principal, envelope, *, writes_enabled=False, new_record_guard=None):
    if writes_enabled is not True:
        raise core.APIError("WRITES_DISABLED", "운영 기록 API는 아직 활성화되지 않았습니다.", 403)
    principal = core._principal(principal)
    from record_taxonomy import COMMAND_TYPES
    import platform_portfolio_commands as management
    try:
        core._fields(envelope, ("contract_version", "command", "request_id", "target", "expected_state_token",
                               "expected_target_sha256", "confirmed", "body"))
        request_id = core._request_id(envelope["request_id"])
        command = envelope["command"]
        if (type(envelope["contract_version"]) is not int or envelope["contract_version"] != 1
                or not isinstance(command, str) or command not in COMMAND_TYPES
                or envelope["confirmed"] is not True or not isinstance(envelope["body"], dict)
                or not isinstance(envelope["expected_state_token"], str)
                or not re.fullmatch(r"[0-9a-f]{64}", envelope["expected_state_token"])):
            raise ValueError("명령 종류·대상·확인값을 확인하세요.")
        target_kind = management.validate_target(envelope["target"])
        target_hash = envelope["expected_target_sha256"]
        if ((target_kind == "NEW" and target_hash is not None)
                or (target_kind != "NEW" and (not isinstance(target_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", target_hash)))
                or (command not in management.COMMANDS and target_kind != "NEW")):
            raise ValueError("명령 대상의 확인 hash가 필요합니다.")
        from platform_external_commands import MAX_REQUEST_BYTES
        request_limit = MAX_REQUEST_BYTES if command == "EXTERNAL_TEXT_ARCHIVE" else 65536
        if len(core.canonical(envelope).encode("utf-8")) > request_limit:
            raise ValueError("기록 요청 크기를 줄이세요.")
        request_hash = core.digest(envelope)
    except (ValueError, TypeError, OverflowError) as exc:
        raise core.APIError("INVALID_COMMAND", str(exc), 422) from exc
    from decision_journal import _write_session
    try:
        with _write_session() as con:
            if not core._capability(con)["command_receipts_available"]:
                raise core.APIError("OPTIONAL_MIGRATION_REQUIRED", "명령·감사 기록용 선택 이관이 필요합니다.", 503)
            previous = core._receipt(con, principal, request_id)
            if previous:
                if previous[:2] != (command, request_hash):
                    raise core.APIError("REQUEST_ID_REUSED", "같은 요청 ID의 내용이 다릅니다. 확인서를 먼저 조회하세요.")
                return {"receipt": previous[2], "replayed": True, "refresh": {"status": "NOT_RETRIED"}}
            if new_record_guard is None:
                from record_admission import deny_new_record
                deny_new_record(con)
            admission = new_record_guard(con)
            if not isinstance(admission, dict):
                raise core.APIError("BACKUP_NOT_READY", "백업 확인 근거가 필요합니다.", 503)
            if core.record_state(con)["state_token"] != envelope["expected_state_token"]:
                raise core.APIError("STALE_RECORD_STATE", "원장이 변경됐습니다. 최신 자료를 보고 다시 확인하세요.")
            scope, prices = "PORTFOLIO", None
            broker_day = None
            broker_trade = None
            from broker_meritz_settlement import COMMANDS as broker_trade_commands
            if command in broker_trade_commands:
                from broker_trade_import import apply as apply_broker_trade
                from platform_broker_trades import prepare as prepare_broker_trade
                broker_trade = prepare_broker_trade(con, command, envelope["body"])
                trade_plan = broker_trade["plan"]
                facts = apply_broker_trade(con, trade_plan, principal=principal, request_id=request_id)
                before, after = trade_plan["previous"], facts
                day = min(trade_plan["source"]["trade_day"], trade_plan["source"]["settlement_day"])
                audit = {"object_type": command, "object_key": trade_plan["source"]["event_key"],
                         "before": before, "after": after, "reason": trade_plan["reason"]}
            elif command == "BROKER_TOSS_DIVIDEND_DAY_IMPORT":
                from broker_dividend_import import apply as apply_broker_day
                from platform_broker_dividends import prepare as prepare_broker_day
                broker_day = prepare_broker_day(con, envelope["body"])
                broker_plan = broker_day["plan"]
                facts = apply_broker_day(con, broker_plan, principal=principal, request_id=request_id)
                before, after, day = None, facts, broker_plan["day"]
                audit = {"object_type": command, "object_key": day, "before": before, "after": after,
                         "reason": "REVIEWED_TOSS_DIVIDEND_DAY"}
            elif command in management.COMMANDS:
                target = envelope["target"]
                current = management.snapshot(con, target)
                expected = None if target_kind == "NEW" else core.digest(current)
                if expected != target_hash:
                    raise core.APIError("STALE_TARGET", "선택한 대상이 변경됐습니다. 다시 조회·확인하세요.")
                plan = management.prepare(con, command, target, envelope["body"])
                facts, after = management.apply(con, command, target, plan)
                before, day, scope, prices = plan["before"], plan["day"], plan["scope"], plan["prices"]
                audit = {"object_type": command, "object_key": core.canonical(target), "before": before,
                         "after": after, "reason": plan["reason"]}
            else:
                before = _cash_snapshot(con)
                facts, day = _apply(con, command, envelope["body"])
                after = {"cash_state": _cash_snapshot(con), "facts": facts}
                audit = {"object_type": "CASH_EVENT", "object_key": request_id, "before": before, "after": after,
                         "reason": core._memo(envelope["body"].get("memo", ""))}
            receipt = {"contract": "chronos.platform.command.v1", "command": command, "request_id": request_id,
                "request": envelope, "request_sha256": request_hash, "saved": True,
                "recorded_at": datetime.now(timezone.utc).isoformat(), "facts": facts,
                "record_state_after": core.record_state(con), "audit_sha256": core.digest(audit),
                "derived_state_at_commit": "NOT_REQUIRED" if scope == "NONE" else "PENDING_REFRESH"}
            if len(core.canonical(receipt)) > 262144:
                raise ValueError("원문을 포함한 저장 확인서가 한도를 넘습니다. 일부만 저장하지 않습니다.")
            con.execute("INSERT INTO platform_command_receipt VALUES(?,?,?,?,?,?,?,?,?,?)",
                (principal, request_id, command, request_hash, receipt["recorded_at"], core.canonical(envelope["target"]),
                 envelope["expected_state_token"], core.canonical(receipt), core.digest(receipt), core.digest(admission)))
            con.execute("INSERT INTO platform_command_audit VALUES(?,?,0,?,?,?,?,?,?,?)",
                (principal, request_id, audit["object_type"], audit["object_key"], core.canonical(before), core.digest(before),
                 core.canonical(after), core.digest(after), audit["reason"]))
            pending_effect = ({"status": "complete", "reason": "NOT_REQUIRED"} if scope == "NONE" else
                              {"status": "pending", "reason": "PENDING_REFRESH"})
            if scope != "PORTFOLIO":
                pending_effect["scope"] = scope
            _effect(con, principal, request_id, pending_effect["status"], pending_effect)
            if broker_day is not None:
                from broker_dividend_import import bind_receipt
                from platform_broker_dividends import require_current
                bind_receipt(con, broker_day["plan"], facts, principal=principal, request_id=request_id)
                require_current(broker_day)
            if broker_trade is not None:
                from broker_trade_import import bind_receipt as bind_trade_receipt
                from platform_broker_trades import require_current as require_trade_current
                bind_trade_receipt(con, broker_trade["plan"], facts, principal=principal, request_id=request_id)
                require_trade_current(broker_trade)
            if not isinstance(new_record_guard(con), dict):
                raise core.APIError("BACKUP_NOT_READY", "마지막 백업 확인 근거가 필요합니다.", 503)
    except (ValueError, TypeError, OverflowError) as exc:
        raise core.APIError("INVALID_COMMAND", str(exc), 422) from exc
    if scope == "NONE":
        return {"receipt": receipt, "replayed": False, "refresh": pending_effect}
    from platform_effects import refresh_lock, refresh as refresh_derived
    try:
        with refresh_lock(principal, request_id):
            from platform_effects import latest
            with core.readonly_snapshot() as snapshot_scope:
                current_effect = latest(snapshot_scope.connection, principal, request_id)
            if current_effect.get('retry_request_id'):
                return {'receipt': receipt, 'replayed': False, 'refresh': current_effect}
            refresh = refresh_derived(scope, day=day, prices=prices)
            with _write_session() as con:
                _effect(con, principal, request_id, refresh["status"], refresh)
    except Exception:
        refresh = {"status": "partial", "reason": "EFFECT_STATUS_UNAVAILABLE"}
    return {"receipt": receipt, "replayed": False, "refresh": refresh}

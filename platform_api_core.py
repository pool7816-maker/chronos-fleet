"""Common server reads and explicit records. Import performs no I/O.

Transport authenticates the principal; this module never accepts a browser DB
path or arbitrary SQL. Financial facts and immutable receipts share one commit.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import sqlite3
import uuid
from write_authority import service_writer


class APIError(RuntimeError):
    def __init__(self, code, message, status=409):
        super().__init__(message)
        self.code, self.status = code, status


def canonical(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))


def digest(value):
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def _principal(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 254:
        raise APIError("UNAUTHORIZED", "본인 권한을 확인할 수 없습니다.", 401)
    return value


def _request_id(value):
    try:
        if not isinstance(value, str) or str(uuid.UUID(value)) != value:
            raise ValueError()
    except (ValueError, AttributeError):
        raise APIError("INVALID_REQUEST_ID", "새 기록에는 고유 요청 ID가 필요합니다.", 422)
    return value


@contextmanager
def readonly_snapshot():
    from database import require_database_path
    from decision_snapshot import capture_reads
    path = Path(require_database_path()).resolve(strict=True)
    con = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=.25)
    try:
        con.execute("PRAGMA query_only=ON")
        con.execute("BEGIN")
        with capture_reads(con) as scope:
            yield scope
    finally:
        con.rollback()
        con.close()


def record_state(con):
    """CAS covers ledger, cash confirmation and append-only decisions, not prices."""
    from decision_journal import _revision
    revision = _revision(con)
    cash = con.execute("SELECT date,keyword,value,memo,created_at FROM manual_indicators "
        "WHERE keyword IN ('BROKER_CASH_USD','BROKER_CASH_KRW','BROKER_SETTLED_CASH_USD',"
        "'BROKER_CASH_CONFIRMATION_SOURCE') ORDER BY date,keyword").fetchall()
    exists = con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='decision_event'").fetchone()
    decisions = con.execute("SELECT COUNT(*),MAX(event_id) FROM decision_event").fetchone() if exists else None
    return {"trade_revision": revision, "state_token": digest(
        {"trade_revision": revision, "cash": cash, "decision_head": decisions})}


def _capability(con):
    from schema_migrations import inspect_schema
    status = inspect_schema(con)
    if not status.compatible:
        raise APIError("INCOMPATIBLE_SCHEMA", "DB 구조 검증이 필요합니다.", 503)
    return {"schema_version": status.current_version,
            "record_receipts_available": 12 not in status.pending_versions,
            "command_receipts_available": 13 not in status.pending_versions,
            "record_effects_available": 14 not in status.pending_versions,
            "pending_versions": list(status.pending_versions)}


def _packet():
    """Reuse the same engine and references used by the local read-only Advisor."""
    from database import get_connection
    from analyzers.regime import run_regime
    from analyzers.execution_planner import build_planning_context
    from annex_binding import capture_reference, attach_to_planning
    from annex_generation_reference import capture_reference as generation, attach_to_planning as attach_generation
    from advisor.context_builder import build_live_decision_packet
    stamp = datetime.now(timezone.utc).isoformat()
    regime = run_regime(save=False, allow_network_fallback=False)
    planning = build_planning_context(regime)
    planning = attach_to_planning(planning, capture_reference(get_connection(), stamp))
    planning = attach_generation(planning, generation(get_connection(), stamp))
    return build_live_decision_packet("현재 운용 브리핑", regime=regime, planning_context=planning)


def read_briefing():
    from advisor.contracts import normalize_json_value
    from database import load_authoritative_portfolio_snapshot, load_latest_strategy_policy_snapshot
    from decision_journal import read_optional_events
    with readonly_snapshot() as scope:
        con = scope.connection
        capability = _capability(con)
        state = record_state(con)  # first real read pins this SQLite snapshot
        packet = _packet()
        portfolio = load_authoritative_portfolio_snapshot(connection=con)
        policy = load_latest_strategy_policy_snapshot(connection=con)
        rows = con.execute("SELECT id,date,ticker,action,quantity,price,amount_krw,memo,"
            "trade_group_id,leg_type FROM trades ORDER BY date DESC,id DESC LIMIT 101").fetchall()
        columns = ("id","date","ticker","action","quantity","price","amount_krw","memo","trade_group_id","leg_type")
        total = con.execute("SELECT COUNT(*) FROM trades").fetchone()[0]
        decisions = read_optional_events(con, limit=100)
        result = normalize_json_value({"contract": "chronos.platform.snapshot.v1",
            "captured_at": datetime.now(timezone.utc).isoformat(), "record_state": state,
            "capability": capability, "packet": packet, "portfolio": portfolio, "policy": policy,
            "portfolio_trim": (packet.get("portfolio") or {}).get("trim_judgment"),
            "trades": {"state": "PARTIAL" if len(rows)>100 else "AVAILABLE" if rows else "EMPTY",
                "items": [dict(zip(columns, row)) for row in rows[:100]], "matched_count": total,
                "truncated": len(rows)>100}, "decisions": decisions,
            "external_network_used": False, "automatic_orders": False,
            "atomic_database_snapshot": True})
        from platform_ui_data import briefing_view, form_options, record_writer_available
        result["capability"]["writer_available"] = record_writer_available()
        result["view"] = briefing_view(result)
        result["options"] = form_options()
        result["read_evidence_sha256"] = digest(scope.queries)
        canonical(result)  # reject non-JSON/NaN before claiming a successful snapshot
    return result  # capture exit also detects exceptions swallowed by old consumers


def _receipt(con, principal, request_id):
    row = con.execute("SELECT operation,request_sha256,response_json,response_sha256 FROM "
        "platform_record_receipt WHERE principal=? AND request_id=?", (principal, request_id)).fetchone()
    from platform_commands import find
    command = find(con, principal, request_id)
    if row is None:
        return command
    if command is not None:
        raise APIError("RECEIPT_INTEGRITY", "요청 ID가 두 확인서에 중복됐습니다.", 503)
    response = json.loads(row[2])
    if (digest(response) != row[3] or response.get("request_id") != request_id
            or response.get("operation") != row[0] or response.get("request_sha256") != row[1]
            or ("request" in response and digest(response["request"]) != row[1])):
        raise APIError("RECEIPT_INTEGRITY", "저장 확인서 검증에 실패했습니다.", 503)
    return row[0], row[1], response


def get_receipt(principal, request_id):
    principal, request_id = _principal(principal), _request_id(request_id)
    with readonly_snapshot() as scope:
        con = scope.connection
        if not _capability(con)["record_receipts_available"]:
            raise APIError("OPTIONAL_MIGRATION_REQUIRED", "기록 API용 선택 이관이 필요합니다.", 503)
        receipt = _receipt(con, principal, request_id)
        if receipt is None:
            raise APIError("RECEIPT_NOT_FOUND", "이 요청의 저장 확인서가 없습니다. 같은 요청 ID로 재확인하세요.", 404)
        return receipt[2]


def _fields(body, required, optional=()):
    if not isinstance(body, dict) or set(body)-set(required)-set(optional) or set(required)-set(body):
        raise ValueError("필수 입력과 허용된 필드를 확인하세요.")


def _number(value, *, zero=False):
    if type(value) not in (int, float) or not math.isfinite(value) or (value < 0 if zero else value <= 0):
        raise ValueError("유한한 양수 금액·수량이 필요합니다.")
    return float(value)


def _memo(value):
    if not isinstance(value, str) or len(value) > 16000:
        raise ValueError("메모는 16,000자 이내 문자열이어야 합니다.")
    return value.strip()


def trade_legs(body, *, satellite=False):
    from database import validate_kst_iso_date
    from record_taxonomy import TRADE_TYPES
    _fields(body, ("date","ticker","action","quantity","price_usd","fee_usd","fx_rate","trade_type","new_deposit"), ("memo",))
    day = validate_kst_iso_date(body["date"], field_name="trade date")
    ticker = body["ticker"]
    if not isinstance(ticker, str) or not re.fullmatch(r"[A-Z][A-Z0-9.-]{0,11}", ticker) or ticker == "CASH":
        raise ValueError("자산 티커를 확인하세요.")
    if body["action"] not in ("BUY", "SELL") or body["trade_type"] not in ({"SATELLITE"} if satellite else TRADE_TYPES):
        raise ValueError("정본 매매 분류를 선택하세요.")
    if type(body["new_deposit"]) is not bool or (body["new_deposit"] and (body["action"]!="BUY" or body["trade_type"]!="INVEST")):
        raise ValueError("신규 입금은 신규투자 매수에서만 명시 확인하세요.")
    quantity, price = _number(body["quantity"]), _number(body["price_usd"])
    fee, fx = _number(body["fee_usd"], zero=True), _number(body["fx_rate"])
    gross = quantity * price
    cash = gross + fee if body["action"]=="BUY" else gross - fee
    if not math.isfinite(cash*fx) or cash <= 0:
        raise ValueError("체결대금과 실제 수수료·환율을 확인하세요.")
    memo = _memo(body.get("memo", ""))
    legs = [dict(date=day,ticker=ticker,action=body["action"],quantity=quantity,price=price,
            amount_krw=gross*fx,memo=f"[{body['trade_type']}] {memo}".strip(),leg_type="ASSET"),
        dict(date=day,ticker="CASH",action="SELL" if body["action"]=="BUY" else "BUY",quantity=cash,
            price=1.0,amount_krw=cash*fx,memo=f"[자동현금동기화] {ticker} | 실제 수수료 ${fee:.8f}",leg_type="AUTO_CASH")]
    if body["new_deposit"]:
        legs.append(dict(date=day,ticker="CASH",action="BUY",quantity=cash,price=1.0,
            amount_krw=cash*fx,memo=f"[현금]입금 | 신규투자 자동생성 ({ticker})",leg_type="EXTERNAL_CASH"))
    return legs, day, {ticker: (price, day)}


def _trade(con, body):
    from database import create_trade_group, mark_portfolio_snapshot_dirty
    note = body.get("action_note")
    legs, day, prices = trade_legs({k:v for k,v in body.items() if k != "action_note"})
    group = create_trade_group(con, legs)
    mark_portfolio_snapshot_dirty(con=con)
    facts = {"trade_group_id": group}
    if "action_note" in body:
        facts["action_note"] = record_trade_note(con, note, day)
    return facts, day, prices


def record_trade_note(con, note, day):
    from platform_ammo_commands import action_values
    from database import save_action_log_in_transaction
    value = action_values(note, attached=True)
    if value["date"] != day:
        raise ValueError("거래와 실행 메모의 날짜가 다릅니다.")
    return save_action_log_in_transaction(con, day, value["suggested_action"], True, value["reason"], value["memo"], record_source="USER_NOTE")


def preview_record(value):
    """Read-only preview for the unchanged v12 TRADE envelope."""
    try:
        _fields(value, ("operation", "body", "expected_state_token"))
        if value["operation"] != "TRADE":
            raise ValueError("지원하는 매매 입력을 선택하세요.")
        with readonly_snapshot() as scope:
            _capability(scope.connection)
            if record_state(scope.connection)["state_token"] != value["expected_state_token"]:
                raise APIError("STALE_RECORD_STATE", "원장이 변경됐습니다. 다시 미리보기하세요.")
            body = value["body"]
            if not isinstance(body, dict):
                raise ValueError("매매 입력 내용을 확인하세요.")
            legs, _, _ = trade_legs({k:v for k,v in body.items() if k != "action_note"})
            if "action_note" in body:
                from platform_ammo_commands import action_values
                note = action_values(body["action_note"], attached=True)
                if note["date"] != body["date"]:
                    raise ValueError("거래와 실행 메모의 날짜가 다릅니다.")
            return {"request": value, "before": None, "after": {"rows": legs}, "scope": "PORTFOLIO",
                    "notice": "체결 수량·실제 수수료·환율과 현금 변화를 확인합니다. 주문을 실행하지 않습니다."}
    except (ValueError, TypeError, OverflowError) as exc:
        raise APIError("INVALID_RECORD", str(exc), 422) from exc


def _cash(con, body):
    from database import save_strategy_cash_reconciliation_in_transaction, mark_portfolio_snapshot_dirty
    from record_taxonomy import CASH_ADJUSTMENTS
    _fields(body, ("date","cash_usd","adjustment_type"), ("memo",))
    if body["adjustment_type"] not in CASH_ADJUSTMENTS:
        raise ValueError("현금 대사 유형을 선택하세요.")
    amount = _number(body["cash_usd"], zero=True)
    result, _, _ = save_strategy_cash_reconciliation_in_transaction(con, body["date"], cash_usd=amount,
        cash_krw=0, settled_cash_available_usd=amount, memo=_memo(body.get("memo","")),
        adjustment_type=body["adjustment_type"], confirmation_source="USER_CONFIRMED")
    mark_portfolio_snapshot_dirty(con=con)
    facts = {key: result[key] for key in ("as_of_date","ledger_before_usd","ledger_after_usd",
        "ledger_adjustment_usd","adjustment_trade_id")}
    return facts, body["date"], None


def _decision(con, body):
    from decision_journal import record_decision_in_transaction
    _fields(body, ("decision_date","intention","timing","topic","thesis"),
        ("ticker","condition","invalidation","alternative","source_ref","source_excerpt","correction_of"))
    # Evidence capture has a separate explicit confirmation/UI contract; no implicit captures here.
    event = record_decision_in_transaction(con, **body)
    return {"event_id": event, "execution_authority": False}, None, None


@service_writer("API")
def record(principal, envelope, *, writes_enabled=False, new_record_guard=None):
    if writes_enabled is not True:
        raise APIError("WRITES_DISABLED", "운영 기록 API는 아직 활성화되지 않았습니다.", 403)
    principal = _principal(principal)
    try:
        _fields(envelope, ("request_id","operation","expected_state_token","confirmed","body"))
        request_id = _request_id(envelope["request_id"])
        if envelope["confirmed"] is not True or envelope["operation"] not in ("TRADE","CASH","DECISION"):
            raise ValueError("기록 내용과 유형을 명시 확인하세요.")
        token = envelope["expected_state_token"]
        if not isinstance(token,str) or not re.fullmatch(r"[0-9a-f]{64}", token):
            raise ValueError("조회 시점의 원장 확인값이 필요합니다.")
        request_hash = digest(envelope)
        if len(canonical(envelope).encode("utf-8")) > 65536:
            raise ValueError("기록 요청 크기를 줄이세요.")
    except (ValueError, TypeError, OverflowError) as exc:
        raise APIError("INVALID_RECORD", str(exc), 422) from exc
    from decision_journal import _write_session
    try:
        with _write_session() as con:
            if not _capability(con)["record_receipts_available"]:
                raise APIError("OPTIONAL_MIGRATION_REQUIRED", "기록 API용 선택 이관이 필요합니다.", 503)
            previous = _receipt(con, principal, request_id)
            if previous:
                if previous[:2] != (envelope["operation"],request_hash):
                    raise APIError("REQUEST_ID_REUSED", "같은 요청 ID의 내용이 다릅니다. 저장 확인서를 먼저 확인하세요.")
                return {"receipt": previous[2], "replayed": True, "refresh": {"status": "NOT_RETRIED"}}
            # Replays above never mutate. A new operation must pass admission inside
            # the writer transaction; installed API_ONLY cannot omit the guard.
            guard = new_record_guard
            if guard is None:
                from write_authority import policy
                if policy() != "LEGACY":
                    from record_admission import deny_new_record
                    guard = deny_new_record
            if guard is not None:
                guard(con)
            if record_state(con)["state_token"] != token:
                raise APIError("STALE_RECORD_STATE", "PC 또는 다른 화면에서 기록이 바뀌었습니다. 최신 자료를 보고 다시 확인하세요.")
            operation = envelope["operation"]
            facts, changed_day, prices = {"TRADE":_trade,"CASH":_cash,"DECISION":_decision}[operation](con,envelope["body"])
            receipt = {"contract":"chronos.platform.record.v1", "request_id":request_id,
                "operation":operation,"request_sha256":request_hash,
                "request":envelope,
                "recorded_at":datetime.now(timezone.utc).isoformat(),"saved":True,
                "record_state_after":record_state(con),"facts":facts,
                "derived_state_at_commit":"NOT_REQUIRED" if operation=="DECISION" else "PENDING_REFRESH"}
            con.execute("INSERT INTO platform_record_receipt VALUES(?,?,?,?,?,?,?)",
                (principal,request_id,operation,request_hash,receipt["recorded_at"],canonical(receipt),digest(receipt)))
            track_effect = _capability(con)['record_effects_available']
            if track_effect:
                from platform_effects import record_effect
                initial = ({'status': 'complete', 'scope': 'NONE', 'reason': 'NOT_REQUIRED'} if operation == 'DECISION'
                           else {'status': 'pending', 'scope': 'PORTFOLIO', 'reason': 'DERIVED_REFRESH_PENDING'})
                record_effect(con, principal, request_id, initial['status'], initial)
            if guard is not None:
                guard(con)  # Expiry/failure during the mutation rolls back facts AND receipt.
    except (ValueError, TypeError, OverflowError) as exc:
        raise APIError("INVALID_RECORD", str(exc), 422) from exc
    # No refresh until ledger + receipt COMMIT succeeds. Never turn this into a failed save.
    refresh = {"status":"NOT_REQUIRED"}
    if changed_day:
        if track_effect:
            from platform_effects import automatic_record_refresh
            return {'receipt': receipt, 'replayed': False,
                    'refresh': automatic_record_refresh(principal, request_id, changed_day, prices)}
        try:
            from analyzers.mutation_sync import synchronize_portfolio_dependents
            refreshed = synchronize_portfolio_dependents(changed_day, executed_prices=prices)
            complete = refreshed.get("status") == "complete"
            refresh = {"status":"complete" if complete else "partial",
                "reason":"DERIVED_REFRESH_COMPLETE" if complete else "DERIVED_REFRESH_INCOMPLETE"}
        except Exception:
            refresh = {"status":"partial", "reason":"DERIVED_REFRESH_FAILED"}
    return {"receipt":receipt,"replayed":False,"refresh":refresh}

"""DB-only ammo lifecycle and user action notes; no orders or implicit funding."""
import json
import re
from datetime import datetime
from zoneinfo import ZoneInfo

import platform_api_core as core

COMMANDS = frozenset({"AMMO_CYCLE_OPEN", "AMMO_CYCLE_SUPPLEMENT", "AMMO_CYCLE_CLOSE", "ACTION_NOTE_RECORD"})


def _rows(con, sql, values=()):
    cur = con.execute(sql, values)
    return [dict(zip([c[0] for c in cur.description], row)) for row in cur.fetchall()]


def cycle_state(con, cycle_id=None):
    rows = _rows(con, "SELECT * FROM deep_buy_ammo_cycle WHERE " + ("cycle_id=?" if cycle_id else "status='ACTIVE'"),
                 (cycle_id,) if cycle_id else ())
    if len(rows) > 1:
        raise core.APIError("AMMO_INTEGRITY", "활성 자금 사이클을 확인하세요.", 503)
    cycle = rows[0] if rows else None
    events = _rows(con, "SELECT * FROM deep_buy_ammo_event WHERE cycle_id=? ORDER BY approved_at,event_id", (cycle["cycle_id"],)) if cycle else []
    return {"cycle": cycle, "events": events}


def _cycle_head(con):
    return core.digest(_rows(con, "SELECT cycle_id,status,snapshot_hash,closed_at,close_reason FROM deep_buy_ammo_cycle ORDER BY cycle_id"))


def _model(state):
    from analyzers.deep_buy_ammo import TRANCHES, verify_ammo_snapshot
    row = state["cycle"]
    if row is None:
        return None
    model = {**row, "schema_version": "deep_buy_ammo_snapshot.v1", "evidence": json.loads(row["evidence_json"]),
             "tranche_fractions": dict(TRANCHES), "settled_cash_added_separately": False}
    if not verify_ammo_snapshot(model)["valid"]:
        raise ValueError("현재 사이클의 초기 스냅샷 무결성을 확인하세요. 종료 후 최신 근거로 다시 승인할 수 있습니다.")
    return model


def cash_basis(con):
    """Read the same authoritative cash accounting without opening another connection."""
    from database import (load_authoritative_portfolio_snapshot, load_cash_ledger_evidence,
                          load_latest_strategy_cash_reconciliation, get_trade_revision, validate_kst_iso_date)
    from analyzers.cash_accounting import build_cash_accounting_for_market_values
    from analyzers.deep_buy_ammo import is_valid_portfolio_revision
    auth = load_authoritative_portfolio_snapshot(connection=con)
    if (not auth.get("found") or auth.get("dirty") or not auth.get("integrity_ok")
            or not is_valid_portfolio_revision(auth.get("source_revision"))
            or auth["source_revision"] != get_trade_revision(con=con)):
        raise core.APIError("AMMO_BASIS_NOT_READY", "권위 보유 자료를 갱신한 뒤 자금 사이클을 승인하세요.", 409)
    day = validate_kst_iso_date(auth["date"], field_name="ammo portfolio date")
    cash = load_cash_ledger_evidence(connection=con)
    reconciliation = load_latest_strategy_cash_reconciliation(connection=con)
    values = {r["ticker"]: r["market_value_usd"] for r in auth["daily_rows"]}
    view = build_cash_accounting_for_market_values(values, portfolio_date=day, reconciliation=reconciliation, evidence=cash)
    if view["cash_equiv"].get("valid") is not True or view["status"].get("accounting_ready") is not True:
        raise core.APIError("AMMO_BASIS_NOT_READY", "현금 회계와 현금성 자산 근거를 먼저 확인하세요.", 409)
    amount = core._number(view["cash_equiv"]["cash_equiv_value_usd"], zero=True)
    evidence = {"portfolio": auth, "cash": cash, "reconciliation": reconciliation}
    return {"cash_equiv_usd": round(amount, 2), "portfolio_revision": auth["source_revision"], "as_of_date": day,
            "cash_reconciliation_date": view["status"].get("latest_cash_event_date") or day,
            "basis_sha256": core.digest(evidence)}


def plan_reference(body):
    plan_id, plan_hash = body.get("source_plan_id"), body.get("source_plan_hash")
    plan_id = core._memo(plan_id) if plan_id is not None else ""
    plan_hash = core._memo(plan_hash) if plan_hash is not None else ""
    if bool(plan_id) != bool(plan_hash):
        raise ValueError("계획 ID와 해시는 함께 입력하세요.")
    if plan_hash and not re.fullmatch(r"[0-9a-f]{64}", plan_hash):
        raise ValueError("원래 계획의 64자리 해시를 확인하세요.")
    return plan_id or None, plan_hash or None


def candidate(con, *, defensive_sale_net_usd=0, source_plan_id=None, source_plan_hash=None):
    from analyzers.deep_buy_ammo import build_ammo_snapshot
    sale = core._number(defensive_sale_net_usd, zero=True)
    plan_id, plan_hash = plan_reference(dict(source_plan_id=source_plan_id, source_plan_hash=source_plan_hash))
    if sale > 0 and not plan_id:
        raise ValueError("승인 매도 순대금에는 원래 계획 ID·해시가 필요합니다.")
    basis = cash_basis(con)
    snap = build_ammo_snapshot(**{k: v for k, v in basis.items() if k != "basis_sha256"},
        defensive_sale_net_usd=sale, source_plan_id=plan_id, source_plan_hash=plan_hash,
        evidence={"cash_basis_sha256": basis["basis_sha256"], "cash_equiv_valid": True,
                  "settled_cash_added_separately": False, "source_plan_reference_status": "USER_APPROVED_REFERENCE_NOT_RECOMPUTED"})
    return snap


def read_ammo(query):
    try:
        core._fields(query, (), ("defensive_sale_net_usd", "source_plan_id", "source_plan_hash"))
        sale = query.get("defensive_sale_net_usd", "0")
        if not isinstance(sale, str) or not sale.strip():
            raise ValueError("승인 매도 순대금을 확인하세요.")
        with core.readonly_snapshot() as scope:
            con = scope.connection
            core._capability(con)
            state = cycle_state(con)
            result = {"record_state": core.record_state(con), "value": state,
                      "cycle_head_sha256": _cycle_head(con), "candidate": None, "candidate_error": None}
            if state["cycle"]:
                result.update(target={"kind": "AMMO_CYCLE", "cycle_id": state["cycle"]["cycle_id"]}, target_sha256=core.digest(state))
                try:
                    _model(state)
                    result["active_snapshot_valid"] = True
                except (ValueError, TypeError, KeyError):
                    result["active_snapshot_valid"] = False
            else:
                result.update(target={"kind": "NEW"}, target_sha256=None)
                try:
                    result["candidate"] = candidate(con, defensive_sale_net_usd=float(sale),
                        source_plan_id=query.get("source_plan_id"), source_plan_hash=query.get("source_plan_hash"))
                except core.APIError as exc:
                    result["candidate_error"] = {"code": exc.code, "message": str(exc)}
            return result
    except (ValueError, TypeError, OverflowError) as exc:
        raise core.APIError("INVALID_QUERY", str(exc), 422) from exc


def action_values(body, *, attached=False):
    core._fields(body, ("date", "suggested_action", "executed"), ("reason", "memo"))
    from database import validate_kst_iso_date
    if type(body["executed"]) is not bool or (attached and body["executed"] is not True):
        raise ValueError("거래와 함께 남기는 메모는 실제 실행 기록이어야 합니다.")
    value = {**body, "date": validate_kst_iso_date(body["date"], field_name="action note date")}
    for key in ("suggested_action", "reason", "memo"):
        value[key] = core._memo(body.get(key, ""))
    if not value["suggested_action"]:
        raise ValueError("검토한 행동 원문을 입력하세요.")
    return value


def prepare(con, command, target, body):
    from analyzers.deep_buy_ammo import verify_ammo_snapshot, TRANCHES
    if command not in COMMANDS:
        raise ValueError("지원하지 않는 자금·메모 명령입니다.")
    plan = {"scope": "POLICY", "day": None, "prices": None, "reason": ""}
    if command == "ACTION_NOTE_RECORD":
        if target != {"kind": "NEW"}:
            raise ValueError("실행 메모는 신규 기록으로 추가하세요.")
        value = action_values(body)
        plan.update(before={"action_note": None}, after={"action_note": value}, scope="NONE", reason=value["reason"])
        return plan
    if command == "AMMO_CYCLE_OPEN":
        if target != {"kind": "NEW"}:
            raise ValueError("새 자금 사이클을 선택하세요.")
        core._fields(body, ("snapshot", "expected_portfolio_revision", "expected_cycle_head_sha256", "approved"))
        if not isinstance(body["snapshot"], dict):
            raise ValueError("서버 자금 스냅샷을 먼저 조회하세요.")
        snap = dict(body["snapshot"])
        for key in ("cash_equiv_usd", "defensive_sale_net_usd", "initial_ammo_usd"):
            snap[key] = core._number(snap.get(key), zero=True)
        if body["approved"] is not True or not verify_ammo_snapshot(snap)["valid"]:
            raise ValueError("서버가 준비한 초기 자금과 고정 분모 승인을 확인하세요.")
        if cycle_state(con)["cycle"] is not None or _cycle_head(con) != body["expected_cycle_head_sha256"]:
            raise core.APIError("STALE_TARGET", "자금 사이클이 변경됐습니다. 다시 조회하세요.")
        if type(body["expected_portfolio_revision"]) is not int or body["expected_portfolio_revision"] != snap["portfolio_revision"]:
            raise ValueError("자금 분모의 보유 revision을 확인하세요.")
        expected = candidate(con, defensive_sale_net_usd=snap["defensive_sale_net_usd"],
                             source_plan_id=snap.get("source_plan_id"), source_plan_hash=snap.get("source_plan_hash"))
        allowed = set(expected)
        if set(snap) != allowed or not re.fullmatch(r"ammo_[0-9a-f]{20}", str(snap["cycle_id"])):
            raise ValueError("서버 자금 스냅샷의 필드를 확인하세요.")
        if cycle_state(con, snap["cycle_id"])["cycle"] is not None:
            raise core.APIError("STALE_TARGET", "이미 사용한 사이클 ID입니다. 다시 조회하세요.")
        for key in allowed - {"cycle_id", "approved_at", "snapshot_hash"}:
            if snap[key] != expected[key] or (isinstance(expected[key], bool) and type(snap[key]) is not bool):
                raise core.APIError("STALE_TARGET", "현금·보유 근거 또는 초기 분모가 변경됐습니다. 다시 조회하세요.")
        if snap.get("tranche_fractions") != TRANCHES or snap.get("settled_cash_added_separately") is not False:
            raise ValueError("기존 고정 분모 계약을 확인하세요.")
        plan.update(before=cycle_state(con), after={"cycle": snap, "events": []}, snapshot=snap)
        return plan
    if target.get("kind") != "AMMO_CYCLE":
        raise ValueError("현재 자금 사이클을 선택하세요.")
    before = cycle_state(con, target["cycle_id"])
    if before["cycle"] is None or before["cycle"]["status"] != "ACTIVE":
        raise core.APIError("STALE_TARGET", "활성 자금 사이클이 바뀌었습니다. 다시 조회하세요.")
    if command == "AMMO_CYCLE_CLOSE":
        from record_taxonomy import AMMO_CLOSE_REASONS
        core._fields(body, ("reason",))
        if not isinstance(body["reason"], str) or body["reason"] not in AMMO_CLOSE_REASONS:
            raise ValueError("정본 사이클 종료 사유를 선택하세요.")
        after = {"cycle": {**before["cycle"], "status": "CLOSED", "close_reason": body["reason"]}, "events": before["events"]}
        plan.update(before=before, after=after, reason=body["reason"])
        return plan
    core._fields(body, ("amount_usd", "approved"), ("source_plan_id", "source_plan_hash", "memo"))
    _model(before)
    if body["approved"] is not True:
        raise ValueError("보충금을 최초 분모와 분리하는 승인을 확인하세요.")
    plan_id, plan_hash = plan_reference(body)
    event = {"cycle_id": target["cycle_id"], "event_type": "SUPPLEMENTAL_AMMO", "amount_usd": core._number(body["amount_usd"]),
             "source_plan_id": plan_id, "source_plan_hash": plan_hash, "memo": core._memo(body.get("memo", ""))}
    plan.update(before=before, after={"cycle": before["cycle"], "events": [*before["events"], event]}, event=event, reason=event["memo"])
    return plan


def apply(con, command, target, plan):
    from database import save_deep_buy_ammo_cycle, add_deep_buy_ammo_event, close_deep_buy_ammo_cycle, save_action_log_in_transaction
    from analyzers.deep_buy_ammo import snapshot_hash
    if not con.in_transaction:
        raise ValueError("owning transaction required")
    if command == "ACTION_NOTE_RECORD":
        value = plan["after"]["action_note"]
        facts = save_action_log_in_transaction(con, value["date"], value["suggested_action"], value["executed"], value["reason"], value["memo"], record_source="USER_NOTE")
        return facts, {"action_note": facts}
    if command == "AMMO_CYCLE_OPEN":
        snap = dict(plan["snapshot"])
        snap["approved_at"] = datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds")
        snap["snapshot_hash"] = snapshot_hash(snap)
        save_deep_buy_ammo_cycle(con, snap)
        cycle_id = snap["cycle_id"]
        facts = {"cycle_id": cycle_id, "snapshot_hash": snap["snapshot_hash"], "initial_ammo_usd": snap["initial_ammo_usd"]}
    elif command == "AMMO_CYCLE_SUPPLEMENT":
        facts = add_deep_buy_ammo_event(con, **plan["event"], evidence={"approved_in": "platform_api", "initial_denominator_changed": False})
        cycle_id = target["cycle_id"]
    elif command == "AMMO_CYCLE_CLOSE":
        if not close_deep_buy_ammo_cycle(con, cycle_id=target["cycle_id"], reason=plan["reason"]):
            raise ValueError("사이클 종료가 확인되지 않았습니다.")
        cycle_id = target["cycle_id"]
        facts = {"cycle_id": cycle_id, "close_reason": plan["reason"]}
    else:
        raise ValueError("지원하지 않는 명령입니다.")
    return {**facts, "orders_enabled": False}, cycle_state(con, cycle_id)

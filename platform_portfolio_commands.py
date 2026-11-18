"""Explicit management commands; pure previews and transaction-joining adapters."""
import json
import math
import re

import platform_api_core as core
import platform_ammo_commands as ammo
import platform_decision_commands as decisions
import platform_observation_commands as observations
import platform_period_commands as periods
import platform_external_commands as external
import platform_startpoint_commands as startpoints

PORTFOLIO_COMMANDS = frozenset({"TRADE_GROUP_REVISE", "TRADE_GROUP_VOID", "SATELLITE_METADATA_SET",
                                "SATELLITE_TRADE_RECORD", "CHECKPOINT_SET", "CHECKPOINT_REMOVE"})
COMMANDS = PORTFOLIO_COMMANDS | ammo.COMMANDS | decisions.COMMANDS | observations.COMMANDS | periods.COMMANDS | external.COMMANDS | startpoints.COMMANDS
TRADE_COLUMNS = "id,date,ticker,action,quantity,price,amount_krw,memo,trade_group_id,leg_type"


def _rows(con, sql, values=()):
    cur = con.execute(sql, values)
    return [dict(zip([c[0] for c in cur.description], row)) for row in cur.fetchall()]


def ticker(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Z][A-Z0-9.-]{0,11}", value) or value in {"CASH", "CASH_EQUIV"}:
        raise ValueError("자산 티커를 확인하세요.")
    return value


def validate_target(target):
    from database import validate_kst_iso_date
    if not isinstance(target, dict):
        raise ValueError("관리 대상을 선택하세요.")
    kind = target.get("kind")
    if isinstance(kind, str) and kind in startpoints.TARGETS:
        return startpoints.validate_target(target)
    if isinstance(kind, str) and kind in periods.TARGETS:
        return periods.validate_target(target)
    if isinstance(kind, str) and kind in observations.TARGETS:
        return observations.validate_target(target)
    fields = {"NEW": (), "TRADE_GROUP": ("trade_group_id",), "LEGACY_TRADE": ("trade_id",),
              "TICKER": ("ticker",), "TICKER_DATE": ("ticker", "as_of_date"), "AMMO_CYCLE": ("cycle_id",), "DECISION_EVENT": ("event_id",)}
    if not isinstance(kind, str) or kind not in fields:
        raise ValueError("지원하는 관리 대상을 선택하세요.")
    core._fields(target, ("kind", *fields[kind]))
    if kind == "TRADE_GROUP" and (not isinstance(target["trade_group_id"], str)
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", target["trade_group_id"])):
        raise ValueError("거래 그룹을 선택하세요.")
    if kind == "LEGACY_TRADE" and (type(target["trade_id"]) is not int or target["trade_id"] <= 0):
        raise ValueError("기존 거래를 선택하세요.")
    if kind == "AMMO_CYCLE" and (not isinstance(target["cycle_id"], str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", target["cycle_id"])):
        raise ValueError("자금 사이클을 선택하세요.")
    if kind == "DECISION_EVENT":
        decisions.event_id(target["event_id"])
    if "ticker" in target:
        ticker(target["ticker"])
    if kind == "TICKER_DATE":
        validate_kst_iso_date(target["as_of_date"], field_name="position checkpoint date")
    return kind


def snapshot(con, target):
    """The hash includes raw stored values, never inferred memo-based associations."""
    kind = validate_target(target)
    if kind == "NEW":
        return None
    if kind in startpoints.TARGETS:
        return startpoints.snapshot(con, target)
    if kind in periods.TARGETS:
        return periods.snapshot(con, target)
    if kind in observations.TARGETS:
        return observations.snapshot(con, target)
    if kind == "DECISION_EVENT":
        return decisions.detail(con, target["event_id"])
    if kind == "AMMO_CYCLE":
        value = ammo.cycle_state(con, target["cycle_id"])
        if value["cycle"] is None:
            raise core.APIError("TARGET_NOT_FOUND", "선택한 자금 사이클이 없습니다.", 404)
        return value
    if kind in {"TRADE_GROUP", "LEGACY_TRADE"}:
        clause, value = (("trade_group_id=?", target["trade_group_id"]) if kind == "TRADE_GROUP"
                         else ("id=? AND (trade_group_id IS NULL OR trade_group_id='')", target["trade_id"]))
        rows = _rows(con, f"SELECT {TRADE_COLUMNS} FROM trades WHERE {clause} ORDER BY id", (value,))
        if not rows:
            raise core.APIError("TARGET_NOT_FOUND", "선택한 거래가 없습니다. 목록을 새로 조회하세요.", 404)
        return {"rows": rows}
    if kind == "TICKER":
        rows = _rows(con, "SELECT * FROM satellite_asset_metadata WHERE ticker=?", (target["ticker"],))
        head = con.execute("SELECT COUNT(*),MAX(id) FROM satellite_asset_metadata_history WHERE ticker=?",
                           (target["ticker"],)).fetchone()
        return {"metadata": rows[0] if rows else None, "history_head": head}
    rows = _rows(con, "SELECT * FROM position_checkpoint WHERE ticker=? AND as_of_date=?",
                 (target["ticker"], target["as_of_date"]))
    return {"checkpoint": rows[0] if rows else None}


def _reason(body):
    value = core._memo(body.get("reason", ""))
    if not value:
        raise ValueError("변경·취소 사유를 입력하세요.")
    return value


def _trade_rows(before, kind, *, revise=False):
    """Refuse ambiguous/malformed groups rather than deleting or guessing any legs."""
    rows = before["rows"]
    if kind == "LEGACY_TRADE":
        row = rows[0]
        if row["leg_type"] in {"RECONCILIATION", "RECONCILIATION_EXTERNAL", "AUTO_CASH"}:
            raise ValueError("대사·연결 현금은 새 대사 또는 자산 그룹에서 정정하세요.")
        if revise and row["ticker"] == "CASH":
            raise ValueError("기존 단일 현금행은 취소 후 별도 현금 사건으로 기록하세요.")
        return rows
    from database import validated_trade_legs
    validated_trade_legs(rows)
    if any(r["leg_type"] in {"RECONCILIATION", "RECONCILIATION_EXTERNAL"} for r in rows):
        raise ValueError("잔고 대사 조정행은 새 대사로 정정하세요.")
    if revise and not any(r["leg_type"] == "ASSET" for r in rows):
        raise ValueError("단독 현금 사건은 취소 후 해당 현금 폼으로 기록하세요.")
    return rows


def metadata_values(con, body):
    from satellite_taxonomy import concentration_group_options, risk_tag_options, canonical_group_code, canonical_risk_tags
    from record_taxonomy import SATELLITE_STATUSES
    from strategy_registry import destination_strategic_tickers
    from database import validate_kst_iso_date
    core._fields(body, ("ticker", "concentration_group", "risk_exposure_tags", "classification_status"),
                 ("external_evaluation_ref", "external_evaluation_asof", "change_note"))
    tk = ticker(body["ticker"])
    if tk in destination_strategic_tickers():
        raise ValueError("정책 자산을 위성으로 재분류할 수 없습니다.")
    before = snapshot(con, {"kind": "TICKER", "ticker": tk})
    current = before["metadata"] or {}
    group, tags, status = body["concentration_group"], body["risk_exposure_tags"], body["classification_status"]
    old_tags = json.loads(current.get("risk_exposure_tags_json") or "[]")
    if (not isinstance(group, str) or group != canonical_group_code(group)
            or group not in concentration_group_options(current.get("concentration_group"))
            or not isinstance(tags, list) or any(not isinstance(tag, str) for tag in tags)
            or len(tags) != len(set(tags)) or any(tag not in risk_tag_options(old_tags) for tag in tags)
            or not isinstance(status, str) or status not in SATELLITE_STATUSES):
        raise ValueError("정본 집중그룹·위험노출·분류 상태를 선택하세요.")
    from satellite_taxonomy import is_concentration_group_evidence
    if status == "CONFIRMED" and not is_concentration_group_evidence(group):
        raise ValueError("확인 완료에는 실제 집중그룹이 필요합니다.")
    asof = body.get("external_evaluation_asof")
    if asof is not None and not isinstance(asof, str):
        raise ValueError("외부 평가 기준일은 날짜 또는 미확인으로 입력하세요.")
    asof = asof or None
    if asof is not None and asof != current.get("external_evaluation_asof"):
        validate_kst_iso_date(asof, field_name="external evaluation date")
    return {"ticker": tk, "concentration_group": group, "risk_exposure_tags": canonical_risk_tags(tags),
            "classification_status": status, "external_evaluation_ref": core._memo(body.get("external_evaluation_ref") if body.get("external_evaluation_ref") is not None else "") or None,
            "external_evaluation_asof": asof, "change_note": core._memo(body.get("change_note") if body.get("change_note") is not None else "")}


def _field_correction(rows, kind, body):
    """Explicit field correction. No implied FX, fee, deposit or memo association."""
    core._fields(body, ("changes", "reason"), ("cash_changes",))
    changes = body["changes"]
    core._fields(changes, (), ("quantity", "price", "amount_krw", "memo"))
    cash_changes = body.get("cash_changes", {})
    core._fields(cash_changes, (), ("AUTO_CASH", "EXTERNAL_CASH"))
    if not changes and not cash_changes:
        raise ValueError("정정할 값을 선택하세요.")
    result = [dict(row) for row in rows]
    asset = next(row for row in result if row["ticker"] != "CASH")
    for key, value in changes.items():
        asset[key] = core._memo(value) if key == "memo" else core._number(value, zero=key == "amount_krw")
    if kind == "LEGACY_TRADE" and cash_changes:
        raise ValueError("그룹 없는 기존 거래에 현금을 추정 연결할 수 없습니다.")
    for leg_type, values in cash_changes.items():
        core._fields(values, ("quantity", "amount_krw"))
        row = next((r for r in result if r["leg_type"] == leg_type), None)
        if row is None:
            raise ValueError("존재하는 연결 현금만 명시 정정할 수 있습니다.")
        row.update(quantity=core._number(values["quantity"]), amount_krw=core._number(values["amount_krw"], zero=True))
    from database import validate_kst_iso_date
    validate_kst_iso_date(asset["date"], field_name="trade date")
    ticker(asset["ticker"])
    if asset["action"] not in {"BUY", "SELL"}:
        raise ValueError("기존 매수·매도 구분을 확인하세요.")
    core._number(asset["quantity"])
    core._number(asset["price"])
    if asset["amount_krw"] is not None:
        core._number(asset["amount_krw"], zero=True)
    if kind == "TRADE_GROUP":
        from database import validated_trade_legs
        validated_trade_legs(result)  # Validate without normalizing untouched raw fields.
    if core.canonical(result) == core.canonical(rows):
        raise ValueError("변경된 값이 없습니다.")
    return result, {asset["ticker"]: (asset["price"], asset["date"])}


def prepare(con, command, target, body):
    if command in startpoints.COMMANDS:
        return startpoints.prepare(con, command, target, body)
    if command in external.COMMANDS:
        return external.prepare(con, command, target, body)
    if command in periods.COMMANDS:
        return periods.prepare(con, command, target, body)
    if command in observations.COMMANDS:
        return observations.prepare(con, command, target, body)
    if command in decisions.COMMANDS:
        return decisions.prepare(con, command, target, body)
    """Read/validate a plan without mutation; used by preview and the final writer."""
    kind = validate_target(target)
    if command in ammo.COMMANDS:
        return ammo.prepare(con, command, target, body)
    allowed = {"TRADE_GROUP_REVISE": {"TRADE_GROUP", "LEGACY_TRADE"},
               "TRADE_GROUP_VOID": {"TRADE_GROUP", "LEGACY_TRADE"},
               "SATELLITE_METADATA_SET": {"TICKER"}, "SATELLITE_TRADE_RECORD": {"NEW"},
               "CHECKPOINT_SET": {"TICKER_DATE"}, "CHECKPOINT_REMOVE": {"TICKER_DATE"}}
    if command not in allowed or kind not in allowed[command]:
        raise ValueError("명령과 관리 대상이 일치하지 않습니다.")
    before = snapshot(con, target)
    plan = {"before": before, "reason": "", "scope": "PORTFOLIO", "prices": None}
    if command in {"TRADE_GROUP_REVISE", "TRADE_GROUP_VOID"}:
        from broker_trade_import import require_unlinked
        require_unlinked(con, before["rows"])
        plan["reason"] = _reason(body)
        rows = _trade_rows(before, kind, revise=command == "TRADE_GROUP_REVISE")
        plan["day"] = min(r["date"] for r in rows)
        if command == "TRADE_GROUP_VOID":
            core._fields(body, ("reason",))
            plan["after"] = {"rows": []}
        elif "changes" in body:
            corrected, prices = _field_correction(rows, kind, body)
            plan.update(after={"rows": corrected}, prices=prices)
        else:
            trade = {k: v for k, v in body.items() if k != "reason"}
            asset = next((r for r in rows if r["ticker"] != "CASH"), rows[0])
            satellite = "[SATELLITE]" in (asset["memo"] or "")
            legs, day, prices = core.trade_legs(trade, satellite=satellite)
            if kind == "LEGACY_TRADE":
                if trade["new_deposit"] or trade["fee_usd"] != 0:
                    raise ValueError("그룹 없는 기존 거래는 해당 행만 정정합니다. 수수료·신규 입금은 연결하지 않습니다.")
                legs = legs[:1]
                legs[0]["leg_type"] = rows[0]["leg_type"]
            plan.update(after={"rows": legs}, day=min(plan["day"], day), prices=prices)
        return plan
    if command.startswith("CHECKPOINT_"):
        required = ("ticker", "as_of_date", "quantity") if command == "CHECKPOINT_SET" else ("ticker", "as_of_date", "reason")
        core._fields(body, required, ("cost_usd", "cost_krw", "note") if command == "CHECKPOINT_SET" else ())
        if body["ticker"] != target["ticker"] or body["as_of_date"] != target["as_of_date"]:
            raise ValueError("보유 기준점 대상과 입력이 다릅니다.")
        if command == "CHECKPOINT_REMOVE":
            plan["reason"] = _reason(body)
            if before["checkpoint"] is None:
                raise core.APIError("TARGET_NOT_FOUND", "삭제할 보유 기준점이 없습니다.", 404)
            value = None
        else:
            value = {**target, "quantity": core._number(body["quantity"], zero=True), "source": "manual",
                     "cost_usd": None, "cost_krw": None, "note": core._memo(body.get("note", ""))}
            value.pop("kind")
            for key in ("cost_usd", "cost_krw"):
                if body.get(key) is not None:
                    value[key] = core._number(body[key], zero=True)
            if value["cost_usd"] is not None and not math.isfinite(value["quantity"] * value["cost_usd"]):
                raise ValueError("보유수량과 USD 평단의 총원가를 확인하세요.")
        plan.update(after={"checkpoint": value}, day=target["as_of_date"])
        return plan
    if command == "SATELLITE_METADATA_SET":
        value = metadata_values(con, body)
        if value["ticker"] != target["ticker"]:
            raise ValueError("분류 대상 티커와 입력이 다릅니다.")
        plan.update(after={"metadata": value}, metadata=value, day=None, scope="POLICY", reason=value["change_note"])
        return plan
    core._fields(body, ("trade", "metadata", "expected_metadata_sha256"))
    value = metadata_values(con, body["metadata"])
    old = snapshot(con, {"kind": "TICKER", "ticker": value["ticker"]})
    if core.digest(old) != body["expected_metadata_sha256"]:
        raise core.APIError("STALE_TARGET", "위성 분류가 변경됐습니다. 다시 조회·확인하세요.")
    trade = body["trade"]
    if not isinstance(trade, dict):
        raise ValueError("위성 거래 내용을 확인하세요.")
    legs, day, prices = core.trade_legs({k:v for k,v in trade.items() if k != "action_note"}, satellite=True)
    if "action_note" in trade:
        note = ammo.action_values(trade["action_note"], attached=True)
        if note["date"] != day:
            raise ValueError("거래와 실행 메모의 날짜가 다릅니다.")
        plan["action_note"] = note
    if value["ticker"] != body["trade"]["ticker"] or body["trade"]["new_deposit"]:
        raise ValueError("위성 거래·분류 티커를 일치시키고 입금은 별도 기록하세요.")
    plan.update(before={"rows": [], **old}, after={"rows": legs, "metadata": value, **({"action_note":plan["action_note"]} if "action_note" in plan else {})}, metadata=value, day=day, prices=prices)
    return plan


def apply(con, command, target, plan):
    if command in startpoints.COMMANDS:
        return startpoints.apply(con, command, target, plan)
    if command in external.COMMANDS:
        return external.apply(con, command, target, plan)
    if command in periods.COMMANDS:
        return periods.apply(con, command, target, plan)
    if command in observations.COMMANDS:
        return observations.apply(con, command, target, plan)
    if command in decisions.COMMANDS:
        return decisions.apply(con, command, target, plan)
    if command in ammo.COMMANDS:
        return ammo.apply(con, command, target, plan)
    from database import create_trade_group, mark_portfolio_snapshot_dirty, upsert_satellite_asset_metadata
    if not con.in_transaction:
        raise ValueError("owning transaction required")
    if command.startswith("TRADE_GROUP_"):
        old = plan["before"]["rows"]
        if command == "TRADE_GROUP_VOID":
            con.executemany("DELETE FROM trades WHERE id=?", [(r["id"],) for r in old])
        else:
            by_type = {r["leg_type"]: r for r in old}
            kept = set()
            for row in plan["after"]["rows"]:
                previous = old[0] if target["kind"] == "LEGACY_TRADE" else by_type.get(row["leg_type"])
                fields = ("date", "ticker", "action", "quantity", "price", "amount_krw", "memo")
                values = tuple(row[k] for k in fields)
                if previous:
                    con.execute("UPDATE trades SET date=?,ticker=?,action=?,quantity=?,price=?,amount_krw=?,memo=? WHERE id=?",
                                (*values, previous["id"]))
                    kept.add(previous["id"])
                else:
                    con.execute("INSERT INTO trades(date,ticker,action,quantity,price,amount_krw,memo,trade_group_id,leg_type) "
                                "VALUES(?,?,?,?,?,?,?,?,?)", (*values, target["trade_group_id"], row["leg_type"]))
            con.executemany("DELETE FROM trades WHERE id=?", [(r["id"],) for r in old if r["id"] not in kept])
        mark_portfolio_snapshot_dirty(con=con)
        after = {"rows": []} if command == "TRADE_GROUP_VOID" else snapshot(con, target)
        return {"target": target, "affected_trade_ids": [r["id"] for r in old]}, after
    if command.startswith("CHECKPOINT_"):
        from analyzers.position_checkpoint import set_checkpoint_in_transaction, delete_checkpoint_in_transaction
        if command == "CHECKPOINT_SET":
            set_checkpoint_in_transaction(con, **plan["after"]["checkpoint"])
        elif not delete_checkpoint_in_transaction(con, target["ticker"], target["as_of_date"]):
            raise ValueError("보유 기준점 삭제가 확인되지 않았습니다.")
        return {"target": target}, snapshot(con, target)
    metadata = upsert_satellite_asset_metadata(con, **plan["metadata"])
    after = snapshot(con, {"kind": "TICKER", "ticker": metadata["ticker"]})
    facts = {"ticker": metadata["ticker"], "classification_status": metadata["classification_status"]}
    if command == "SATELLITE_TRADE_RECORD":
        group = create_trade_group(con, plan["after"]["rows"])
        mark_portfolio_snapshot_dirty(con=con)
        facts["trade_group_id"] = group
        if plan.get("action_note"):
            facts["action_note"] = core.record_trade_note(con, plan["action_note"], plan["day"])
        after.update(snapshot(con, {"kind": "TRADE_GROUP", "trade_group_id": group}))
        if "action_note" in facts:
            after["action_note"] = facts["action_note"]
    return facts, after


def read_target(target):
    with core.readonly_snapshot() as scope:
        con = scope.connection
        core._capability(con)
        value = snapshot(con, target)
        result = {"target": target, "value": value, "target_sha256": core.digest(value), "record_state": core.record_state(con)}
        if target["kind"] in periods.TARGETS:
            result.update(periods.read_context(con, target))
        if target["kind"] == "DECISION_EVENT":
            result["active_links_sha256"] = decisions.journal.digest(value["active_trade_links"])
        if target["kind"] == "TICKER":
            from satellite_taxonomy import concentration_group_options, concentration_group_option_label, risk_tag_options, risk_tag_option_label
            current = value["metadata"] or {}
            tags = json.loads(current.get("risk_exposure_tags_json") or "[]")
            result["groups"] = [{"code": v, "label": concentration_group_option_label(v)} for v in concentration_group_options(current.get("concentration_group"))]
            result["risk_tags"] = [{"code": v, "label": risk_tag_option_label(v)} for v in risk_tag_options(tags)]
        return result


def list_trades(query):
    """Bounded, stable ledger paging. A returned item always identifies an entire group."""
    from database import validate_kst_iso_date
    try:
        core._fields(query, (), ("ticker", "start", "end", "offset"))
        offset = query.get("offset", "0")
        if not isinstance(offset, str) or not offset.isdecimal() or int(offset) > 200000:
            raise ValueError("원장 페이지를 확인하세요.")
        clauses, args = [], []
        if query.get("ticker"):
            tk = query["ticker"]
            if tk != "CASH":
                ticker(tk)
            clauses.append("t.ticker=?"); args.append(tk)
        for name, sign in (("start", ">="), ("end", "<=")):
            if query.get(name):
                clauses.append(f"t.date{sign}?")
                args.append(validate_kst_iso_date(query[name], field_name="ledger date"))
        if query.get("start") and query.get("end") and query["start"] > query["end"]:
            raise ValueError("조회 시작일과 종료일을 확인하세요.")
        # Select a representative, without excluding its linked legs from the target.
        clauses.append("(t.trade_group_id IS NULL OR t.trade_group_id='' OR t.id=(SELECT x.id FROM trades x WHERE x.trade_group_id=t.trade_group_id ORDER BY CASE WHEN x.leg_type='ASSET' THEN 0 ELSE 1 END,x.id LIMIT 1))")
        with core.readonly_snapshot() as scope:
            con = scope.connection
            core._capability(con)
            where = " AND ".join(clauses)
            total = con.execute("SELECT COUNT(*) FROM trades t WHERE " + where, args).fetchone()[0]
            rows = _rows(con, f"SELECT {','.join('t.'+c for c in TRADE_COLUMNS.split(','))} FROM trades t WHERE {where} ORDER BY t.date DESC,t.id DESC LIMIT 50 OFFSET ?", (*args, int(offset)))
            items = []
            for row in rows:
                target = ({"kind": "TRADE_GROUP", "trade_group_id": row["trade_group_id"]} if row["trade_group_id"]
                          else {"kind": "LEGACY_TRADE", "trade_id": row["id"]})
                value = snapshot(con, target)
                items.append({"target": target, "value": value, "target_sha256": core.digest(value)})
            return {"items": items, "matched_count": total, "offset": int(offset), "limit": 50,
                    "next_offset": int(offset)+50 if total > int(offset)+50 else None,
                    "record_state": core.record_state(con)}
    except (ValueError, TypeError, OverflowError) as exc:
        raise core.APIError("INVALID_QUERY", str(exc), 422) from exc


def preview(value):
    try:
        core._fields(value, ("command", "target", "body", "expected_state_token", "expected_target_sha256"))
        with core.readonly_snapshot() as scope:
            con = scope.connection
            core._capability(con)
            if core.record_state(con)["state_token"] != value["expected_state_token"]:
                raise core.APIError("STALE_RECORD_STATE", "원장이 변경됐습니다. 다시 조회·확인하세요.")
            current = snapshot(con, value["target"])
            expected = None if value["target"] == {"kind": "NEW"} else core.digest(current)
            if value["expected_target_sha256"] != expected:
                raise core.APIError("STALE_TARGET", "선택한 대상이 변경됐습니다. 다시 조회·확인하세요.")
            if value["command"] == "BROKER_TOSS_DIVIDEND_DAY_IMPORT":
                from platform_broker_dividends import preview as broker_preview
                return broker_preview(con, value)
            from broker_fx_cash import COMMANDS as fx_commands
            if value['command'] in fx_commands:
                from platform_broker_fx import preview as fx_preview
                return fx_preview(con,value)
            from broker_meritz_settlement import COMMANDS as broker_trade_commands
            from broker_toss_settlement import COMMANDS as toss_trade_commands
            if value["command"] in toss_trade_commands:
                from platform_broker_toss_trades import preview as toss_trade_preview
                return toss_trade_preview(con,value)
            if value["command"] in broker_trade_commands:
                from platform_broker_trades import preview as broker_trade_preview
                return broker_trade_preview(con, value)
            if value["command"] in {"EXTERNAL_CASH_RECORD", "AVAILABLE_CASH_CONFIRM"}:
                if value["target"] != {"kind": "NEW"}:
                    raise ValueError("현금 입력 대상을 확인하세요.")
                from platform_commands import cash_preview
                return {"request": value, **cash_preview(con, value["command"], value["body"])}
            if value["command"] == "DIVIDEND_RECORD":
                if value["target"] != {"kind": "NEW"}:
                    raise ValueError("배당은 새 현금 사건으로 기록하세요.")
                from platform_commands import dividend_values
                dividend = dividend_values(value["body"])
                from broker_dividend_import import guard_manual_dividend
                guard_manual_dividend(con, day=dividend["date"], ticker=dividend["source_ticker"])
                return {"request": value, "before": None, "after": dividend, "scope": "PORTFOLIO",
                        "notice": "실수령 배당을 CASH에 한 번 기록합니다. 미확인 세전 배당·원천세는 미확인으로 보존합니다."}
            plan = prepare(con, value["command"], value["target"], value["body"])
            notice = (startpoints.NOTICE if value["command"] in startpoints.COMMANDS else
                      external.NOTICE if value["command"] in external.COMMANDS else
                      "자동 결산은 저장 자료의 참고 회고이며 현재 전략 판단·계좌 전체 성과 인증이 아닙니다. 사용자 메모와 자동 영역은 서로 보존하고 이전 이력은 변경하지 않습니다."
                      if value["command"] in periods.COMMANDS else
                      "수동 관측 근거와 개인 비용·제약을 명시적으로 저장합니다. 원천 진위·과거 공개시각 인증이나 전략 승격·주문 승인은 아닙니다. 정책 파생 갱신 결과는 저장 확인과 구분합니다."
                      if value["command"] in observations.COMMANDS else
                      "판단·연결·평가 이력을 추가합니다. 과거 원문과 당시 거래를 보존하며 주문·체결·성과 인증은 아닙니다."
                      if value["command"] in decisions.COMMANDS else
                      "사용자 실행 메모만 기록합니다. 주문·체결 인증이나 투자 허가를 만들지 않습니다."
                      if plan["scope"] == "NONE" else
                      "자금 사이클 기록만 변경합니다. 실제 입출금·최초 분모·주문 권한과 구분하세요."
                      if value["command"] in ammo.COMMANDS else
                      "거래·현금·보유·세금·성과 계산에 영향을 줍니다. 과거 판단 연결 원문은 보존됩니다.")
            return {"request": value, "before": plan.get("preview_before", plan["before"]), "after": plan.get("preview_after", plan["after"]), "scope": plan["scope"],
                    "notice": notice}
    except (ValueError, TypeError, OverflowError) as exc:
        raise core.APIError("INVALID_COMMAND", str(exc), 422) from exc

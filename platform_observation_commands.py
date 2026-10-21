"""Manual evidence and personal constraints, within the existing v13 audit/receipt contract."""
import json
import math

import platform_api_core as core
import manual_observations as manual

COMMANDS = frozenset({"MANUAL_OBSERVATION_SET", "USER_CONSTRAINTS_SET"})
TARGETS = {"INDICATOR_DATE", "AS_OF_DATE"}


def validate_target(target):
    from database import validate_kst_iso_date
    kind = target.get("kind")
    if kind not in TARGETS:
        raise ValueError("입력 자료의 대상을 선택하세요.")
    core._fields(target, ("kind", "keyword", "date") if kind == "INDICATOR_DATE" else ("kind", "as_of_date"))
    validate_kst_iso_date(target["date"] if kind == "INDICATOR_DATE" else target["as_of_date"], field_name="input date")
    if kind == "INDICATOR_DATE" and target["keyword"] not in manual.INDICATORS:
        raise ValueError("수동 지표를 선택하세요.")
    return kind


def _rows(con, sql, args=()):
    cur = con.execute(sql, args)
    return [dict(zip([c[0] for c in cur.description], row)) for row in cur.fetchall()]


def snapshot(con, target):
    from database import _USER_CONSTRAINT_KEYS, _USER_CONSTRAINT_MODE_KEYS, load_latest_user_investment_constraints
    from analyzers.user_constraints import normalize_user_constraints
    kind = validate_target(target)
    if kind == "INDICATOR_DATE":
        rows = _rows(con, "SELECT * FROM manual_indicators WHERE date=? AND keyword=?", (target["date"], target["keyword"]))
        state = {"rows": rows}
    else:
        keys = (*_USER_CONSTRAINT_KEYS, *_USER_CONSTRAINT_MODE_KEYS)
        rows = _rows(con, "SELECT * FROM manual_indicators WHERE date=? AND keyword IN (" + ",".join("?" for _ in keys) + ") ORDER BY keyword",
                     (target["as_of_date"], *keys))
        selected = normalize_user_constraints(load_latest_user_investment_constraints(connection=con, as_of_date=target["as_of_date"]))
        # Shared memos are interned to avoid duplicating the same 16K note eighteen times in a bounded audit.
        memos = list(dict.fromkeys(row["memo"] for row in rows))
        compact = [{**row, "memo": memos.index(row["memo"])} for row in rows]
        state = {"rows": compact, "memo_values": memos,
                 "selected_constraints": selected if selected.get("as_of_date") == target["as_of_date"] else None,
                 "effective_constraints": normalize_user_constraints(load_latest_user_investment_constraints(connection=con))}
    # Append-only audit is the durable structured evidence store. No new DDL or overloaded memo.
    command = "MANUAL_OBSERVATION_SET" if kind == "INDICATOR_DATE" else "USER_CONSTRAINTS_SET"
    table = con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='platform_command_audit'").fetchone()
    history = con.execute("SELECT COUNT(*),MAX(rowid) FROM platform_command_audit WHERE object_type=? AND object_key=?",
                          (command, core.canonical(target))).fetchone() if table else (0, None)
    state["history_head"] = history
    state["provenance"] = None
    state["provenance_state"] = "UNVERIFIED_LEGACY"
    if kind == "INDICATOR_DATE" and history[1] is not None:
        stored, sha = con.execute("SELECT after_json,after_sha256 FROM platform_command_audit WHERE rowid=?", (history[1],)).fetchone()
        evidence = json.loads(stored)
        if core.digest(evidence) != sha:
            raise core.APIError("EVIDENCE_MISMATCH", "보관 근거의 무결성 확인이 필요합니다.", 503)
        if evidence["rows_sha256"] == core.digest(rows):
            state["provenance"] = evidence["provenance"]
            state["provenance_state"] = "USER_DECLARED_NOT_SOURCE_VERIFIED"
        else:
            state["provenance_state"] = "CURRENT_ROW_CHANGED"
    return state


def constraints_body(body):
    from analyzers.user_constraints import (COST_FIELDS, RISK_FIELDS, RISK_MODE_OPTIONS, normalize_user_constraints,
        VALUE_RANGES, COST_LABELS, RISK_LABELS, NUMERIC_REQUIRED_MODES)
    core._fields(body, ("as_of_date", "execution_costs", "risk_policy", "risk_modes"), ("memo",))
    core._fields(body["execution_costs"], ("costs_configured", *COST_FIELDS))
    core._fields(body["risk_policy"], RISK_FIELDS, ("observation_only",))
    core._fields(body["risk_modes"], RISK_FIELDS)
    if type(body["execution_costs"]["costs_configured"]) is not bool or body["risk_policy"].get("observation_only", True) is not True:
        raise ValueError("비용 확인 여부와 위험 관찰 경계를 확인하세요.")
    for field in RISK_FIELDS:
        mode = body["risk_modes"][field]
        if not isinstance(mode, str) or mode not in RISK_MODE_OPTIONS[field]:
            raise ValueError("위험·자금 한도 방식을 선택하세요.")
    for section, fields in (("execution_costs", COST_FIELDS), ("risk_policy", RISK_FIELDS)):
        for field in fields:
            value = body[section][field]
            if value is None and section == "risk_policy":
                continue
            if type(value) not in (int, float) or not math.isfinite(value):
                raise ValueError("금액·비율은 유한한 숫자 또는 허용된 미확정 값으로 입력하세요.")
            low, high = VALUE_RANGES[field]
            if not low <= value <= high:
                raise ValueError(f'{(COST_LABELS | RISK_LABELS)[field]}: {low:g} ~ {high:g} 범위를 확인하세요.')
    for field in RISK_FIELDS:
        if body["risk_modes"][field] in NUMERIC_REQUIRED_MODES and body["risk_policy"][field] is None:
            raise ValueError(f"{RISK_LABELS[field]}: 선택한 방식에는 숫자가 필요합니다.")
    return normalize_user_constraints({**body, "found": True, "memo": core._memo(body.get("memo", ""))})


def prepare(con, command, target, body):
    kind = validate_target(target)
    if command not in COMMANDS or kind != ("INDICATOR_DATE" if command == "MANUAL_OBSERVATION_SET" else "AS_OF_DATE"):
        raise ValueError("입력 종류와 대상이 다릅니다.")
    before = snapshot(con, target)
    if kind == "INDICATOR_DATE":
        core._fields(body, ("date", "keyword", "value", "provenance"), ("memo",))
        if body["date"] != target["date"] or body["keyword"] != target["keyword"]:
            raise ValueError("관측값의 대상이 서로 다릅니다.")
        values = {**body, "value": manual.validate_value(body["keyword"], body["value"]),
                  "provenance": manual.provenance(body["provenance"], body["date"]), "memo": core._memo(body.get("memo", ""))}
        after = {"date": body["date"], "keyword": body["keyword"], "value": values["value"],
                 "memo": values["memo"], "provenance": values["provenance"]}
        day = body["date"]
    else:
        if body.get("as_of_date") != target["as_of_date"]:
            raise ValueError("개인 제약 기준일이 서로 다릅니다.")
        values = constraints_body(body)
        after, day = values, body["as_of_date"]
    if len(core.canonical(before)) > 210000 or len(core.canonical(after)) > 210000:
        raise ValueError("기존 자료가 감사 저장 한도를 넘습니다. 원문을 보존한 별도 검토가 필요합니다.")
    return {"before": before, "after": after, "body": values, "scope": "POLICY", "day": day, "prices": None,
            "reason": values["memo"]}


def apply(con, command, target, plan):
    from database import save_manual_in_transaction, save_user_investment_constraints_in_transaction
    values = plan["body"]
    if command == "MANUAL_OBSERVATION_SET":
        save_manual_in_transaction(con, values["date"], values["keyword"], values["value"], values["memo"])
        rows = _rows(con, "SELECT * FROM manual_indicators WHERE date=? AND keyword=?", (values["date"], values["keyword"]))
        after = {**plan["after"], "rows_sha256": core.digest(rows), "evidence_authority": "USER_DECLARED_NOT_SOURCE_VERIFIED"}
        facts = {"target": target, "value": values["value"], "provenance": values["provenance"]}
    else:
        result = save_user_investment_constraints_in_transaction(con, target["as_of_date"],
            execution_costs=values["execution_costs"], risk_policy=values["risk_policy"],
            risk_modes=values["risk_modes"], memo=values["memo"])
        after = {**plan["after"], "row_count": result["row_count"]}
        facts = {"target": target, "row_count": result["row_count"], "automatic_phase_advance": False}
    return {**facts, "execution_authority": False}, after

"""Append-only declared opening candidates, separate from financial/tax ledgers.

The existing v13 audit/receipt is the store. No DDL, invented balance, automatic
activation or performance calculation occurs here.
"""
from datetime import datetime, timezone
import json

import platform_api_core as core
from account_startpoint import review
from research_observations import instant

COMMAND = "ACCOUNT_STARTPOINT_DECLARE"
COMMANDS = frozenset({COMMAND})
TARGETS = {"ACCOUNT_STARTPOINT"}
TARGET = {"kind": "ACCOUNT_STARTPOINT"}
NOTICE = "확인한 달러 계좌 시작점 후보와 근거를 새 버전으로 보관합니다. 거래·현금·보유·세금 원장이나 과거 성과를 변경하지 않습니다."


def now_utc():
    return datetime.now(timezone.utc)


def validate_target(target):
    if target != TARGET:
        raise ValueError("지원하는 달러 계좌 시작점 대상을 선택하세요.")
    return target["kind"]


def snapshot(con, target):
    validate_target(target)
    table = con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='platform_command_audit'").fetchone()
    state = {"history_head": [0, None], "latest": None, "recent_versions": [], "truncated": False}
    if not table:
        return state
    head = con.execute("SELECT COUNT(*),MAX(rowid) FROM platform_command_audit WHERE object_type=? AND object_key=?",
                       (COMMAND, core.canonical(target))).fetchone()
    state["history_head"] = list(head)
    rows = con.execute("SELECT principal,request_id,after_json,after_sha256 FROM platform_command_audit "
                       "WHERE object_type=? AND object_key=? ORDER BY rowid DESC LIMIT 25",
                       (COMMAND, core.canonical(target))).fetchall()
    from platform_commands import find
    for principal, request_id, raw, sha in rows:
        try:
            value = json.loads(raw)
            receipt = find(con, principal, request_id)
            if (core.digest(value) != sha or receipt is None or receipt[0] != COMMAND
                    or value["candidate_sha256"] != core.digest(value["candidate"])
                    or value["review"]["sha256"] != core.digest(value["review"]["payload"])
                    or value["version"] != head[0] - len(state["recent_versions"])):
                raise ValueError("history")
            summary = {"version":value["version"], "request_id":request_id, "recorded_at":receipt[2]["recorded_at"],
                       "candidate_sha256":value["candidate_sha256"], "review_sha256":value["review"]["sha256"],
                       "as_of_date":value["candidate"]["as_of_date"], "nav_usd":value["review"]["payload"]["opening_valuation"]["nav_usd"]}
        except (ValueError, TypeError, KeyError):
            raise core.APIError("EVIDENCE_MISMATCH", "시작점 보관 근거·버전의 무결성 확인이 필요합니다.", 503) from None
        state["recent_versions"].append(summary)
    state["latest"] = state["recent_versions"][0] if rows else None
    state["truncated"] = head[0] > len(rows)
    return state


def prepare(con, command, target, body):
    validate_target(target)
    if command != COMMAND:
        raise ValueError("시작점 보관 명령을 확인하세요.")
    core._fields(body, ("candidate", "reviewed_at", "review_sha256"), ("memo",))
    reviewed = instant(body["reviewed_at"])
    age = (now_utc() - reviewed).total_seconds()
    if age < 0 or age > 3600:
        raise ValueError("시작점 검토 후 1시간 안에 보관하세요. 다시 검토하면 기존 버전은 보존됩니다.")
    result = review(body["candidate"], body["reviewed_at"])
    if result["sha256"] != body["review_sha256"]:
        raise ValueError("검토한 시작점 내용이 바뀌었습니다. 다시 검토하세요.")
    if result["payload"]["state"] != "REVIEWED_DECLARED_STARTPOINT" or result["payload"]["issues"]:
        raise ValueError("보유·현금·미결제·근거와 확인을 모두 갖춘 후보만 보관할 수 있습니다.")
    before = snapshot(con, target)
    memo = core._memo(body.get("memo", ""))
    after = {"version": before["history_head"][0] + 1, "candidate": body["candidate"],
             "candidate_sha256":core.digest(body["candidate"]), "review":result, "reviewed_at":body["reviewed_at"],
             "previous_request_id":before["latest"]["request_id"] if before["latest"] else None,
             "memo":memo, "authority":"USER_DECLARED_NOT_SOURCE_VERIFIED", "document_content_archived":False,
             "financial_ledger_changed":False, "performance_tracking_started":False}
    if len(core.canonical(after).encode("utf-8")) > 120000:
        raise ValueError("시작점 보관 크기를 확인하세요. 일부만 저장하지 않습니다.")
    return {"before":before, "after":after, "body":body, "scope":"NONE", "day":body["candidate"]["as_of_date"],
            "prices":None, "reason":memo}


def apply(con, command, target, plan):
    if not con.in_transaction or command != COMMAND:
        raise ValueError("지정 기록자의 시작점 보관 트랜잭션이 필요합니다.")
    # The owning command executor writes this after-image and receipt atomically.
    after = plan["after"]
    return {"target":target, "version":after["version"], "candidate_sha256":after["candidate_sha256"],
            "source_authenticity_certified":False, "financial_ledger_changed":False,
            "performance_tracking_started":False, "execution_authority":False}, after

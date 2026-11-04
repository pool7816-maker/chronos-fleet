"""Offline connection of an exact reviewed opening to explicit subsequent facts.

No implicit account activation, ledger normalization, prices, fees or flows.
Storage helpers read only the caller's read-only, single-snapshot connection.
"""
from copy import deepcopy

from account_startpoint import review as review_opening
from analyzers.execution_lineage import latest_completed_xnys_session
from analyzers.usd_account_replay import CONTRACT as BOOK_CONTRACT, MAX_SESSIONS
from research_observations import ResearchError, day, digest, encode, instant, keys, read_json

CONTRACT = "chronos.declared_account_followup.v1"
RESULT_CONTRACT = "chronos.declared_account_report.v1"
CONFIRMATIONS = {
    "complete_account_events": "선택 구간의 거래·입출금·배당·분할·비용을 빠짐없이 확인",
    "unadjusted_closes": "각 거래일의 비조정 종가와 명시 기업행사 확인",
    "actual_costs_and_dates": "실제 비용·원천세와 수급권·지급·결제일 확인",
    "end_of_day_flows": "외부 입출금의 일말 배치 가정이 이 구간에 맞는지 확인",
}


def verify_opening(document, reviewed_at):
    keys(document, ("candidate", "review"))
    saved = document["review"]
    keys(saved, ("payload", "sha256"))
    now = instant(reviewed_at)
    if not isinstance(saved["payload"], dict) or "reviewed_at" not in saved["payload"]:
        raise ResearchError("ACCOUNT_REPORT_OPENING_REVIEW")
    original_time = saved["payload"]["reviewed_at"]
    if instant(original_time) > now:
        raise ResearchError("ACCOUNT_REPORT_FUTURE_OPENING_REVIEW")
    recomputed = review_opening(document["candidate"], original_time)
    if recomputed != saved:
        raise ResearchError("ACCOUNT_REPORT_OPENING_CHANGED")
    if saved["payload"]["state"] != "REVIEWED_DECLARED_STARTPOINT" or saved["payload"]["issues"]:
        raise ResearchError("ACCOUNT_REPORT_CONFIRMED_OPENING_REQUIRED")
    return deepcopy(saved["payload"]["initial"])


def template(document, reviewed_at):
    """An incomplete template never supplies a date, zero fee or empty-day fact."""
    verify_opening(document, reviewed_at)
    return {"contract": CONTRACT, "startpoint_review_sha256": document["review"]["sha256"],
            "through_date": None, "sessions": [], "qqq_reference": None,
            "confirmations": {key: False for key in CONFIRMATIONS}}


def review(document, followup, reviewed_at):
    initial = verify_opening(document, reviewed_at)
    keys(followup, ("contract", "startpoint_review_sha256", "through_date", "sessions", "qqq_reference", "confirmations"))
    if (followup["contract"] != CONTRACT or followup["startpoint_review_sha256"] != document["review"]["sha256"]
            or len(encode(followup)) > 4_000_000):
        raise ResearchError("ACCOUNT_REPORT_BINDING_OR_SIZE")
    sessions, checks = followup["sessions"], followup["confirmations"]
    if not isinstance(sessions, list) or len(sessions) > MAX_SESSIONS:
        raise ResearchError("ACCOUNT_REPORT_SESSION_LIMIT")
    keys(checks, CONFIRMATIONS)
    if any(type(value) is not bool for value in checks.values()):
        raise ResearchError("ACCOUNT_REPORT_CONFIRMATION_TYPE")
    issues = []
    if followup["through_date"] is None:
        issues.append({"code": "THROUGH_DATE", "label": "계산 종료 거래일을 확인해 주세요."})
    else:
        end = day(followup["through_date"])
        completed = day(latest_completed_xnys_session(reviewed_at)["latest_completed_session_date"])
        if end <= day(initial["date"]) or end > completed:
            raise ResearchError("ACCOUNT_REPORT_COMPLETED_PERIOD_REQUIRED")
        if sessions and (not isinstance(sessions[-1], dict) or sessions[-1].get("date") != followup["through_date"]):
            raise ResearchError("ACCOUNT_REPORT_THROUGH_DATE_MISMATCH")
    if not sessions:
        issues.append({"code": "SESSIONS", "label": "시작점 다음 거래일부터 종료일까지 사건·가격 자료가 필요합니다."})
    issues.extend({"code": key, "label": label} for key, label in CONFIRMATIONS.items() if not checks[key])
    payload = {"contract": RESULT_CONTRACT, "state": "NEEDS_FOLLOWUP_OR_CONFIRMATION",
               "reviewed_at": reviewed_at, "startpoint_review_sha256": document["review"]["sha256"],
               "startpoint_document_sha256": digest(document), "followup_sha256": digest(followup),
               "from_date": initial["date"], "through_date": followup["through_date"],
               "issues": issues, "account": None, "period_attribution": None, "qqq_comparison": None,
               "qqq_state": "NOT_SUPPLIED" if followup["qqq_reference"] is None else "NOT_CALCULATED",
               "account_return_certified": False, "historical_initial_capital_reconstructed": False,
               "source_authenticity_certified": False, "performance_tracking_started": False,
               "production_connected": False, "db_writes": False,
               "external_network_used": False, "execution_authority": False,
               "limitations": ["확인한 시작점 이후의 제공 자료를 계산하며 과거 전체 계좌 성과를 복원하지 않습니다.",
                               "출처 해시는 참조 결속입니다. 원본 진위·완전성·당시 공개 시각 인증은 아닙니다.",
                               "일말 흐름 수익률·ACT/365 금액가중 수익률·기간 달러 손익을 구분합니다.",
                               "QQQ가 있으면 같은 초기 자본·흐름·평가일을 대조합니다. 같은 비용·100% 매수보유 인증은 아닙니다.",
                               "KRW·세금 원가·종목별 수익률 기여와 실계좌 원장 자동 연결은 별도입니다."]}
    if issues:
        return {"payload": payload, "sha256": digest(payload)}
    spec = {"contract": BOOK_CONTRACT, "currency": "USD",
            "price_basis": "UNADJUSTED_CLOSE_WITH_EXPLICIT_ACTIONS",
            "flow_timing": "END_OF_DAY_AFTER_INTERNAL_EVENTS", "initial": initial, "sessions": deepcopy(sessions)}
    from analyzers.declared_money_weighted_return import review_usd_replay
    from analyzers.usd_period_attribution import _from_validated_replay
    account = review_usd_replay(spec)
    attribution = _from_validated_replay(spec, account["payload"]["replay"])
    reference = followup["qqq_reference"]
    comparison = None
    if reference is not None:
        keys(reference, ("book", "units"))
        from analyzers.usd_account_comparison import ASSUMPTIONS, CONTRACT as PAIR_CONTRACT, compare
        comparison = compare({"contract": PAIR_CONTRACT, "account": spec, "qqq": reference["book"],
                              "benchmark_policy": "DECLARED_QQQ_AND_CASH_PATH",
                              "assumptions": {**ASSUMPTIONS, "qqq_units": reference["units"]}})
    payload.update(state="CALCULATED_DECLARED_PERIOD_REPORT", account=account,
                   period_attribution=attribution, qqq_comparison=comparison,
                   qqq_state="CALCULATED_DECLARED_REFERENCE" if comparison else "NOT_SUPPLIED")
    return {"payload": payload, "sha256": digest(payload)}


def load_stored_opening(con, request_id, reviewed_at):
    """Read one pinned version; never choose latest or mutate the user's ledger."""
    if not con.in_transaction:
        raise ResearchError("ACCOUNT_REPORT_READONLY_SNAPSHOT_REQUIRED")
    from decision_snapshot import capture_read_segment
    # The owner already sets query_only and mode=ro. Reading PRAGMA query_only
    # inside capture would itself violate the existing read-authorizer contract.
    # Capture enforces the same owner and SELECT-only access, without bypassing it.
    with capture_read_segment(con):
        return _read_stored_opening(con, request_id, reviewed_at)


def _read_stored_opening(con, request_id, reviewed_at):
    import re
    if not isinstance(request_id, str) or not re.fullmatch(r"[0-9a-f-]{36}", request_id):
        raise ResearchError("ACCOUNT_REPORT_STORED_REQUEST_ID")
    from platform_startpoint_commands import COMMAND, TARGET
    import platform_api_core as core
    from platform_commands import find
    rows = con.execute("SELECT principal,after_json,after_sha256 FROM platform_command_audit "
                       "WHERE request_id=? AND object_type=? AND object_key=?",
                       (request_id, COMMAND, core.canonical(TARGET))).fetchall()
    if len(rows) != 1:
        raise ResearchError("ACCOUNT_REPORT_STORED_VERSION_NOT_UNIQUE")
    principal, raw, after_sha = rows[0]
    if not isinstance(raw, str) or len(raw.encode("utf-8")) > 120_000:
        raise ResearchError("ACCOUNT_REPORT_STORED_SIZE")
    stored = read_json(raw.encode("utf-8"))
    receipt = find(con, principal, request_id)
    if (receipt is None or receipt[0] != COMMAND or core.digest(stored) != after_sha
            or stored.get("candidate_sha256") != digest(stored.get("candidate"))):
        raise ResearchError("ACCOUNT_REPORT_STORED_INTEGRITY")
    document = {"candidate": stored["candidate"], "review": stored["review"]}
    verify_opening(document, reviewed_at)
    facts = receipt[2]["facts"]
    version = stored.get("version")
    if (type(version) is not int or version < 1 or facts.get("version") != version
            or facts.get("candidate_sha256") != stored["candidate_sha256"]
            or instant(receipt[2]["recorded_at"]) > instant(reviewed_at)):
        raise ResearchError("ACCOUNT_REPORT_STORED_RECEIPT_BINDING")
    return {"document": document, "storage": {"request_id": request_id, "version": version,
            "audit_after_sha256": after_sha, "recorded_at": receipt[2]["recorded_at"]},
            "receipt_integrity_checked": True, "source_authenticity_certified": False}

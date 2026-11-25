"""Protected API-reported Meritz settlements at the existing API boundary."""
from pathlib import Path

import broker_collection_state as state
import broker_meritz_settlement as source
import broker_trade_import as importer
import platform_api_core as core

from installation_paths import DATA_ROOT

CONFIG = DATA_ROOT / "broker-trade-import" / "enrollment.json"
CONTRACT = "chronos.broker_trade_enrollment.v1"


def _load(review_id):
    try:
        source.identifier(review_id)
        state._root(CONFIG.parent, private=True)
        config_raw = state._read_bound(CONFIG, limit=65_536)
        config = state._parse(config_raw)
        _api_config(config)
        from broker_meritz_api_source import load_api_reviews
        reviews, _ = load_api_reviews(config)
        value, source_pin = reviews[review_id]
        return value, source_pin, state._hash(config_raw)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError):
        raise core.APIError("BROKER_TRADE_UNVERIFIED", "검토 등록된 메리츠 결제·USD 차감·RP 근거가 필요합니다.", 409) from None


def _api_config(config):
    if (type(config) is not dict or set(config) != {"contract", "enabled", "source_mode", "account_uuid",
            "account_scope_sha256", "source_identity_sha256", "first_day", "automatic_initial_records"}
            or config["contract"] != CONTRACT or config["enabled"] is not True
            or config["source_mode"] != "API_REPORTED_SETTLEMENT" or type(config["automatic_initial_records"]) is not bool):
        raise ValueError("MERITZ_SETTLEMENT_ENROLLMENT")
    source.identifier(config["account_uuid"])
    source.pin(config["account_scope_sha256"])
    source.pin(config["source_identity_sha256"])
    source.day(config["first_day"])


def read_enrollment():
    state._root(CONFIG.parent, private=True)
    raw = state._read_bound(CONFIG, limit=65_536)
    config = state._parse(raw)
    _api_config(config)
    return config


def list_api_reviews():
    try:
        state._root(CONFIG.parent, private=True)
        config = state._parse(state._read_bound(CONFIG, limit=65_536))
        _api_config(config)
        from broker_meritz_api_source import load_api_reviews
        reviews, rejected = load_api_reviews(config)
        items, recorded = [], 0
        with core.readonly_snapshot() as snapshot:
            con = snapshot.connection
            available = 16 not in core._capability(con)["pending_versions"]
            if available:
                recorded = con.execute("SELECT COUNT(*) FROM broker_trade_version v WHERE account_uuid=? "
                    "AND operation<>'BROKER_MERITZ_TRADE_VOID' AND revision=(SELECT MAX(revision) "
                    "FROM broker_trade_version h WHERE h.account_uuid=v.account_uuid AND h.event_key=v.event_key)",
                    (config["account_uuid"],)).fetchone()[0]
            for key, (value, _) in reviews.items():
                previous = importer.head(con, value["account_uuid"], value["event_key"]) if available else None
                content = core.digest({field: value[field] for field in importer._ECONOMIC})
                if (previous and previous["content_sha256"] == content
                        and previous["source"]["operation"].endswith("VOID") == value["operation"].endswith("VOID")):
                    continue
                items.append({"code": key, "label": f"{value['ticker']} · {value['settlement_day']} API 결제",
                              "command": value["operation"]})
        return {"items": items, "verified": len(reviews), "recorded": recorded, "rejected": rejected}
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
        return {"items": [], "status": "ENROLLMENT_OR_API_EVIDENCE_REQUIRED"}


def prepare(con, command, body, *, preview_only=False):
    if preview_only:
        core._fields(body, ("review_id", "reason"), ("expected_review_sha256",))
    else:
        core._fields(body, ("review_id", "reason", "expected_review_sha256"))
    reason = core._memo(body["reason"])
    if not reason:
        raise ValueError("메리츠 결제 기장·정정·취소 사유를 입력하세요.")
    from broker_trade_import_schema import VERSION
    if VERSION in core._capability(con)["pending_versions"]:
        raise core.APIError("OPTIONAL_MIGRATION_REQUIRED", "메리츠 결제 연결용 선택 이관 16이 필요합니다.", 503)
    verified, source_pin, config_pin = _load(body["review_id"])
    if (command == "BROKER_MERITZ_TRADE_REVISE" and verified["operation"] == "BROKER_MERITZ_TRADE_IMPORT"
            and verified.get("settlement_basis") == source.API_BASIS):
        verified = {**verified, "operation": command}
    if command not in source.COMMANDS or verified["operation"] != command:
        raise ValueError("검토 근거와 기록 유형이 다릅니다.")
    plan = importer.prepare(con, verified, source_sha256=source_pin, reason=reason)
    review_sha = core.digest({"plan": plan["plan_sha256"], "enrollment": config_pin})
    if "expected_review_sha256" in body and body["expected_review_sha256"] != review_sha:
        raise core.APIError("BROKER_TRADE_STALE_REVIEW", "결제 근거 또는 원장이 변경됐습니다. 다시 미리보기하세요.")
    return {"plan": plan, "review_id": body["review_id"], "config_sha256": config_pin, "review_sha256": review_sha}


def require_current(prepared):
    verified, source_pin, config_pin = _load(prepared["review_id"])
    if (prepared["plan"]["source"]["operation"] == "BROKER_MERITZ_TRADE_REVISE"
            and verified["operation"] == "BROKER_MERITZ_TRADE_IMPORT" and verified.get("settlement_basis") == source.API_BASIS):
        verified = {**verified, "operation": "BROKER_MERITZ_TRADE_REVISE"}
    if (verified != prepared["plan"]["source"] or source_pin != prepared["plan"]["source_sha256"]
            or config_pin != prepared["config_sha256"]):
        raise core.APIError("BROKER_TRADE_STALE_REVIEW", "저장 전 결제 근거가 바뀌었습니다. 다시 확인하세요.")


def preview(con, value):
    if value["target"] != {"kind": "NEW"}:
        raise ValueError("등록된 메리츠 사건 근거를 선택하세요.")
    prepared = prepare(con, value["command"], value["body"], preview_only=True)
    return {"request": value, "before": prepared["plan"]["previous"],
            "after": {"settlement": prepared["plan"]["source"], "review_sha256": prepared["review_sha256"]},
            "scope": "PORTFOLIO", "notice": "확인된 USD 사실만 기장합니다. RP는 내부 이동으로 분리하며 원화 세금 기준은 미확인으로 유지합니다."}

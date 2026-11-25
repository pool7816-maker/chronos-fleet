"""Owner-reviewed Toss dividend day bound to a protected enrollment."""

from datetime import date
from pathlib import Path
import uuid

import broker_collection_state as state
import platform_api_core as core


COMMAND = "BROKER_TOSS_DIVIDEND_DAY_IMPORT"
from installation_paths import DATA_ROOT

CONFIG = DATA_ROOT / "broker-dividend-import" / "enrollment.json"
CONTRACT = "chronos.broker_dividend_enrollment.v1"
_FIELDS = {"contract", "enabled", "account_uuid", "account_scope_sha256", "first_day",
           "reviewed_day", "content_sha256", "fx_policy"}
AUTOMATIC_CONTRACT = "chronos.broker_dividend_enrollment.v2"
_AUTOMATIC_FIELDS = {"contract", "enabled", "account_uuid", "account_scope_sha256", "first_day",
                     "automatic_initial_records", "fx_policy"}


def _date(value):
    if type(value) is not str or date.fromisoformat(value).isoformat() != value:
        raise ValueError("BROKER_DIVIDEND_DAY")
    return value


def _enrollment():
    from broker_dividend_import import FX_POLICY

    try:
        CONFIG.lstat()
    except FileNotFoundError:
        raise core.APIError("BROKER_IMPORT_NOT_ENABLED", "토스 배당 원장 연결 설정이 아직 준비되지 않았습니다.", 503) from None
    try:
        state._root(CONFIG.parent, private=True)
        raw = state._read_bound(CONFIG, limit=4096)
        value = state._parse(raw)
        automatic = value.get("contract") == AUTOMATIC_CONTRACT if type(value) is dict else False
        expected = _AUTOMATIC_FIELDS if automatic else _FIELDS
        if (type(value) is not dict or set(value) != expected or value["contract"] not in (CONTRACT, AUTOMATIC_CONTRACT)
                or value["enabled"] is not True or value["fx_policy"] != FX_POLICY
                or str(uuid.UUID(value["account_uuid"])) != value["account_uuid"]
                or (automatic and type(value["automatic_initial_records"]) is not bool)):
            raise ValueError()
        _date(value["first_day"])
        if not automatic and _date(value["reviewed_day"]) < value["first_day"]:
            raise ValueError()
        for key in (("account_scope_sha256",) if automatic else ("account_scope_sha256", "content_sha256")):
            state._pin(value[key])
        return value
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
        raise core.APIError("BROKER_IMPORT_NOT_ENABLED", "토스 배당 원장 연결 설정을 검증할 수 없습니다.", 503) from None


def prepare(con, body, *, preview_only=False):
    from broker_dividend_import import prepare as prepare_day
    from broker_dividend_import_schema import VERSION
    from broker_toss_dividend_source import load_dividend_day
    from schema_migrations import MIGRATIONS

    if preview_only:
        core._fields(body, ("day",), ("expected_review_sha256",))
    else:
        core._fields(body, ("day", "expected_review_sha256"))
    day = _date(body["day"])
    enrolled = _enrollment()
    migration = next(item for item in MIGRATIONS if item.version == VERSION)
    installed = con.execute("SELECT name,checksum FROM schema_migrations WHERE version=?", (VERSION,)).fetchone()
    if installed != (migration.name, migration.checksum):
        raise core.APIError("OPTIONAL_MIGRATION_REQUIRED", "토스 배당 연결의 선택 이관이 필요합니다.", 503)
    automatic = enrolled["contract"] == AUTOMATIC_CONTRACT
    if (not automatic and day != enrolled["reviewed_day"]) or day < enrolled["first_day"]:
        raise core.APIError("BROKER_DAY_NOT_ENROLLED", "검토 범위에 포함된 결제일을 선택하세요.", 422)
    source = load_dividend_day(day, **({"minimum_observations": 1} if automatic else {}))
    if (source["status"] != "READY_FOR_REVIEW" or source["day"] != day or not source["rows"]
            or source["account_scope_sha256"] != enrolled["account_scope_sha256"]
            or (not automatic and source["content_sha256"] != enrolled["content_sha256"])):
        raise core.APIError("BROKER_DAY_UNVERIFIED", "저장한 배당 자료가 검토한 계좌·결제일 내용과 일치하지 않습니다.", 409)
    plan = prepare_day(con, source, account_uuid=enrolled["account_uuid"],
                       first_day=enrolled["first_day"], fx_policy=enrolled["fx_policy"])
    if con.execute("SELECT 1 FROM broker_dividend_day WHERE account_uuid<>? LIMIT 1",
                   (enrolled["account_uuid"],)).fetchone():
        raise core.APIError("BROKER_DAY_UNVERIFIED", "원장에 연결된 영구 계좌 등록을 유지하세요.", 409)
    if plan["previous"] is not None:
        raise core.APIError("BROKER_DAY_ALREADY_RECORDED", "이 결제일은 이미 반영했습니다. 기존 확인서를 조회하세요.", 409)
    review_sha = core.digest({"plan_sha256": plan["plan_sha256"], "enrollment": enrolled})
    if "expected_review_sha256" in body and state._pin(body["expected_review_sha256"]) != review_sha:
        raise core.APIError("BROKER_DAY_UNVERIFIED", "배당 자료가 달라졌습니다. 미리보기부터 확인하세요.", 409)
    prepared = {"plan": plan, "enrollment": enrolled, "review_sha256": review_sha,
                "collection_pointer_sha256": state._pin(source["collection_pointer_sha256"])}
    require_current(prepared)
    return prepared


def require_current(prepared):
    from broker_service_storage import STATE_ROOT

    root = state._root(STATE_ROOT, private=True)
    raw = state._read_pointer(root)
    if (raw is None or state._hash(raw) != prepared["collection_pointer_sha256"]
            or _enrollment() != prepared["enrollment"]):
        raise core.APIError("BROKER_DAY_UNVERIFIED", "수집 결과 또는 연결 설정이 변경됐습니다. 다시 확인하세요.", 409)


def preview(con, value):
    if value["target"] != {"kind": "NEW"}:
        raise ValueError("BROKER_DIVIDEND_TARGET")
    prepared = prepare(con, value["body"], preview_only=True)
    plan = prepared["plan"]
    return {"request": value, "before": None, "after": {"settlement_day": plan["day"], "rows": plan["rows"],
                                                           "review_sha256": prepared["review_sha256"]},
            "scope": "PORTFOLIO",
            "notice": "검토한 결제일의 토스 USD 배당과 증권사 환율을 한 묶음으로 저장합니다."}

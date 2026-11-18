"""Explain source coverage and financial posting independently. No writes/calls."""
from collections import Counter

from broker_collection_plan import HISTORY_DATE_BASIS
from broker_history_reconciliation import KIND_LABELS

MODES = {"CONDITIONAL_AUTO": "근거 충족 시 자동 기장", "OBSERVATION_ONLY": "조회 동기화·금융 기장 검토",
         "CURRENT_BALANCE": "현재 잔액·보유 조회"}
PROVIDERS = {"meritz": "메리츠", "toss": "토스"}
LEDGER_LABELS = {"COMPLETE":"조건을 충족한 기록 처리 완료", "ADMISSION_PENDING":"자동 기장 보류·백업 또는 원천 확인 필요",
                 "REVIEW_REQUIRED":"원장 변경·예외 검토 필요", "NOT_CONFIGURED":"자동 기장 미설정"}


def load():
    from broker_current_portfolio import load_current_portfolio
    from broker_intraday import load as load_intraday
    from broker_pipeline_status import read as pipeline
    from broker_rollforward_store import load_published
    from broker_rollforward_views import _project
    config, generation, current = load_published()
    if generation is None:
        return {"status": "UNAVAILABLE", "financial_complete": False, "types": []}
    coverage, groups, metadata = _project(generation, config, current)
    counts = Counter()
    for resource, values in groups.items():
        for row in values:
            kind = "FX" if resource.endswith(".fx") else row["kind"]
            if kind == "FX" and not resource.endswith(".fx"):
                continue  # the separate FX resource already preserves each currency leg
            counts[(resource.split(".")[0], kind)] += 1
    try:
        intraday = load_intraday(symbols=generation["meritz_symbols"])
        current_day = {k: intraday[k] for k in ("day", "current", "resources")}
        unknown_today = sum(row.get("kind") == "UNKNOWN" for row in intraday["rows"])
        for row in intraday["rows"]:
            fx = row["resource"].endswith(".fx")
            kind = "FX" if fx else row["kind"]
            if kind != "FX" or fx:
                counts[(row["provider"], kind)] += 1
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, AttributeError):
        current_day, unknown_today = {"current": False, "status": "UNAVAILABLE"}, None
    try:
        job = pipeline()
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        job = {"status": "UNAVAILABLE"}
    account = load_current_portfolio()
    try:
        import platform_broker_dividends as dividends
        enrollment = dividends._enrollment() if dividends.CONFIG.is_file() else None
        automatic_dividends = (enrollment is not None and enrollment["contract"] == dividends.AUTOMATIC_CONTRACT
                               and enrollment["automatic_initial_records"] is True)
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, AttributeError):
        automatic_dividends = False
    try:
        import platform_broker_toss_trades as trades
        automatic_trades=trades.CONFIG.is_file() and trades.read_enrollment()['automatic_initial_records'] is True
    except (OSError,ValueError,RuntimeError,KeyError,TypeError,AttributeError):
        automatic_trades=False
    try:
        import platform_broker_fx as fx
        automatic_fx=fx.CONFIG.is_file() and fx.read_enrollment()['automatic_initial_records'] is True
    except (OSError,ValueError,RuntimeError,KeyError,TypeError,AttributeError):
        automatic_fx=False
    types = []
    for provider in PROVIDERS:
        for kind, label in KIND_LABELS.items():
            if kind == "EXECUTION":
                continue
            automatic = (kind=='FX' and automatic_fx) or (provider == "meritz" and kind in {"TRADE", "ORDER"}) or (
                provider == "toss" and ((kind == "DIVIDEND" and automatic_dividends) or (kind=='TRADE' and automatic_trades)))
            mode = "CONDITIONAL_AUTO" if automatic else "OBSERVATION_ONLY"
            types.append({"provider": provider, "provider_label": PROVIDERS[provider], "kind": kind,
                          "label": label, "source_rows": counts[(provider, kind)],
                          "mode": mode, "mode_label": MODES[mode]})
    import broker_collection_state as state
    from broker_service_storage import STATE_ROOT
    stable = state._hash(state._read_pointer(STATE_ROOT)) == generation["collection_pointer_sha256"]
    complete = (stable and metadata["status"] == "CURRENT" and account["status"] == "CURRENT"
                and current_day.get("current") is True and job["status"] == "CURRENT"
                and job.get("ledger") not in {"ADMISSION_PENDING", "REVIEW_REQUIRED"})
    return {"status": "CURRENT" if complete else "INCOMPLETE",
            "financial_complete": False, "types": types, "pipeline": job, "current_day": current_day,
            "unknown_current_day_rows": unknown_today, "snapshot_status": account["status"],
            "snapshot_at": account.get("cohort_at"), "history_through": generation["merged"]["to_day"],
            "snapshot_label": "최신 수집 확인" if account["status"] == "CURRENT" else "부분 조회 또는 지연 확인 필요",
            "ledger_label": LEDGER_LABELS.get(job.get("ledger"), "수집·기장 처리 확인서 갱신 필요")
                            if job["status"] == "CURRENT" else "수집·기장 처리 확인서 갱신 필요",
            "source_resources": [{"code": name, "status": value["status"], "rows": value["row_count"]}
                                 for name, value in coverage.items()],
            "schedule": {"daily_kst": "10:20", "boot_delay_minutes": 3, "resume_delay_minutes": 3},
            "scope": "연결된 메리츠·토스 계좌에서 API가 반환한 범위입니다. 은행·다른 계좌와 API 미제공 사건까지의 전체 보장은 아닙니다.",
            "cash_basis_note": "메리츠 잔고·예상 잔고와 토스 주문 가능액은 각 표시명대로 동기화합니다. 실제 결제 현금·RP와는 구분합니다.",
            "accounting_note": "수집 완료와 금융 원장 기장은 다릅니다. 이체의 내부·외부 구분, 환전 양 통화, 비용·세금·기업행사는 근거를 확인합니다."}

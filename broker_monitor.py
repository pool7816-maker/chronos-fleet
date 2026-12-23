"""Read only manifest-bound operational receipts and emit fixed broker issue codes."""
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

import broker_collection_state as collection
from broker_collection_plan import HISTORY_DATE_BASIS, KST, MAX_WINDOWS_PER_RUN, PLAN, _day, _instant
from broker_rollforward_store import POINTER_NAME as REVIEW_POINTER_NAME, load_published
from broker_service_storage import EVIDENCE_ROOT, STATE_ROOT
from research_observations import digest
from broker_backup_monitor import LABELS as BACKUP_LABELS


LABELS = {
    **BACKUP_LABELS,
    "BROKER_TASK_NOT_READY": "증권사 수집 예약의 실행 상태 또는 설정 확인 필요",
    "BROKER_TASK_FAILED": "증권사 수집 예약의 최근 실행 실패",
    "BROKER_COLLECTION_UNVERIFIED": "증권사 수집 확인서를 검증할 수 없음",
    "BROKER_COLLECTION_STALE": "증권사 정기 수집 확인서 갱신 지연",
    "BROKER_MERITZ_COLLECTION_INCOMPLETE": "메리츠 최근 조회 일부 실패 또는 미완료",
    "BROKER_TOSS_COLLECTION_INCOMPLETE": "토스 최근 조회 일부 실패 또는 미완료",
    "BROKER_MERITZ_HISTORY_GAP": "메리츠 기간 이력에 미확인 날짜가 있음",
    "BROKER_TOSS_HISTORY_GAP": "토스 기간 이력에 미확인 날짜가 있음",
    "BROKER_REVIEW_STALE": "최신 증권사 수집분의 대조본 발행 대기",
    "BROKER_REVIEW_UNVERIFIED": "증권사 대조본을 검증할 수 없음",
    "BROKER_PIPELINE_UNVERIFIED": "증권사 수집·기장 처리 확인서 검증 필요",
    "BROKER_LEDGER_PENDING": "증권사 금융 원장 자동 기장 보류",
    "BROKER_LEDGER_REVIEW_REQUIRED": "증권사 금융 원장에 검토할 변경·예외가 있음",
    "BROKER_INTRADAY_INCOMPLETE": "증권사 당일 조회 일부 미완료",
    "BROKER_UNCLASSIFIED_ACTIVITY": "증권사 새 거래 유형의 의미 확인 필요",
}
_DUE = time(10, 35)  # 10:20 KST scheduled run plus 15 minutes.
_MAX_RUNS = 7  # One launch may commit up to three rounds.
_IN_FLIGHT = timedelta(minutes=11)  # Ten-minute task limit and observer race margin.
_STATUSES = {"COMPLETE", "PARTIAL", "FAILED"}
_BAD_EVIDENCE = (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError)


def _existing(path):
    try:
        path.lstat()
    except FileNotFoundError:
        return False
    return True


def _observe_task(task, now, issues):
    if task is None:
        return False
    if (not isinstance(task, dict) or task.get("present") is not True or task.get("bound") is not True
            or task.get("state") not in ("Ready", "Running", "Queued")):
        issues["BROKER_TASK_NOT_READY"] = "critical"
        return False
    if task["state"] == "Ready":
        if type(task.get("last_result")) is not int:
            issues["BROKER_TASK_NOT_READY"] = "critical"
        elif task["last_result"] not in (0, 267011):  # Task Scheduler has not run yet.
            issues["BROKER_TASK_FAILED"] = "critical"
        return False
    if task["state"] == "Running":
        try:
            stamp = task.get("last_run_at")
            if not isinstance(stamp, str) or len(stamp) > 48:
                return False
            # PowerShell's round-trip format may have seven fractional digits.
            age = now - datetime.fromisoformat(stamp)
            return timedelta(0) <= age <= _IN_FLIGHT
        except _BAD_EVIDENCE:
            return False
    return False


def _attempts(result, scopes):
    plan, outcomes = result["plan"], result["outcomes"]
    windows = plan["windows"]
    if (plan["contract"] != PLAN or digest(plan) != result["plan_sha256"]
            or type(windows) is not list or not 1 <= len(windows) == len(outcomes) <= MAX_WINDOWS_PER_RUN):
        raise ValueError("BROKER_MONITOR_PLAN")
    statuses = {}
    for window, outcome in zip(windows, outcomes):
        resource, status = window["scope"]["resource"], outcome["status"]
        if (resource in statuses or scopes.get(resource) != window["scope"] or status not in _STATUSES
                or outcome["window"] != window or window["date_basis"] != HISTORY_DATE_BASIS.get(resource)
                or (status != "FAILED" and outcome.get("evidence_sha256") is None)):
            raise ValueError("BROKER_MONITOR_OUTCOME")
        statuses[resource] = status
    return statuses


def _collection_receipts(root, evidence_root, now):
    seed = root / "seed.json"
    seed_pin = collection._hash(collection._read_bound(seed, limit=collection._MAX_SEED))
    _, requests = collection._load_seed(seed, seed_pin, root)
    scopes = {row["scope"]["resource"]: row["scope"] for row in requests}
    if len(scopes) != len(requests):
        raise ValueError("BROKER_MONITOR_SCOPE")
    head = collection._read_pointer(root)
    pointer_raw, newer, latest_run = head, now, None
    seen, attempts = set(), {}
    for _ in range(_MAX_RUNS):
        if pointer_raw is None or len(attempts) == len(scopes):
            break
        pointer = collection._parse_pointer(pointer_raw, seed_pin)
        name = pointer["run_folder"]
        if name in seen:
            raise ValueError("BROKER_MONITOR_CHAIN")
        seen.add(name)
        result, pointer_raw, _ = collection._bundle(evidence_root / name, evidence_root,
            pointer["manifest_sha256"], seed_pin, metadata_only=True)
        finished, planned = _instant(result["finished_at"]), _instant(result["plan"]["planned_at"])
        if not planned <= finished <= newer:
            raise ValueError("BROKER_MONITOR_CLOCK")
        newer = finished
        next_requests = collection._requests(result["next_requests"])
        collection._same_scopes(requests, next_requests)
        if latest_run is None:
            latest_run, requests = planned.date(), next_requests
        for resource, status in _attempts(result, scopes).items():
            attempts.setdefault(resource, (status, planned.date()))
    return head, seed_pin, latest_run, requests, attempts


def _apply_collection(result, now, running, issues):
    _, _, latest_run, requests, attempts = result
    due_today = now.time() >= _DUE
    require_today = due_today and not running
    required_run = now.date() - timedelta(days=not require_today)
    required_history = required_run - timedelta(days=1)
    if (latest_run is None and require_today) or (latest_run is not None and latest_run < required_run):
        issues["BROKER_COLLECTION_STALE"] = "warning"
    if latest_run is None and not require_today:
        return
    for request in requests:
        resource = request["scope"]["resource"]
        provider = resource.split(".", 1)[0].upper()
        status, attempted_day = attempts.get(resource, (None, None))
        if (status in ("PARTIAL", "FAILED") or (latest_run is not None and latest_run >= required_run
                and (attempted_day is None or attempted_day < required_run))):
            issues[f"BROKER_{provider}_COLLECTION_INCOMPLETE"] = "warning"
        if resource in HISTORY_DATE_BASIS:
            checkpoint = request["checkpoint"]
            last = checkpoint["last_covered_day"] if checkpoint is not None else None
            if (checkpoint is None or _day(checkpoint["coverage_start"]) <= required_history
                    and (last is None or _day(last) < required_history)):
                issues[f"BROKER_{provider}_HISTORY_GAP"] = "warning"


def _apply_pipeline_report(report, issues):
    if report["ledger"] == "ADMISSION_PENDING":
        issues["BROKER_LEDGER_PENDING"] = "warning"
    elif report["ledger"] == "REVIEW_REQUIRED":
        issues["BROKER_LEDGER_REVIEW_REQUIRED"] = "warning"
    if report["intraday_failed"]:
        issues["BROKER_INTRADAY_INCOMPLETE"] = "warning"
    if report["unknown_rows"]:
        issues["BROKER_UNCLASSIFIED_ACTIVITY"] = "warning"


def _read_stale_pipeline(root, now):
    import broker_pipeline_status as pipeline_status
    raw = collection._read_bound(root / pipeline_status.NAME, limit=4096)
    value = collection._parse(raw)
    pipeline_status._validate(value)
    if datetime.fromisoformat(value["finished_at"]) > now:
        raise ValueError("PIPELINE_CLOCK")
    return value


def pipeline_in_flight(*, state_root=STATE_ROOT, now=None, task=None):
    """Return True while a bound task is running and pipeline-status.json is not yet CURRENT."""
    now = datetime.now(timezone.utc) if now is None else now
    if not isinstance(now, datetime) or now.utcoffset() is None:
        return False
    now = now.astimezone(KST)
    if not _observe_task(task, now, {}):
        return False
    root = Path(state_root)
    if not _existing(root):
        return False
    try:
        root = collection._root(root, private=True)
        from broker_pipeline_status import read as pipeline
        report = pipeline(state_root=root, now=now) if _existing(root / "pipeline-status.json") else {"status": "NOT_REPORTED"}
        return report["status"] in ("STALE", "NOT_REPORTED")
    except _BAD_EVIDENCE:
        return False


def observe_broker(*, state_root=STATE_ROOT, evidence_root=EVIDENCE_ROOT, now=None, task=None):
    """Return fixed local codes and severities, with no row, account, or path data."""
    now = datetime.now(timezone.utc) if now is None else now
    if not isinstance(now, datetime) or now.utcoffset() is None:
        return {"BROKER_COLLECTION_UNVERIFIED": "critical"}
    now = now.astimezone(KST)
    issues = {}
    root = Path(state_root)
    running = _observe_task(task, now, issues)
    try:
        if not _existing(root):
            if isinstance(task, dict) and task.get("present") is True:
                issues["BROKER_COLLECTION_UNVERIFIED"] = "critical"
                return issues
            return {}
        root = collection._root(root, private=True)
        result = _collection_receipts(root, Path(evidence_root), now)
        _apply_collection(result, now, running, issues)
    except _BAD_EVIDENCE:
        issues["BROKER_COLLECTION_UNVERIFIED"] = "critical"
        return issues

    try:
        config, generation, current = load_published(state_root=root)
        if (config is not None and (config["seed_sha256"] != result[1] or generation is None
                                    or _instant(generation["published_at"]) > now) or
                config is None and _existing(root / REVIEW_POINTER_NAME)):
            issues["BROKER_REVIEW_UNVERIFIED"] = "critical"
        elif (config is not None and not current and not running
              and collection._read_pointer(root) == result[0]):
            issues["BROKER_REVIEW_STALE"] = "warning"
    except _BAD_EVIDENCE:
        issues["BROKER_REVIEW_UNVERIFIED"] = "critical"
    try:
        from broker_pipeline_status import read as pipeline
        report = pipeline(state_root=root, now=now) if _existing(root / "pipeline-status.json") else {"status": "NOT_REPORTED"}
        if report["status"] == "CURRENT":
            _apply_pipeline_report(report, issues)
        elif running and report["status"] == "STALE":
            # Keep unresolved prior pipeline findings visible while the in-flight run
            # finishes publication/ledger admission, preventing false recovery flaps.
            _apply_pipeline_report(_read_stale_pipeline(root, now), issues)
        elif not running and (report["status"] != "NOT_REPORTED" or task and task.get("include_current_day") is True):
            issues["BROKER_PIPELINE_UNVERIFIED"] = "warning"
    except _BAD_EVIDENCE:
        issues["BROKER_PIPELINE_UNVERIFIED"] = "warning"
    return issues

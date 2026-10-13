"""Phase 41 UI용 구조화된 시스템 건강 진단.

기본 함수는 전달받은 스냅샷과 DB의 읽기 전용 메타데이터만 사용한다. 페이지
로드에서 수집·DDL·백필·네트워크를 실행하지 않는다.
"""

from __future__ import annotations

from strategy_registry import production_policy_display_name

from datetime import date, datetime, timedelta
import json
from pathlib import Path
from typing import Mapping

from numeric_utils import finite_or_none
from config import ADAPTIVE_GROWTH_POLICY


SEVERITY_ORDER = {
    "OK": 0,
    "NOTICE": 1,
    "WARN": 2,
    "LIMIT": 3,
    "BLOCKED": 4,
    "INTEGRITY": 5,
}


_COLLECTION_STAGE_LABELS = {
    "fetch_fred": "FRED 거시지표",
    "fetch_portfolio": "포트폴리오 가격",
    "fetch_yahoo_market": "시장 가격",
    "fetch_multpl": "이익수익률 원천",
}

_COLLECTION_SOURCE_LABELS = {
    "ATLANTA_WAGE": "애틀랜타 연은 임금 추적",
    "CAPEX_INFO_EQUIP_SW": "기업 설비투자(정보처리 장비·소프트웨어)",
    "ICSA": "주간 신규 실업수당 청구",
    "M2SL": "M2 통화량",
    "UMCSENT": "미시간대 소비심리",
    "SP500_EARNINGS_YIELD": "S&P 500 이익수익률",
}


def _collection_key_items(raw_value) -> tuple[list[dict], bool]:
    """collection_run의 JSON 문자열을 사용자용 원천 목록으로 정규화한다."""
    if raw_value in (None, "", []):
        return [], False
    try:
        values = json.loads(raw_value) if isinstance(raw_value, str) else raw_value
    except (TypeError, ValueError, json.JSONDecodeError):
        return [], True
    if not isinstance(values, list):
        return [], True
    items = []
    for value in values:
        raw = str(value or "").strip()
        if not raw:
            continue
        stage, separator, code = raw.partition(":")
        if not separator:
            code = stage
            stage = ""
        items.append({
            "stage": stage or None,
            "stage_label": _COLLECTION_STAGE_LABELS.get(stage, stage or "수집 원천"),
            "code": code,
            "label": _COLLECTION_SOURCE_LABELS.get(code, code),
        })
    return items, False


def collection_run_details(
    run_id: str | None,
    missing_json,
    fallback_json,
    *,
    exit_code=None,
    error=None,
) -> dict:
    """원시 JSON 문자열을 화면·감사용 구조화 상세로 바꾼다."""
    missing, missing_error = _collection_key_items(missing_json)
    fallback, fallback_error = _collection_key_items(fallback_json)
    return {
        "run_id": run_id,
        "missing_count": len(missing),
        "missing_sources": missing,
        "fallback_count": len(fallback),
        "fallback_sources": fallback,
        "detail_parse_error": bool(missing_error or fallback_error),
        "exit_code": exit_code,
        "error": error,
    }


def finding(
    finding_id: str,
    *,
    category: str,
    severity: str,
    title: str,
    summary: str,
    impact_scope: tuple[str, ...] = ("DISPLAY_ONLY",),
    repair_action_id: str | None = None,
    observation_date: str | None = None,
    details: Mapping | None = None,
) -> dict:
    if severity not in SEVERITY_ORDER:
        raise ValueError(f"unknown health severity: {severity}")
    return {
        "finding_id": finding_id,
        "category": category,
        "severity": severity,
        "title": title,
        "summary": summary,
        "impact_scope": list(impact_scope),
        "repair_action_id": repair_action_id,
        "observation_date": observation_date,
        "details": dict(details or {}),
    }


def summarize_findings(findings: list[dict] | tuple[dict, ...]) -> dict:
    counts = {key: 0 for key in SEVERITY_ORDER}
    for item in findings:
        counts[item.get("severity", "WARN")] = counts.get(
            item.get("severity", "WARN"), 0
        ) + 1
    nonzero = [key for key, count in counts.items() if count]
    highest = max(nonzero, key=SEVERITY_ORDER.get) if nonzero else "OK"
    return {"highest_severity": highest, "counts": counts, "total": len(findings)}


def findings_from_regime(regime: Mapping | None) -> list[dict]:
    r = regime or {}
    out: list[dict] = []
    dq = r.get("data_quality") or {}
    level = str(dq.get("level") or "unknown").casefold()
    if level == "blocked":
        out.append(finding(
            "market_data_blocked", category="market_data", severity="BLOCKED",
            title="핵심 시장 데이터 사용 불가",
            summary=str(dq.get("label") or "핵심 가격·변동성 데이터가 오래됐습니다."),
            impact_scope=("STATE_CLASSIFICATION", "BAND_CALCULATION", "ALL_ACTIONS"),
            repair_action_id="collect_now", details=dq,
        ))
    elif level == "hold_new_buys":
        out.append(finding(
            "market_data_hold_buys", category="market_data", severity="LIMIT",
            title="신규 매수 판단 제한",
            summary=str(dq.get("label") or "복수 핵심 지표가 지연됐습니다."),
            impact_scope=("NEW_BUYS",), repair_action_id="collect_now", details=dq,
        ))
    elif level in {"degraded", "unknown", "missing", "error", ""}:
        stale_core = list(dq.get("stale_core") or [])
        sahm_only = len(stale_core) == 1 and stale_core[0].startswith("SAHM_RULE(")
        out.append(finding(
            "market_data_degraded", category="market_data", severity="WARN",
            title="SAHM 원천 발표 확인 필요" if sahm_only else "시장 데이터 일부 확인 필요",
            summary=str(dq.get("label") or "일부 데이터의 신선도 또는 lineage가 부족합니다."),
            impact_scope=("MACRO_CONTEXT",),
            repair_action_id="wait_for_source_release" if sahm_only else "collect_now",
            details=dq,
        ))

    if r.get("actions_usable") is False:
        judges = ", ".join(r.get("degraded_judges") or []) or "판정기"
        out.append(finding(
            "action_judge_failed", category="strategy_engine", severity="BLOCKED",
            title="행동 판정 엔진 일부 실패",
            summary=f"{judges} 실패로 매수·매도 판단을 보류합니다.",
            impact_scope=("ALL_ACTIONS",), repair_action_id="collect_now",
        ))
    return out


def findings_from_portfolio(status: Mapping | None) -> list[dict]:
    s = status or {}
    if s.get("usable_for_actions"):
        return []
    state = str(s.get("status") or "blocked")
    severity = "INTEGRITY" if state == "corrupt" else "BLOCKED"
    repair = "open_trades" if state == "dirty" else "collect_now"
    return [finding(
        "portfolio_snapshot_unusable", category="portfolio", severity=severity,
        title="포트폴리오 스냅샷 사용 불가",
        summary=str(s.get("reason") or "최신 권위 보유 스냅샷이 없습니다."),
        impact_scope=("PORTFOLIO_WEIGHT", "NEW_BUYS"),
        repair_action_id=repair, observation_date=s.get("date"), details=s,
    )]


def findings_from_policy(
    snapshot: Mapping | None,
    authority: Mapping | None = None,
    *,
    today: date | None = None,
) -> list[dict]:
    if not snapshot:
        return [finding(
            "adaptive_snapshot_missing", category="policy", severity="WARN",
            title=f"{production_policy_display_name()} 스냅샷 없음",
            summary=(
                f"{ADAPTIVE_GROWTH_POLICY['display_name_kr']} 상태와 밴드를 계산한 "
                "최근 기록이 없습니다."
            ),
            impact_scope=("BAND_CALCULATION",), repair_action_id="collect_now",
        )]
    out: list[dict] = []
    as_of = snapshot.get("as_of_date")
    try:
        age = ((today or date.today()) - date.fromisoformat(str(as_of)[:10])).days
    except (TypeError, ValueError):
        age = None
    if age is None:
        out.append(finding(
            "adaptive_snapshot_bad_date", category="policy", severity="INTEGRITY",
            title=f"{production_policy_display_name()} 기준일 형식 오류", summary=f"기준일을 해석할 수 없습니다: {as_of!r}",
            impact_scope=("BAND_CALCULATION", "ALL_ACTIONS"),
            repair_action_id="controlled_policy_check",
        ))
    elif age < 0:
        out.append(finding(
            "adaptive_snapshot_future_date", category="policy", severity="INTEGRITY",
            title=f"{production_policy_display_name()} 기준일이 미래", summary=f"현재보다 미래인 기준일입니다: {as_of}",
            impact_scope=("BAND_CALCULATION", "ALL_ACTIONS"),
            repair_action_id="controlled_policy_check",
            observation_date=str(as_of), details={"age_days": age},
        ))
    elif age > 4:
        out.append(finding(
            "adaptive_snapshot_stale", category="policy", severity="WARN",
            title=f"{production_policy_display_name()} 스냅샷 지연",
            summary=f"{as_of} 기준으로 {age}일 지연됐습니다.",
            impact_scope=("BAND_CALCULATION",), repair_action_id="collect_now",
            observation_date=str(as_of), details={"age_days": age},
        ))

    auth = authority or {}
    if auth and not auth.get("adaptive_production"):
        out.append(finding(
            "adaptive_production_authority_blocked",
            category="policy", severity="BLOCKED",
            title=f"{production_policy_display_name()} 생산 권한 확인 실패",
            summary=str(
                auth.get("fallback_reason")
                or "adaptive 생산 전환 계약이 불완전합니다."
            ),
            impact_scope=("ALL_ACTIONS",),
            repair_action_id="controlled_policy_check",
            details=auth,
        ))
    if auth.get("adaptive_live") and not auth.get("orders_enabled"):
        out.append(finding(
            "adaptive_authority_conflict", category="policy", severity="INTEGRITY",
            title="정책 권한 불일치",
            summary="adaptive_live인데 주문 권한이 일치하지 않습니다.",
            impact_scope=("ALL_ACTIONS",), repair_action_id="controlled_policy_check",
            details=auth,
        ))
    return out


def findings_from_bond_overlay(overlay: Mapping | None) -> list[dict]:
    """연구 오버레이 실패를 정상으로 숨기지 않되 생산 주문은 막지 않는다."""
    item = dict(overlay or {})
    if item.get("state") == "BLOCKED_DATA":
        return [finding(
            "bond_comovement_blocked",
            category="research_data",
            severity="WARN",
            title="채권 방어 레짐 판정 보류",
            summary=str(item.get("reason") or "채권-주식 동행성 입력이 부족합니다."),
            impact_scope=("BOND_RESEARCH_OVERLAY",),
            repair_action_id="collect_now",
            observation_date=item.get("as_of_date"),
            details=item,
        )]
    gap = finite_or_none((item.get("metrics") or {}).get("reconciliation_gap"))
    if gap is not None:
        from config import BOND_COMOVEMENT_POLICY

        if abs(gap) > BOND_COMOVEMENT_POLICY["direct_real_reconciliation_warn"]:
            return [finding(
                "bond_real_beta_reconciliation_gap",
                category="research_data",
                severity="WARN",
                title="실질금리 beta 교차검증 차이",
                summary=f"직접 TIPS beta와 명목-기대인플레 분해의 차이가 {gap:+.2f}입니다.",
                impact_scope=("BOND_RESEARCH_OVERLAY",),
                repair_action_id="recheck",
                observation_date=item.get("as_of_date"),
                details={"gap": gap},
            )]
    return []


_RUNTIME_STATUS_PATH = (
    Path(__file__).resolve().parents[1] / "logs" / "collect_runtime_status.json"
)
_COLLECTION_ATTEMPT_MAX_AGE = timedelta(hours=30)
_COLLECTION_RUNNING_MAX_AGE = timedelta(minutes=30)


def _timestamp(value: object) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        return parsed.astimezone()
    return parsed


def _runtime_collection_findings(
    runtime: Mapping | None,
    *,
    now: datetime,
) -> list[dict]:
    if runtime is None:
        return [finding(
            "collection_runtime_status_missing",
            category="collection",
            severity="WARN",
            title="자동 수집 런타임 원장 없음",
            summary=(
                "DB의 마지막 성공만으로 현재 자동 수집 정상 여부를 증명할 수 "
                "없습니다. 새 런처로 수집을 한 번 실행해 상태 원장을 만드세요."
            ),
            impact_scope=("MACRO_CONTEXT",),
            repair_action_id="collect_now",
        )]
    if runtime.get("schema_version") != "chronos.collect_runtime.v1":
        return [finding(
            "collection_runtime_status_invalid",
            category="collection",
            severity="INTEGRITY",
            title="자동 수집 런타임 원장 형식 오류",
            summary="수집 시도 상태 파일의 스키마를 확인할 수 없습니다.",
            impact_scope=("ALL_ACTIONS",),
            repair_action_id="controlled_collection_check",
            details=runtime,
        )]
    status = str(runtime.get("status") or "").casefold()
    event_at = _timestamp(runtime.get("finished_at") or runtime.get("started_at"))
    if event_at is None:
        return [finding(
            "collection_runtime_bad_timestamp",
            category="collection",
            severity="INTEGRITY",
            title="자동 수집 실행시각 형식 오류",
            summary="최신 수집 시도의 시작·종료 시각을 해석할 수 없습니다.",
            impact_scope=("ALL_ACTIONS",),
            repair_action_id="controlled_collection_check",
            details=runtime,
        )]
    age = now.astimezone(event_at.tzinfo) - event_at
    if status == "failed":
        summary = str(runtime.get("error_summary") or "원인 기록 없음").strip()
        return [finding(
            "collection_runtime_failed",
            category="collection",
            severity="BLOCKED",
            title="최근 자동 수집 실행 실패",
            summary=f"{event_at.isoformat(timespec='seconds')} · {summary[:500]}",
            impact_scope=("ALL_ACTIONS",),
            repair_action_id="controlled_collection_check",
            observation_date=event_at.date().isoformat(),
            details=runtime,
        )]
    if status == "running":
        severity = "BLOCKED" if age > _COLLECTION_RUNNING_MAX_AGE else "WARN"
        return [finding(
            "collection_runtime_stuck" if severity == "BLOCKED" else "collection_running",
            category="collection",
            severity=severity,
            title=("자동 수집 중단 의심" if severity == "BLOCKED" else "자동 수집 실행 중"),
            summary=(
                f"{event_at.isoformat(timespec='seconds')} 시작 후 "
                f"{max(0, int(age.total_seconds() // 60))}분 경과했습니다."
            ),
            impact_scope=("ALL_ACTIONS",) if severity == "BLOCKED" else ("DISPLAY_ONLY",),
            repair_action_id="controlled_collection_check",
            observation_date=event_at.date().isoformat(),
            details=runtime,
        )]
    if status != "ok":
        return [finding(
            "collection_runtime_unknown_status",
            category="collection",
            severity="INTEGRITY",
            title="자동 수집 상태 어휘 오류",
            summary=f"허용되지 않은 런타임 상태입니다: {status or '(빈 값)'}",
            impact_scope=("ALL_ACTIONS",),
            repair_action_id="controlled_collection_check",
            details=runtime,
        )]
    if age > _COLLECTION_ATTEMPT_MAX_AGE:
        return [finding(
            "collection_runtime_stale",
            category="collection",
            severity="BLOCKED",
            title="자동 수집 실행 정체",
            summary=(
                f"마지막 확인 가능한 실행이 {event_at.isoformat(timespec='seconds')}로 "
                f"{age.total_seconds() / 3600:.1f}시간 지났습니다."
            ),
            impact_scope=("ALL_ACTIONS",),
            repair_action_id="controlled_collection_check",
            observation_date=event_at.date().isoformat(),
            details=runtime,
        )]
    return []


def collection_findings(
    *,
    runtime_status_path: str | Path | None = None,
    now: datetime | None = None,
) -> list[dict]:
    """DB 이전 실패를 포함해 가장 최근 수집 시도를 fail-visible로 읽는다."""
    status_path = Path(runtime_status_path or _RUNTIME_STATUS_PATH)
    try:
        from collect_runtime import read_runtime_status

        runtime = read_runtime_status(status_path)
    except Exception as exc:
        runtime_findings = [finding(
            "collection_runtime_status_unreadable",
            category="collection",
            severity="INTEGRITY",
            title="자동 수집 런타임 원장 읽기 실패",
            summary=f"{type(exc).__name__}: {exc}",
            impact_scope=("ALL_ACTIONS",),
            repair_action_id="controlled_collection_check",
        )]
        runtime = None
    else:
        runtime_findings = _runtime_collection_findings(
            runtime, now=(now or datetime.now().astimezone()))

    # DB의 과거 성공 행이 더 최신인 런타임 실패를 가리지 못한다. 런타임 BLOCKED/
    # INTEGRITY는 그 자체로 완결된 운영 장애이므로 즉시 반환한다.
    if any(item["severity"] in {"BLOCKED", "INTEGRITY"} for item in runtime_findings):
        return runtime_findings
    try:
        from database import get_connection

        con = get_connection()
        try:
            exists = con.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='collection_run'"
            ).fetchone()
            if not exists:
                return [finding(
                    "collection_ledger_missing", category="collection", severity="INTEGRITY",
                    title="수집 실행 원장 없음", summary="collection_run 테이블을 찾지 못했습니다.",
                    impact_scope=("ALL_ACTIONS",), repair_action_id="controlled_schema_check",
                )]
            row = con.execute(
                "SELECT run_id,finished_at,status,missing_keys_json,fallback_keys_json,"
                "exit_code,error "
                "FROM collection_run ORDER BY finished_at DESC LIMIT 1"
            ).fetchone()
        finally:
            con.close()
    except Exception as exc:
        return runtime_findings + [finding(
            "collection_ledger_error", category="collection", severity="WARN",
            title="수집 상태 조회 실패", summary=str(exc),
            impact_scope=("DISPLAY_ONLY",), repair_action_id="recheck",
        )]
    if not row:
        return runtime_findings + [finding(
            "collection_run_missing", category="collection", severity="WARN",
            title="수집 이력 없음", summary="최근 수집 실행 기록이 없습니다.",
            impact_scope=("MACRO_CONTEXT",), repair_action_id="collect_now",
        )]
    run_id, finished_at, status, missing_json, fallback_json, exit_code, error = row
    run_details = collection_run_details(
        run_id, missing_json, fallback_json, exit_code=exit_code, error=error)
    if status == "failed":
        return [finding(
            "collection_last_failed", category="collection", severity="BLOCKED",
            title="최근 수집 실패", summary=f"{finished_at} 실행이 실패했습니다.",
            impact_scope=("ALL_ACTIONS",), repair_action_id="collect_now",
            details=run_details,
        )]
    if status == "degraded":
        missing_count = run_details["missing_count"]
        fallback_count = run_details["fallback_count"]
        detail = []
        if missing_count:
            detail.append(f"원천 누락 {missing_count}개")
        if fallback_count:
            detail.append(f"대체 원천 {fallback_count}개")
        detail_text = " · ".join(detail) or "원천 세부 상태 확인 필요"
        return [finding(
            "collection_last_degraded", category="collection", severity="WARN",
            title="최근 수집 일부 저하",
            summary=(
                f"{finished_at} 실행은 완료됐지만 {detail_text}입니다. 다음 성공 수집이 "
                "확인되면 이 경고는 자동으로 사라집니다."
            ),
            impact_scope=("MACRO_CONTEXT",),
            repair_action_id="wait_for_next_collection",
            details=run_details,
        )]
    return runtime_findings


def collect_health_findings(
    *,
    regime: Mapping | None,
    portfolio_status: Mapping | None,
    policy_snapshot: Mapping | None,
    authority: Mapping | None,
    bond_defense_overlay: Mapping | None = None,
    include_collection: bool = True,
) -> list[dict]:
    findings = []
    findings.extend(findings_from_regime(regime))
    findings.extend(findings_from_portfolio(portfolio_status))
    findings.extend(findings_from_policy(policy_snapshot, authority))
    findings.extend(findings_from_bond_overlay(bond_defense_overlay))
    if include_collection:
        findings.extend(collection_findings())
    return findings

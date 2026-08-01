"""Phase 41 UI용 구조화된 시스템 건강 진단.

기본 함수는 전달받은 스냅샷과 DB의 읽기 전용 메타데이터만 사용한다. 페이지
로드에서 수집·DDL·백필·네트워크를 실행하지 않는다.
"""

from __future__ import annotations

from datetime import date
from typing import Mapping


SEVERITY_ORDER = {
    "OK": 0,
    "NOTICE": 1,
    "WARN": 2,
    "LIMIT": 3,
    "BLOCKED": 4,
    "INTEGRITY": 5,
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
            title="새 전략 스냅샷 없음",
            summary="adaptive_growth_v1 상태와 밴드를 계산한 최근 기록이 없습니다.",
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
            title="새 전략 기준일 형식 오류", summary=f"기준일을 해석할 수 없습니다: {as_of!r}",
            impact_scope=("BAND_CALCULATION", "ALL_ACTIONS"),
            repair_action_id="controlled_policy_check",
        ))
    elif age > 4:
        out.append(finding(
            "adaptive_snapshot_stale", category="policy", severity="WARN",
            title="새 전략 스냅샷 지연",
            summary=f"{as_of} 기준으로 {age}일 지연됐습니다.",
            impact_scope=("BAND_CALCULATION",), repair_action_id="collect_now",
            observation_date=str(as_of), details={"age_days": age},
        ))

    auth = authority or {}
    if auth.get("adaptive_live") and not auth.get("orders_enabled"):
        out.append(finding(
            "adaptive_authority_conflict", category="policy", severity="INTEGRITY",
            title="정책 권한 불일치",
            summary="adaptive_live인데 주문 권한이 일치하지 않습니다.",
            impact_scope=("ALL_ACTIONS",), repair_action_id="controlled_policy_check",
            details=auth,
        ))
    return out


def collection_findings() -> list[dict]:
    """최근 수집 원장의 상태를 읽는다. 테이블이 없거나 DB 오류여도 예외를 누출하지 않는다."""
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
                "SELECT run_id,finished_at,status,missing_keys_json,fallback_keys_json "
                "FROM collection_run ORDER BY finished_at DESC LIMIT 1"
            ).fetchone()
        finally:
            con.close()
    except Exception as exc:
        return [finding(
            "collection_ledger_error", category="collection", severity="WARN",
            title="수집 상태 조회 실패", summary=str(exc),
            impact_scope=("DISPLAY_ONLY",), repair_action_id="recheck",
        )]
    if not row:
        return [finding(
            "collection_run_missing", category="collection", severity="WARN",
            title="수집 이력 없음", summary="최근 수집 실행 기록이 없습니다.",
            impact_scope=("MACRO_CONTEXT",), repair_action_id="collect_now",
        )]
    run_id, finished_at, status, missing_json, fallback_json = row
    if status == "failed":
        return [finding(
            "collection_last_failed", category="collection", severity="BLOCKED",
            title="최근 수집 실패", summary=f"{finished_at} 실행이 실패했습니다.",
            impact_scope=("ALL_ACTIONS",), repair_action_id="collect_now",
            details={"run_id": run_id, "missing": missing_json, "fallback": fallback_json},
        )]
    if status == "degraded":
        return [finding(
            "collection_last_degraded", category="collection", severity="WARN",
            title="최근 수집 일부 저하", summary=f"{finished_at} 실행에 누락·대체 원천이 있습니다.",
            impact_scope=("MACRO_CONTEXT",), repair_action_id="collect_now",
            details={"run_id": run_id, "missing": missing_json, "fallback": fallback_json},
        )]
    return []


def collect_health_findings(
    *,
    regime: Mapping | None,
    portfolio_status: Mapping | None,
    policy_snapshot: Mapping | None,
    authority: Mapping | None,
    include_collection: bool = True,
) -> list[dict]:
    findings = []
    findings.extend(findings_from_regime(regime))
    findings.extend(findings_from_portfolio(portfolio_status))
    findings.extend(findings_from_policy(policy_snapshot, authority))
    if include_collection:
        findings.extend(collection_findings())
    return findings

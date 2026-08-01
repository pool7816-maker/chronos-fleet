"""전역 사이드바 상태 요약."""

from __future__ import annotations

import streamlit as st

from analyzers.strategy_transition import resolve_strategy_authority
from analyzers.system_health import (
    collection_findings,
    findings_from_policy,
    findings_from_portfolio,
    summarize_findings,
)


@st.cache_data(ttl=60, show_spinner=False)
def _sidebar_snapshot() -> dict:
    findings = []
    authority = {}
    try:
        from database import (
            load_latest_strategy_policy_snapshot,
            load_strategy_migration_state,
        )
        from analyzers.regime import holdings_snapshot_status

        policy = load_latest_strategy_policy_snapshot()
        migration = load_strategy_migration_state()
        authority = resolve_strategy_authority(policy, migration)
        findings.extend(findings_from_policy(policy, authority))
        findings.extend(findings_from_portfolio(holdings_snapshot_status()))
        findings.extend(collection_findings())
    except Exception as exc:
        findings.append({
            "finding_id": "sidebar_health_error",
            "category": "system",
            "severity": "WARN",
            "title": "상태 확인 실패",
            "summary": str(exc),
            "impact_scope": ["DISPLAY_ONLY"],
            "repair_action_id": "recheck",
            "observation_date": None,
            "details": {},
        })
    return {"health": summarize_findings(findings), "authority": authority}


def render_sidebar_health() -> None:
    snap = _sidebar_snapshot()
    health = snap["health"]
    counts = health["counts"]
    highest = health["highest_severity"]
    icons = {
        "OK": "🟢", "NOTICE": "🔵", "WARN": "🟡",
        "LIMIT": "🟠", "BLOCKED": "🔴", "INTEGRITY": "🟣",
    }
    st.sidebar.divider()
    st.sidebar.markdown(f"**{icons.get(highest, '⚪')} 시스템 {highest}**")
    st.sidebar.caption(
        f"확인 {counts.get('WARN', 0)} · 제한 {counts.get('LIMIT', 0)} · "
        f"차단 {counts.get('BLOCKED', 0) + counts.get('INTEGRITY', 0)}"
    )
    authority = snap.get("authority") or {}
    st.sidebar.caption(
        "실제 집행: "
        + str(authority.get("production_policy_version") or "확인 불가")
    )
    st.sidebar.page_link(
        "pages/10_system_health.py", label="문제 확인·복구", icon="🩺"
    )

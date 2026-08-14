"""Phase 41 시스템 상태·복구 센터."""

from __future__ import annotations

from datetime import datetime

import streamlit as st

from analyzers.operations_console import build_operations_snapshot
from ui.console_components import (
    inject_console_css,
    render_asof,
    render_health_banner,
    render_page_link,
)


def _lease_is_live(lease: dict | None) -> bool:
    """만료 시각이 지난 lease는 화면에서 수집을 막지 않는다."""
    if not lease or not lease.get("expires_at"):
        return False
    try:
        expiry = datetime.fromisoformat(str(lease["expires_at"]))
        now = datetime.now(expiry.tzinfo) if expiry.tzinfo else datetime.now()
        return expiry > now
    except (TypeError, ValueError):
        # 해석 불가능한 잠금은 안전하게 활성으로 취급한다.
        return True


@st.cache_data(ttl=30, show_spinner=False)
def _load_console() -> dict:
    return build_operations_snapshot()


inject_console_css()
st.title("🩺 시스템 상태·복구")
st.caption("문제의 원인·영향·해결 경로를 보여줍니다. 페이지를 여는 것만으로 수리 작업은 실행되지 않습니다.")

try:
    console = _load_console()
except Exception as exc:
    st.error(f"시스템 상태를 읽을 수 없습니다: {exc}")
    st.stop()

render_asof(console)
health = console["health"]
render_health_banner(health)
counts = health.get("counts") or {}
hc = st.columns(5)
hc[0].metric("안내", counts.get("NOTICE", 0))
hc[1].metric("확인", counts.get("WARN", 0))
hc[2].metric("제한", counts.get("LIMIT", 0))
hc[3].metric("차단", counts.get("BLOCKED", 0))
hc[4].metric("무결성", counts.get("INTEGRITY", 0))

st.subheader("발견된 문제")
findings = health.get("findings") or []
if not findings:
    st.success("현재 확인된 운영 문제가 없습니다.")
else:
    severity_rank = {"INTEGRITY": 5, "BLOCKED": 4, "LIMIT": 3, "WARN": 2, "NOTICE": 1, "OK": 0}
    severity_labels = {
        "INTEGRITY": "무결성", "BLOCKED": "차단", "LIMIT": "제한",
        "WARN": "확인", "NOTICE": "안내", "OK": "정상",
    }
    impact_labels = {
        "DISPLAY_ONLY": "표시만 영향", "MACRO_CONTEXT": "거시 판단 근거",
        "STATE_CLASSIFICATION": "시장 상태 판정", "BAND_CALCULATION": "밴드 계산",
        "ALL_ACTIONS": "모든 행동", "NEW_BUYS": "신규 매수",
        "PORTFOLIO_WEIGHT": "포트폴리오 비중",
    }
    for item in sorted(findings, key=lambda x: severity_rank.get(x.get("severity"), 0), reverse=True):
        severity = str(item.get("severity") or "WARN")
        title = f"{severity_labels.get(severity, severity)} · {item.get('title')}"
        with st.expander(title, expanded=item.get("severity") in {"INTEGRITY", "BLOCKED", "LIMIT"}):
            st.write(item.get("summary") or "설명 없음")
            st.caption(
                "영향: " + " · ".join(
                    impact_labels.get(str(value), str(value).replace("_", " "))
                    for value in item.get("impact_scope") or ["DISPLAY_ONLY"]
                )
            )
            if item.get("observation_date"):
                st.caption(f"기준일: {item['observation_date']}")
            action = item.get("repair_action_id")
            if action == "collect_now":
                st.info("해결: 지정 기록자에서 시장·포트폴리오 수집을 다시 실행한 뒤 재검사합니다.")
            elif action == "wait_for_source_release":
                st.info(
                    "해결: 반복 수집으로 바뀌지 않습니다. 다음 미국 고용보고서 이후 "
                    "정기 수집을 기다리고, 그 뒤에도 그대로면 FRED SAHMREALTIME 원천을 확인합니다."
                )
            elif action == "open_trades":
                st.info("해결: 최근 거래를 확인한 뒤 포트폴리오 스냅샷을 다시 수집합니다.")
                render_page_link("pages/04_trades.py", label="거래 기록 열기", icon="🧾")
            elif action and action.startswith("controlled"):
                st.warning("통제 작업입니다. 화면에서 즉시 실행하지 않고 공식 점검 절차를 따라야 합니다.")
            if item.get("details"):
                st.caption("기술 상세 · 필요할 때만 펼쳐 확인")
                st.json(item["details"], expanded=False)

st.divider()
st.subheader("안전한 복구")
from collect_lease import expected_writer_host, get_active_lease, is_primary_writer

writer = is_primary_writer()
lease = None
try:
    lease = get_active_lease()
except Exception:
    lease = None
st.caption(f"지정 기록자: {expected_writer_host()} · 이 PC: {'기록 가능' if writer else '읽기 전용'}")
live_lease = _lease_is_live(lease)
if live_lease:
    st.info(
        f"현재 수집 lease: {lease.get('hostname')} · {lease.get('source')} · "
        f"만료 {lease.get('expires_at')}"
    )

collect_disabled = (not writer) or live_lease
if st.button("🔄 지금 다시 수집", disabled=collect_disabled, type="primary"):
    try:
        from collect_all import CollectionFatalError, collect_all
        from collect_lease import CollectionAlreadyRunning

        with st.status("수집과 검증을 진행합니다.", expanded=True) as status:
            try:
                collect_all(source="dashboard_manual")
            except CollectionAlreadyRunning as exc:
                status.update(label="이미 수집 중입니다.", state="complete")
                st.info(str(exc))
            except CollectionFatalError as exc:
                status.update(label="수집 실패", state="error")
                st.error(str(exc))
            else:
                status.update(label="수집 완료 — 상태를 다시 읽습니다.", state="complete")
                st.cache_data.clear()
                st.rerun()
    except Exception as exc:
        st.error(f"수집 시작 실패: {exc}")

c1, c2, c3 = st.columns(3)
with c1:
    if st.button("상태 다시 검사"):
        st.cache_data.clear()
        st.rerun()
with c2:
    render_page_link("pages/02_manual_input.py", label="입력·대사 센터", icon="🔧")
with c3:
    render_page_link("pages/04_trades.py", label="거래 기록 확인", icon="🧾")

with st.expander("통제 작업 — 화면에서 직접 실행하지 않음"):
    st.markdown(
        "- DB 복원\n- 스키마 migration 적용\n- writer PC 이전\n"
        "- GitHub push\n- Google Drive 인수인계 미러 적용"
    )
    st.caption("이 작업들은 백업·권위·정본 검사를 거친 별도 승인 절차로만 수행합니다.")

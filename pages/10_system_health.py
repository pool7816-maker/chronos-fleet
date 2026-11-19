"""운영 문제, 증권사 대사와 자료 입력으로 연결하는 관리 화면."""

from __future__ import annotations

from datetime import datetime

import streamlit as st

import collect_runtime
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


def _render_collection_details(details: dict) -> None:
    """수집 원장의 이중 JSON 문자열을 원천명 중심으로 읽기 쉽게 표시한다."""
    if details.get("run_id"):
        st.caption(f"수집 실행 ID: {details['run_id']}")
    missing = details.get("missing_sources") or []
    fallback = details.get("fallback_sources") or []
    if missing:
        st.markdown("**이번 실행에서 받지 못한 원천**")
        for item in missing:
            st.markdown(
                f"- {item.get('label') or item.get('code')} "
                f"(`{item.get('code')}` · {item.get('stage_label')})"
            )
    if fallback:
        st.markdown("**대체 원천을 사용한 항목**")
        for item in fallback:
            st.markdown(
                f"- {item.get('label') or item.get('code')} "
                f"(`{item.get('code')}` · {item.get('stage_label')})"
            )
    if details.get("detail_parse_error"):
        st.warning("수집 상세 목록 형식을 읽지 못했습니다. 실행 원장 형식을 점검해야 합니다.")
    if details.get("error"):
        st.code(str(details["error"]))


inject_console_css()
st.title("🩺 관리")
render_page_link("pages/02_manual_input.py", label="수동 자료·운용 제약 입력", icon="🔧")

_VIEWS = {"system": "운영 상태·복구", "broker": "증권사 대사"}
view = st.radio("관리 보기", tuple(_VIEWS), format_func=_VIEWS.__getitem__,
                horizontal=True, key="management_view", label_visibility="collapsed")
if view == "broker":
    from ui.broker_cash_flow_review_panel import render_broker_cash_flow_review_panel
    from ui.broker_management_panel import render_broker_management_panel
    from ui.meritz_dividend_review_panel import render_meritz_dividend_review_panel
    from ui.meritz_rp_review_panel import render_meritz_rp_review_panel

    st.subheader("증권사 대사")
    render_meritz_dividend_review_panel()
    render_meritz_rp_review_panel()
    render_broker_cash_flow_review_panel()
    render_broker_management_panel()
    st.stop()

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
            elif action == "wait_for_next_collection":
                st.info(
                    "다음 예약 수집에서 자동으로 다시 시도합니다. 같은 원천이 연속으로 "
                    "누락되거나 별도의 데이터 제한·차단이 함께 뜰 때만 수동 수집을 사용하세요."
                )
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
                details = item["details"]
                if item.get("finding_id") in {
                    "collection_last_degraded", "collection_last_failed"
                }:
                    st.caption("수집 원천 상세")
                    _render_collection_details(details)
                else:
                    st.caption("기술 상세 · 필요할 때만 펼쳐 확인")
                    st.json(details, expanded=False)

st.divider()
with st.expander("자료 연결·새 판단 준비 상태", expanded=False):
    try:
        from source_readiness import load_readiness
        @st.cache_data(ttl=300, show_spinner=False)
        def _read_source_readiness():
            return load_readiness()
        readiness = _read_source_readiness()["payload"]
        generation=readiness.get("generation_reference") or {}
        st.caption("새 판단 이력: " + str(generation.get("state","UNAVAILABLE")) + " · " + str(generation.get("reason_code","")))
        st.caption("생산 판단과 별도의 읽기 참조입니다. 자료 차단을 생산 상태 충돌로 판정하지 않습니다.")
        st.caption("조회 시각: " + readiness["read_at"])
        st.info("현재 수동 운용은 기존 판단을 따릅니다. 새 지속·해제 판단은 자료와 정책이 준비된 뒤 사용할 수 있습니다.")
        labels = {"BUFFETT_INDICATOR": "Buffett 지표", "NDX_SPY_RATIO": "나스닥/SPY 비율",
                  "ERP": "주식 위험 프리미엄", "RSP_SPY_3M_CHANGE": "동일가중/SPY 3개월 변화"}
        st.dataframe([{"자료": labels[key],
                       "최신 관측일": value["current_observation"] or "미확인",
                       "최신 입력": "근거 확인" if not value["current_issues"] else "근거 부족",
                       "과거 근거 부족": value["historical_unverified_rows"]}
                      for key,value in readiness["components"].items()], hide_index=True)
        q = readiness["qqq"]
        st.write(f"QQQ 가격: 날짜 미확인 {q['unknown_date_rows']}행 · 필요한 세션 누락 {q['missing_sessions']}개")
        pages = readiness["source_page_comparison"]["payload"]
        source_labels = {"NFCI_LEVERAGE":"금융환경 레버리지", "INDEED_POSTINGS":"Indeed 채용", "HY_SPREAD":"고위험 회사채 스프레드"}
        st.caption("공식 페이지 확인 시각: " + pages["reviewed_at"] + " · 현재 발표 상태 인증이 아닌 확인 당시의 날짜 대조입니다.")
        st.dataframe([{"원천":source_labels[k],"확인 당시 공식 관측일":v["page_observation_date"],"로컬 관측일":v["local_observation_date"],"날짜 대조":"일치" if v["state"]=="MATCH_DATE_ONLY" else "재확인 필요"} for k,v in pages["sources"].items()],hide_index=True)
        st.caption("공식 최신 날짜와 같아도 새 판단의 신선도 차단은 별도로 남을 수 있습니다. 반복 수집이 필요한지 먼저 원천 발표를 확인하세요.")
        delivery = readiness["source_delivery"]["payload"]
        st.dataframe([{"원천": source_labels[k], "수집 연결": v["label"],
                       "실제 관측일": v["observation_date"] or "미확인",
                       "확보 시각": v["retrieved_at"] or "미확인"}
                      for k, v in delivery["sources"].items()], hide_index=True)
        st.caption("날짜 대조와 이번 수집의 값 연결을 따로 확인합니다. 두 확인만으로 신선도 기준이나 새 판단을 활성화하지 않습니다.")
        release = readiness["release_delivery"]
        if release:
            st.dataframe([{"원천": source_labels[k], "발표·수집 구분": v["label"]}
                          for k, v in release["payload"]["assessments"].items()], hide_index=True)
        else:
            st.caption("주간 발표 근거의 유효성 또는 달력 범위 확인이 필요합니다.")
        st.caption("주간 발표 대기와 수집 근거 부족을 구분합니다. HY의 발표 일정과 숫자 유예 기준은 아직 확정하지 않았습니다.")
        new = readiness["new_generation"]
        st.write("Indeed 금요일 자료: " + ("53주 연결 확인" if new["weekly_sampling_state"]=="READY" else "연결 부족"))
        st.caption("주간 신선도 기준은 미정입니다. 날짜가 확인된 기존 가격도 원본 출처 검증은 별도로 필요합니다.")
        st.caption("원천 증빙 확보 → 별도 연구 자료 검증 → 새 판단 이력 검토 순으로 보완합니다.")
    except Exception as exc:
        st.warning("새 판단 준비 상태를 확인하지 못했습니다. 기존 운영 상태는 위의 점검 결과를 따르세요.")
        st.caption(str(exc))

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

from ui.recording_routes import legacy_writes_allowed
collect_disabled = (not writer) or live_lease or not legacy_writes_allowed()
if not legacy_writes_allowed():
    st.caption("수집 수동 실행은 지정 PC 정비 절차에서 진행합니다. 현재 화면은 상태 조회만 합니다.")
if st.button("🔄 지금 다시 수집", disabled=collect_disabled, type="primary"):
    try:
        from collect_all import CollectionFatalError, collect_all
        from collect_lease import CollectionAlreadyRunning

        with st.status("수집과 검증을 진행합니다.", expanded=True) as status:
            try:
                result = collect_runtime.run_in_process_collection(
                    source="dashboard_manual",
                    runner=lambda: collect_all(source="dashboard_manual"),
                )
            except CollectionAlreadyRunning as exc:
                status.update(label="이미 수집 중입니다.", state="complete")
                st.info(str(exc))
            except CollectionFatalError as exc:
                status.update(label="수집 실패", state="error")
                st.error(str(exc))
            else:
                if result.get("collect_ok") is False:
                    status.update(label="핵심 원천 수집 실패", state="error")
                    st.error("수집 원장을 확인한 뒤 네트워크·원천 상태를 점검하세요.")
                else:
                    status.update(label="수집 완료 — 상태를 다시 읽습니다.", state="complete")
                    st.cache_data.clear()
                    st.rerun()
    except Exception as exc:
        st.error(f"수집 시작 실패: {exc}")

c1, c2 = st.columns(2)
with c1:
    if st.button("상태 다시 검사"):
        st.cache_data.clear()
        st.rerun()
with c2:
    render_page_link("pages/04_trades.py", label="거래 기록 확인", icon="🧾")

with st.expander("통제 작업 — 화면에서 직접 실행하지 않음"):
    st.markdown(
        "- DB 복원\n- 스키마 migration 적용\n- writer PC 이전\n"
        "- GitHub push\n- Google Drive 인수인계 미러 적용"
    )
    st.caption("이 작업들은 백업·권위·정본 검사를 거친 별도 승인 절차로만 수행합니다.")

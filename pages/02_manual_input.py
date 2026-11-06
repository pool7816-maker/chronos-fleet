# ══════════════════════════════════════════════════════════════════════
# pages/02_manual_input.py
#
# 크로노스 함대 — 수동 입력 허브 (v4.7 Phase7④)
# Bull-Bear Spread, ISM 제조/서비스, BofA FMS 수동 입력
# + 자동 수집 지표 4종 (ATLANTA_WAGE / NY_FED_EMPIRE / PHILLY_FED_MFG / CFNAI) 상태 표시
# + 각 수동 폼에 다음 발표일 D-day + 마지막 입력 D+ + 수집 지연 경고
#
# 사용법:
#   streamlit run app.py 후 사이드바에서 접근
# ══════════════════════════════════════════════════════════════════════

import streamlit as st
from strategy_registry import production_policy_display_name

from datetime import date, datetime, timedelta, timezone
from contextlib import closing
from indicator_display import read_market_indicator, empty_reading, display_dates
from database import (
    get_connection,
    kst_today,
    load_latest,
    load_latest_strategy_policy_snapshot,
    load_strategy_migration_state,
    save_manual,
)
from write_authority import policy as write_policy
from ui.streamlit_recording_panel import render_api_manual_panel, render_recording_recovery
from config import SENTIMENT_THRESHOLDS
from manual_observations import INDICATORS as MANUAL_INDICATORS, validate_value as validate_manual_value
from analyzers.strategy_transition import (
    build_structure_transition_plan,
    resolve_strategy_authority,
)
from analyzers.user_constraints import load_effective_user_constraints
from ui.cash_reconciliation_panel import render_cash_balance_summary
from ui.console_components import render_page_link
from ui.user_constraints_panel import render_user_constraints_panel
from ui.manual_source_review_panel import render_manual_source_review
from ui.aaii_native_review_panel import render_aaii_native_review_panel


if "_manual_input_toast" in st.session_state:
    st.toast(st.session_state.pop("_manual_input_toast"), icon="✅")


def _save_manual_value(date_str: str, keyword: str, value: float,
                       memo: str, success_message: str) -> None:
    """실제 DB 성공일 때만 성공을 표시하고 모든 읽기 캐시를 폐기한다."""
    try:
        value = validate_manual_value(keyword, value)
    except ValueError as exc:
        st.error(str(exc))
        return
    if not save_manual(date_str, keyword, value, memo):
        st.error("저장에 실패했습니다. 기존 값은 보존됩니다. DB 상태를 확인하세요.")
        return
    st.cache_data.clear()
    st.session_state["_manual_input_toast"] = success_message
    st.rerun()


# ══════════════════════════════════════════════════════════════════════
# 헬퍼 함수
# ══════════════════════════════════════════════════════════════════════

def _latest(keyword):
    """manual_indicators 테이블에서 keyword의 최신값/날짜 반환"""
    try:
        con = get_connection()
        cur = con.execute(
            "SELECT value, date FROM manual_indicators "
            "WHERE keyword=? AND date<=? ORDER BY date DESC LIMIT 1",
            (keyword, kst_today().isoformat())
        )
        row = cur.fetchone()
        con.close()
        return row if row else (None, None)
    except Exception:
        return (None, None)


def _market_latest(keyword):
    """원천 관측일·확보 시각과 DB 반영일을 같은 읽기에서 구분한다."""
    try:
        with closing(get_connection()) as con:
            return read_market_indicator(con, keyword, kst_today().isoformat())
    except Exception:
        return empty_reading(keyword,"ERROR")


def _days_since(date_str):
    """date_str(YYYY-MM-DD) 부터 오늘까지 며칠 경과"""
    if not date_str:
        return None
    try:
        d = datetime.strptime(date_str, "%Y-%m-%d").date()
        return (kst_today() - d).days
    except Exception:
        return None


def _days_until(target_date):
    """target_date(date 객체)까지 며칠 남았는지"""
    if not target_date:
        return None
    return (target_date - kst_today()).days


def _next_weekday(today, target_weekday):
    """today 기준 다음 target_weekday(0=월~6=일) 날짜
    오늘이 target_weekday 이면 7일 뒤 반환"""
    days_ahead = (target_weekday - today.weekday()) % 7
    if days_ahead == 0:
        days_ahead = 7
    return today + timedelta(days=days_ahead)


def _nth_weekday_of_month(year, month, weekday, n):
    """year-month의 n번째 weekday(0=월~6=일) 날짜 반환
    예: 2026년 4월의 둘째 화요일 = _nth_weekday_of_month(2026, 4, 1, 2)"""
    d = date(year, month, 1)
    days_to_first = (weekday - d.weekday()) % 7
    first = d + timedelta(days=days_to_first)
    nth = first + timedelta(weeks=n - 1)
    if nth.month != month:
        return None  # 그 달에 n번째 weekday 없음
    return nth


def _nth_business_day_of_month(year, month, n):
    """year-month의 n번째 영업일 (월~금) 반환
    한국 휴일 무시 — ISM은 미국 영업일이라 큰 차이 없음"""
    d = date(year, month, 1)
    count = 0
    while True:
        if d.weekday() < 5:  # 월~금
            count += 1
            if count == n:
                return d
        d += timedelta(days=1)
        if d.month != month:
            return None


def _next_release_bull_bear(today=None):
    """AAII Bull-Bear 다음 발표일 — 매주 목요일"""
    today = today or kst_today()
    return _next_weekday(today, 3)  # 3 = 목요일


def _next_release_ism_mfg(today=None):
    """ISM 제조업 PMI 다음 발표일 — 매월 첫째 영업일
    이번 달 첫째 영업일이 지났으면 다음 달 첫째 영업일"""
    today = today or kst_today()
    this_month_first = _nth_business_day_of_month(today.year, today.month, 1)
    if this_month_first and this_month_first >= today:
        return this_month_first
    nm = today.month + 1
    ny = today.year + (1 if nm == 13 else 0)
    nm = 1 if nm == 13 else nm
    return _nth_business_day_of_month(ny, nm, 1)


def _next_release_ism_svc(today=None):
    """ISM 서비스업 PMI 다음 발표일 — 매월 셋째 영업일"""
    today = today or kst_today()
    this_month = _nth_business_day_of_month(today.year, today.month, 3)
    if this_month and this_month >= today:
        return this_month
    nm = today.month + 1
    ny = today.year + (1 if nm == 13 else 0)
    nm = 1 if nm == 13 else nm
    return _nth_business_day_of_month(ny, nm, 3)


def _next_release_bofa_fms(today=None):
    """기존 둘째 화요일 규칙의 참고 예상일. 공식 발표 일정 인증이 아니다."""
    today = today or kst_today()
    this_month = _nth_weekday_of_month(today.year, today.month, 1, 2)  # 화=1, 둘째
    if this_month and this_month >= today:
        return this_month
    nm = today.month + 1
    ny = today.year + (1 if nm == 13 else 0)
    nm = 1 if nm == 13 else nm
    return _nth_weekday_of_month(ny, nm, 1, 2)


def _render_dday_caption(last_input_date, next_release_date, cycle_days, label):
    """수동 입력 폼 위에 D-day 정보 + 지연 경고 표시"""
    days_since = _days_since(last_input_date) if last_input_date else None
    days_until = _days_until(next_release_date) if next_release_date else None

    # 1) D-day 정보 (다음 발표 + 마지막 입력)
    parts = []
    if next_release_date:
        if days_until is not None:
            if days_until == 0:
                parts.append(f"📅 규칙 기반 예상 발표: **오늘** ({next_release_date})")
            elif days_until > 0:
                parts.append(f"📅 규칙 기반 예상 발표: {next_release_date} (D-{days_until})")
            else:
                parts.append(f"📅 규칙 기반 예상일: {next_release_date} (D+{abs(days_until)} 경과)")
    if last_input_date and days_since is not None:
        parts.append(f"마지막 입력: {last_input_date} (D+{days_since})")
    else:
        parts.append("마지막 입력: ⚪ 기록 없음")

    st.caption("  |  ".join(parts))

    # 2) 발표 주기 + 7일 초과 시 노란 배너 (수집 지연 의심)
    if days_since is not None and days_since > cycle_days + 7:
        st.warning(
            f"⚠️ {label} 마지막 입력 D+{days_since} — "
            f"발표 주기({cycle_days}일) + 7일 초과. 입력 누락 의심."
        )


# ══════════════════════════════════════════════════════════════════════
# 페이지 헤더
# ══════════════════════════════════════════════════════════════════════

st.title("🔧 입력·대사 센터")
st.caption("자동 수집이 안 되는 지표만 수동 입력. 자동 수집 지표는 상단 패널 참조.")
render_manual_source_review(kst_today())
render_aaii_native_review_panel()

st.markdown("---")


# ══════════════════════════════════════════════════════════════════════
# CASH 원장 단일 권위 요약
# ══════════════════════════════════════════════════════════════════════

st.subheader("💵 현재 사용 가능 현금")
render_cash_balance_summary()
render_page_link(
    "pages/04_trades.py",
    label="거래·현금 기록에서 사용 가능 현금 확인·수정",
    icon="💵",
)
render_user_constraints_panel(key_prefix="manual")

try:
    _policy_snapshot = load_latest_strategy_policy_snapshot()
    _migration_state = load_strategy_migration_state()
    if _policy_snapshot:
        _transition_plan = build_structure_transition_plan(
            _policy_snapshot,
            user_constraints=load_effective_user_constraints(),
        )
        _strategy_authority = resolve_strategy_authority(
            _policy_snapshot, _migration_state)
        _missing = _transition_plan.get("missing_inputs") or []
        _user_inputs = _transition_plan.get("user_inputs") or {}
        if _missing:
            st.warning(
                "전환 작업은 시작됐지만 입력 관문이 남았습니다: "
                + ", ".join(_missing)
                + ". 위 현금 묶음을 저장하면 포트폴리오·전환안을 즉시 재평가합니다."
            )
        else:
            if _user_inputs.get("review_state") == "READY_FOR_COMMANDER_REVIEW":
                st.success(
                    f"M1 사령관 검토 입력 완료 · 검토 항목 "
                    f"{_transition_plan.get('action_count', 0)}건. "
                    "아직 실매매·자동 승격은 하지 않습니다."
                )
            else:
                st.info(
                    "구조 데이터는 준비됐지만 비용·위험헌법 입력이 남았습니다. "
                    "입력 전에는 전환 금액을 사전 검토치로만 사용합니다."
                )
        with st.expander(f"{production_policy_display_name()} 전환 상태 보기"):
            st.write(
                f"현재 생산: {_strategy_authority['production_policy_version']} · "
                f"단계: {_strategy_authority['phase']} · "
                f"전환안: {_transition_plan.get('state')}"
            )
            if _transition_plan.get("actions"):
                st.dataframe(_transition_plan["actions"], hide_index=True, width="stretch")
            _funding = _transition_plan.get("funding") or {}
            st.write(
                f"자금 상태: {_funding.get('state') or '—'} · "
                f"비용 후 부족액: "
                f"${float(_funding.get('cash_shortfall_after_cost_usd') or 0):,.2f}"
                if _funding.get("costs_included")
                else f"자금 상태: {_funding.get('state') or '—'} · 비용 입력 대기"
            )
            st.caption("표의 금액은 검토용 추정치이며 주문 수량이나 매매 지시가 아닙니다.")
except Exception as _transition_error:
    st.warning(f"전환 상태 조회 실패 — 기존 생산 정책은 유지됩니다: {_transition_error}")

st.markdown("---")


# ══════════════════════════════════════════════════════════════════════
# 🤖 자동 수집 지표 4종 상태 패널 (v4.7 Phase7④ 신설)
# ══════════════════════════════════════════════════════════════════════

st.subheader("🤖 자동 수집 지표 현황")
st.caption("정기 수집 때 DB에 반영합니다. 관측월·원천 확보 시각·DB 반영일은 서로 다른 정보입니다.")
st.caption("DB 반영일은 공식 발표일이나 원천 최신성 판정이 아닙니다.")

auto_keys = [
    ("ATLANTA_WAGE",   "임금 추적기",            "%",   "monthly"),
    ("NY_FED_EMPIRE",  "NY Fed Empire State", "",    "monthly"),
    ("PHILLY_FED_MFG", "Philly Fed 제조",     "",    "monthly"),
    ("CFNAI",          "Chicago Fed 활동",    "",    "monthly"),
]

auto_cols = st.columns(4)
for col, (kw, label_kr, unit, freq) in zip(auto_cols, auto_keys):
    reading = _market_latest(kw)
    val = reading["value"]
    dates = display_dates(reading, freq, now=datetime.now(timezone.utc))

    # 임계 판정
    thr = SENTIMENT_THRESHOLDS.get(kw, {})
    state_emoji = "⚪"
    state_text = "데이터 없음"
    if val is not None:
        if kw == "ATLANTA_WAGE":
            spiral = thr.get("inflation_spiral", 4.5)
            if val >= spiral:
                state_emoji, state_text = "🔴", f"인플레-임금 나선 (≥{spiral}%)"
            elif val >= spiral - 0.5:
                state_emoji, state_text = "🟡", "임계 근접"
            else:
                state_emoji, state_text = "🟢", "평시"
        elif kw in ("NY_FED_EMPIRE", "PHILLY_FED_MFG"):
            shock = thr.get("shock", -10)
            contraction = thr.get("contraction", 0)
            expansion = thr.get("expansion", 10)
            if val <= shock:
                state_emoji, state_text = "🔴", "급락 충격"
            elif val < contraction:
                state_emoji, state_text = "🟠", "수축"
            elif val >= expansion:
                state_emoji, state_text = "🟢", "강한 확장"
            else:
                state_emoji, state_text = "🟡", "완만한 확장"
        elif kw == "CFNAI":
            recession = thr.get("recession", -0.7)
            below_avg = thr.get("below_avg", 0)
            above_avg = thr.get("above_avg", 0.3)
            if val <= recession:
                state_emoji, state_text = "🔴", "침체 신호"
            elif val < below_avg:
                state_emoji, state_text = "🟡", "평균 이하"
            elif val >= above_avg:
                state_emoji, state_text = "🟢", "확장 가속"
            else:
                state_emoji, state_text = "🟢", "평균 이상"

    # 표시
    with col:
        if val is None:
            st.metric(label=f"{label_kr}", value="N/A", delta=None)
            st.caption("⚪ 자료 조회 실패 — 시스템 상태 확인" if reading["read_state"]=="ERROR" else "⚪ 저장된 값 없음")
        else:
            disp_val = f"{val:+.1f}" if kw in ("NY_FED_EMPIRE", "PHILLY_FED_MFG") else (
                f"{val:+.2f}" if kw == "CFNAI" else f"{val:.1f}{unit}"
            )
            st.metric(label=f"{label_kr}", value=disp_val)
            st.caption(f"{state_emoji} {state_text}")
            st.caption(dates["observation"])
            st.caption(dates["retrieval"])
            st.caption(dates["materialization"])
            if dates["metadata_notice"]:
                st.caption(dates["metadata_notice"])
            if dates["materialization_notice"]:
                st.caption(dates["materialization_notice"])

st.markdown("---")


# ══════════════════════════════════════════════════════════════════════
# ① AAII Bull-Bear Spread (주간) — 매주 목요일 발표
# ══════════════════════════════════════════════════════════════════════

if write_policy() != "LEGACY":
    render_recording_recovery(st)

st.subheader("📊 AAII Bull-Bear Spread (주간)")
st.caption("매주 목요일 발표 | aaii.com/sentiment-survey | 원본 자동화 검증 전 수동 유지")

prev_val, prev_date = _latest("Bull-Bear Spread")
_render_dday_caption(
    last_input_date=prev_date,
    next_release_date=_next_release_bull_bear(),
    cycle_days=7,
    label="Bull-Bear Spread",
)

if prev_val is not None:
    st.info(f"최근 입력값: **{prev_val:.1f}%** ({prev_date})")

if write_policy() != "LEGACY":
    render_api_manual_panel(st, "Bull-Bear Spread")
else:
    with st.form("form_bull_bear"):
        col1, col2 = st.columns(2)
        with col1:
            bb_date = st.date_input(
                "발표일", value=kst_today(), max_value=kst_today(), key="bb_date")
        with col2:
            bb_val = st.number_input(
                "Bull% - Bear% (예: -15.3)",
                min_value=float(MANUAL_INDICATORS["Bull-Bear Spread"]["minimum"]), max_value=float(MANUAL_INDICATORS["Bull-Bear Spread"]["maximum"]),
                value=float(prev_val) if prev_val else 0.0,
                step=0.1, key="bb_val"
            )
        bb_memo = st.text_input("메모 (선택)", key="bb_memo")
        submitted = st.form_submit_button("💾 저장")
        if submitted:
            _save_manual_value(
                bb_date.isoformat(), "Bull-Bear Spread", bb_val, bb_memo,
                f"저장 완료: Bull-Bear Spread = {bb_val:.1f}% ({bb_date})",
            )

st.markdown("---")


# ══════════════════════════════════════════════════════════════════════
# ② ISM 제조업 PMI (월간) — 매월 첫째 영업일 발표
# ══════════════════════════════════════════════════════════════════════

st.subheader("🏭 ISM 제조업 PMI (월간)")
st.caption("매월 첫째 영업일 발표 | ismworld.org | 원본 자동화 검증 전 수동 유지")

prev_ism_m, prev_ism_m_date = _latest("ISM_MANUFACTURING")
_render_dday_caption(
    last_input_date=prev_ism_m_date,
    next_release_date=_next_release_ism_mfg(),
    cycle_days=30,
    label="ISM 제조업",
)

if prev_ism_m is not None:
    st.info(f"최근 입력값: **{prev_ism_m:.1f}** ({prev_ism_m_date})")

if write_policy() != "LEGACY":
    render_api_manual_panel(st, "ISM_MANUFACTURING")
else:
    with st.form("form_ism_mfg"):
        col1, col2 = st.columns(2)
        with col1:
            ism_m_date = st.date_input(
                "발표일", value=kst_today(), max_value=kst_today(), key="ism_m_date")
        with col2:
            ism_m_val = st.number_input(
                "PMI 수치 (기준선 50)",
                min_value=float(MANUAL_INDICATORS["ISM_MANUFACTURING"]["minimum"]), max_value=float(MANUAL_INDICATORS["ISM_MANUFACTURING"]["maximum"]),
                value=float(prev_ism_m) if prev_ism_m else 50.0,
                step=0.1, key="ism_m_val"
            )
        ism_m_memo = st.text_input("메모 (선택)", key="ism_m_memo")
        col_a, col_b = st.columns(2)
        with col_a:
            st.markdown(
                f"{'🟢 확장 (50 이상)' if ism_m_val >= 50 else '🔴 수축 (50 미만)'}",
            )
        submitted = st.form_submit_button("💾 저장")
        if submitted:
            _save_manual_value(
                ism_m_date.isoformat(), "ISM_MANUFACTURING", ism_m_val, ism_m_memo,
                f"저장 완료: ISM 제조업 = {ism_m_val:.1f} ({ism_m_date})",
            )

st.markdown("---")


# ══════════════════════════════════════════════════════════════════════
# ③ ISM 서비스업 PMI (월간) — 매월 셋째 영업일 발표
# ══════════════════════════════════════════════════════════════════════

st.subheader("🏢 ISM 서비스업 PMI (월간)")
st.caption("매월 셋째 영업일 발표 | ismworld.org | 원본 자동화 검증 전 수동 유지")

prev_ism_s, prev_ism_s_date = _latest("ISM_SERVICES")
_render_dday_caption(
    last_input_date=prev_ism_s_date,
    next_release_date=_next_release_ism_svc(),
    cycle_days=30,
    label="ISM 서비스업",
)

if prev_ism_s is not None:
    st.info(f"최근 입력값: **{prev_ism_s:.1f}** ({prev_ism_s_date})")

if write_policy() != "LEGACY":
    render_api_manual_panel(st, "ISM_SERVICES")
else:
    with st.form("form_ism_svc"):
        col1, col2 = st.columns(2)
        with col1:
            ism_s_date = st.date_input(
                "발표일", value=kst_today(), max_value=kst_today(), key="ism_s_date")
        with col2:
            ism_s_val = st.number_input(
                "PMI 수치 (기준선 50)",
                min_value=float(MANUAL_INDICATORS["ISM_SERVICES"]["minimum"]), max_value=float(MANUAL_INDICATORS["ISM_SERVICES"]["maximum"]),
                value=float(prev_ism_s) if prev_ism_s else 50.0,
                step=0.1, key="ism_s_val"
            )
        ism_s_memo = st.text_input("메모 (선택)", key="ism_s_memo")
        submitted = st.form_submit_button("💾 저장")
        if submitted:
            _save_manual_value(
                ism_s_date.isoformat(), "ISM_SERVICES", ism_s_val, ism_s_memo,
                f"저장 완료: ISM 서비스업 = {ism_s_val:.1f} ({ism_s_date})",
            )

st.markdown("---")


# ══════════════════════════════════════════════════════════════════════
# ④ BofA FMS Cash Level (월간) — 매월 둘째 화요일 발표
# ══════════════════════════════════════════════════════════════════════

st.subheader("💵 BofA FMS 현금 비중 (월간)")
st.caption("월간 발표 · 공식 일정은 원출처 확인 | BofA Global Research | 원본 자동화 검증 전 수동 유지")

prev_fms, prev_fms_date = _latest("BofA_FMS_CASH")
_render_dday_caption(
    last_input_date=prev_fms_date,
    next_release_date=_next_release_bofa_fms(),
    cycle_days=30,
    label="BofA FMS",
)

if prev_fms is not None:
    st.info(f"최근 입력값: **{prev_fms:.1f}%** ({prev_fms_date})")

if write_policy() != "LEGACY":
    render_api_manual_panel(st, "BofA_FMS_CASH")
else:
    with st.form("form_fms"):
        col1, col2 = st.columns(2)
        with col1:
            fms_date = st.date_input(
                "발표일", value=kst_today(), max_value=kst_today(), key="fms_date")
        with col2:
            fms_val = st.number_input(
                "현금 비중 % (예: 4.8)",
                min_value=float(MANUAL_INDICATORS["BofA_FMS_CASH"]["minimum"]), max_value=float(MANUAL_INDICATORS["BofA_FMS_CASH"]["maximum"]),
                value=float(prev_fms) if prev_fms else 4.5,
                step=0.1, key="fms_val"
            )
        fms_memo = st.text_input("메모 (선택)", key="fms_memo")

        # 4.0% 이하 = 역발상 매수 신호
        if fms_val <= 4.0:
            st.warning("⚠️ 4.0% 이하 — 역발상 매수 신호 (Annex D 참고)")
        elif fms_val >= 5.0:
            st.success("🟢 5.0% 이상 — 현금 과잉 (시장 비관론 극단)")

        submitted = st.form_submit_button("💾 저장")
        if submitted:
            _save_manual_value(
                fms_date.isoformat(), "BofA_FMS_CASH", fms_val, fms_memo,
                f"저장 완료: BofA FMS Cash = {fms_val:.1f}% ({fms_date})",
            )

st.markdown("---")

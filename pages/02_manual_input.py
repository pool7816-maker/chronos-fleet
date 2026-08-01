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
from datetime import date, datetime, timedelta
from database import (
    get_connection,
    load_authoritative_portfolio_snapshot,
    load_latest,
    load_latest_strategy_cash_reconciliation,
    load_latest_strategy_policy_snapshot,
    load_strategy_migration_state,
    save_manual,
    save_strategy_cash_reconciliation,
)
from config import SENTIMENT_THRESHOLDS
from analyzers.strategy_transition import (
    build_structure_transition_plan,
    resolve_strategy_authority,
)


# ══════════════════════════════════════════════════════════════════════
# 헬퍼 함수
# ══════════════════════════════════════════════════════════════════════

def _latest(keyword):
    """manual_indicators 테이블에서 keyword의 최신값/날짜 반환"""
    try:
        con = get_connection()
        cur = con.execute(
            "SELECT value, date FROM manual_indicators WHERE keyword=? ORDER BY date DESC LIMIT 1",
            (keyword,)
        )
        row = cur.fetchone()
        con.close()
        return row if row else (None, None)
    except Exception:
        return (None, None)


def _market_latest(keyword):
    """market_indicators 테이블에서 keyword의 최신값/날짜 반환 (자동 수집)"""
    try:
        con = get_connection()
        cur = con.execute(
            "SELECT value, date FROM market_indicators WHERE keyword=? ORDER BY date DESC LIMIT 1",
            (keyword,)
        )
        row = cur.fetchone()
        con.close()
        return row if row else (None, None)
    except Exception:
        return (None, None)


def _days_since(date_str):
    """date_str(YYYY-MM-DD) 부터 오늘까지 며칠 경과"""
    if not date_str:
        return None
    try:
        d = datetime.strptime(date_str, "%Y-%m-%d").date()
        return (date.today() - d).days
    except Exception:
        return None


def _days_until(target_date):
    """target_date(date 객체)까지 며칠 남았는지"""
    if not target_date:
        return None
    return (target_date - date.today()).days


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
    today = today or date.today()
    return _next_weekday(today, 3)  # 3 = 목요일


def _next_release_ism_mfg(today=None):
    """ISM 제조업 PMI 다음 발표일 — 매월 첫째 영업일
    이번 달 첫째 영업일이 지났으면 다음 달 첫째 영업일"""
    today = today or date.today()
    this_month_first = _nth_business_day_of_month(today.year, today.month, 1)
    if this_month_first and this_month_first >= today:
        return this_month_first
    nm = today.month + 1
    ny = today.year + (1 if nm == 13 else 0)
    nm = 1 if nm == 13 else nm
    return _nth_business_day_of_month(ny, nm, 1)


def _next_release_ism_svc(today=None):
    """ISM 서비스업 PMI 다음 발표일 — 매월 셋째 영업일"""
    today = today or date.today()
    this_month = _nth_business_day_of_month(today.year, today.month, 3)
    if this_month and this_month >= today:
        return this_month
    nm = today.month + 1
    ny = today.year + (1 if nm == 13 else 0)
    nm = 1 if nm == 13 else nm
    return _nth_business_day_of_month(ny, nm, 3)


def _next_release_bofa_fms(today=None):
    """BofA FMS 다음 발표일 — 매월 둘째 화요일"""
    today = today or date.today()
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
                parts.append(f"📅 다음 발표: **오늘** ({next_release_date})")
            elif days_until > 0:
                parts.append(f"📅 다음 발표: {next_release_date} (D-{days_until})")
            else:
                parts.append(f"📅 직전 발표: {next_release_date} (D+{abs(days_until)} 경과)")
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

st.markdown("---")


# ══════════════════════════════════════════════════════════════════════
# M0 전략 현금·결제가능액 대사
# ══════════════════════════════════════════════════════════════════════

st.subheader("💵 브로커 현금 대사 (M0 관찰용)")
st.caption(
    "브로커 화면의 USD 현금·KRW 현금·결제완료 USD를 한 번에 저장합니다. "
    "세 값의 기준일은 최신 포트폴리오 스냅샷 날짜와 같아야 하며, 저장만으로 "
    "새 전략이 실주문 상태로 승격되지는 않습니다."
)
_cash_latest = load_latest_strategy_cash_reconciliation()
_auth_snapshot = load_authoritative_portfolio_snapshot()
_cash_date_default = date.today()
if _auth_snapshot.get("date"):
    try:
        _cash_date_default = datetime.strptime(
            _auth_snapshot["date"], "%Y-%m-%d").date()
    except ValueError:
        pass

_cash_matches_snapshot = bool(
    _cash_latest.get("found")
    and _cash_latest.get("valid")
    and _cash_latest.get("date") == _auth_snapshot.get("date")
)
if _cash_latest.get("found"):
    _cash_status = "정상 묶음" if _cash_latest.get("valid") else "값 오류"
    st.info(
        f"최근 대사: {_cash_latest.get('date')} · {_cash_status} · "
        f"USD ${(_cash_latest.get('cash_usd') or 0):,.2f} · "
        f"KRW ₩{(_cash_latest.get('cash_krw') or 0):,.0f} · "
        f"결제완료 ${(_cash_latest.get('settled_cash_available_usd') or 0):,.2f}"
    )
else:
    st.warning("아직 완전한 현금 대사 묶음이 없습니다. M0 구조 준비는 통과하지 않습니다.")

if _cash_matches_snapshot:
    st.success(
        "현재 포트폴리오 기준일의 현금 대사가 완료됐습니다. 지금 다시 입력할 필요가 없습니다. "
        "입출금·환전·미결제 주문으로 금액이 바뀌거나 새 기준일 스냅샷이 생길 때만 갱신하세요."
    )
elif _auth_snapshot.get("date"):
    st.warning(
        f"최신 포트폴리오 기준일 {_auth_snapshot['date']}과 일치하는 현금 대사가 필요합니다."
    )

with st.expander("현금 값 변경·재대사", expanded=not _cash_matches_snapshot):
    with st.form("form_strategy_cash_reconciliation"):
        _cash_cols = st.columns(2)
        with _cash_cols[0]:
            _cash_asof = st.date_input(
                "브로커 기준일", value=_cash_date_default, key="strategy_cash_asof")
            _broker_cash_usd = st.number_input(
                "USD 현금", min_value=0.0,
                value=float(_cash_latest.get("cash_usd") or 0.0),
                step=1.0, format="%.2f", key="strategy_cash_usd")
        with _cash_cols[1]:
            _broker_cash_krw = st.number_input(
                "KRW 현금", min_value=0.0,
                value=float(_cash_latest.get("cash_krw") or 0.0),
                step=1000.0, format="%.0f", key="strategy_cash_krw")
            _settled_cash_usd = st.number_input(
                "결제완료·주문가능 USD", min_value=0.0,
                value=float(_cash_latest.get("settled_cash_available_usd") or 0.0),
                step=1.0, format="%.2f", key="strategy_settled_cash_usd")
        _cash_memo = st.text_input(
            "대사 메모 (선택)", key="strategy_cash_memo",
            placeholder="예: 브로커 잔고 화면 확인")
        _cash_submit = st.form_submit_button("💾 현금 3개 값 원자 저장")
        if _cash_submit:
            try:
                save_strategy_cash_reconciliation(
                    _cash_asof.isoformat(),
                    cash_usd=_broker_cash_usd,
                    cash_krw=_broker_cash_krw,
                    settled_cash_available_usd=_settled_cash_usd,
                    memo=_cash_memo,
                )
            except Exception as _cash_error:
                st.error(f"현금 대사 저장 실패 — 기존 묶음은 보존됩니다: {_cash_error}")
            else:
                if _auth_snapshot.get("date") != _cash_asof.isoformat():
                    st.warning(
                        "저장은 완료됐지만 최신 포트폴리오 스냅샷 날짜와 다릅니다. "
                        "다음 수집의 M0 현금 대사는 아직 통과하지 않습니다."
                    )
                else:
                    st.success("현금 3개 값을 같은 기준일로 저장했습니다.")

try:
    _policy_snapshot = load_latest_strategy_policy_snapshot()
    _migration_state = load_strategy_migration_state()
    if _policy_snapshot:
        _transition_plan = (
            _policy_snapshot.get("transition_plan")
            or build_structure_transition_plan(_policy_snapshot)
        )
        _strategy_authority = resolve_strategy_authority(
            _policy_snapshot, _migration_state)
        _missing = _transition_plan.get("missing_inputs") or []
        if _missing:
            st.warning(
                "전환 작업은 시작됐지만 입력 관문이 남았습니다: "
                + ", ".join(_missing)
                + ". 위 현금 묶음을 저장한 뒤 다음 정기 수집에서 자동 재평가됩니다."
            )
        else:
            st.success(
                f"전환 계획 입력 준비 완료 · 검토 항목 "
                f"{_transition_plan.get('action_count', 0)}건. "
                "아직 실매매·자동 승격은 하지 않습니다."
            )
        with st.expander("새 전략 전환 상태 보기"):
            st.write(
                f"현재 생산: {_strategy_authority['production_policy_version']} · "
                f"단계: {_strategy_authority['phase']} · "
                f"전환안: {_transition_plan.get('state')}"
            )
            if _transition_plan.get("actions"):
                st.dataframe(_transition_plan["actions"], hide_index=True, width="stretch")
            st.caption("표의 금액은 검토용 추정치이며 주문 수량이나 매매 지시가 아닙니다.")
except Exception as _transition_error:
    st.warning(f"전환 상태 조회 실패 — 기존 생산 정책은 유지됩니다: {_transition_error}")

st.markdown("---")


# ══════════════════════════════════════════════════════════════════════
# 🤖 자동 수집 지표 4종 상태 패널 (v4.7 Phase7④ 신설)
# ══════════════════════════════════════════════════════════════════════

st.subheader("🤖 자동 수집 지표 현황")
st.caption("FRED API 매일 09:00 KST `collect_all.py` 실행 시 자동 갱신")

auto_keys = [
    ("ATLANTA_WAGE",   "임금 추적기",            "%",   "monthly"),
    ("NY_FED_EMPIRE",  "NY Fed Empire State", "",    "monthly"),
    ("PHILLY_FED_MFG", "Philly Fed 제조",     "",    "monthly"),
    ("CFNAI",          "Chicago Fed 활동",    "",    "monthly"),
]

auto_cols = st.columns(4)
for col, (kw, label_kr, unit, freq) in zip(auto_cols, auto_keys):
    val, dt = _market_latest(kw)
    days = _days_since(dt) if dt else None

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
            st.caption("⚪ 수집 실패 — collect_all 점검 필요")
        else:
            disp_val = f"{val:+.1f}" if kw in ("NY_FED_EMPIRE", "PHILLY_FED_MFG") else (
                f"{val:+.2f}" if kw == "CFNAI" else f"{val:.1f}{unit}"
            )
            st.metric(label=f"{label_kr}", value=disp_val)
            st.caption(f"{state_emoji} {state_text}")
            if dt and days is not None:
                # 자동 수집은 매일 collect_all에서 같은 값 갱신.
                # 마지막 수집 날짜가 7일 이상 지났으면 collect_all 멈춘 것
                if days > 7:
                    st.caption(f"⚠️ 최종 수집 D+{days} (collect_all 점검 필요)")
                else:
                    st.caption(f"📅 {dt} (D+{days})")

st.markdown("---")


# ══════════════════════════════════════════════════════════════════════
# ① AAII Bull-Bear Spread (주간) — 매주 목요일 발표
# ══════════════════════════════════════════════════════════════════════

st.subheader("📊 AAII Bull-Bear Spread (주간)")
st.caption("매주 목요일 발표 | aaii.com/sentiment-survey | 수동 영구 유지")

prev_val, prev_date = _latest("Bull-Bear Spread")
_render_dday_caption(
    last_input_date=prev_date,
    next_release_date=_next_release_bull_bear(),
    cycle_days=7,
    label="Bull-Bear Spread",
)

if prev_val is not None:
    st.info(f"최근 입력값: **{prev_val:.1f}%** ({prev_date})")

with st.form("form_bull_bear"):
    col1, col2 = st.columns(2)
    with col1:
        bb_date = st.date_input("발표일", value=date.today(), key="bb_date")
    with col2:
        bb_val = st.number_input(
            "Bull% - Bear% (예: -15.3)",
            min_value=-100.0, max_value=100.0,
            value=float(prev_val) if prev_val else 0.0,
            step=0.1, key="bb_val"
        )
    bb_memo = st.text_input("메모 (선택)", key="bb_memo")
    submitted = st.form_submit_button("💾 저장")
    if submitted:
        save_manual(bb_date.isoformat(), "Bull-Bear Spread", bb_val, bb_memo)
        st.success(f"저장 완료: Bull-Bear Spread = {bb_val:.1f}% ({bb_date})")

st.markdown("---")


# ══════════════════════════════════════════════════════════════════════
# ② ISM 제조업 PMI (월간) — 매월 첫째 영업일 발표
# ══════════════════════════════════════════════════════════════════════

st.subheader("🏭 ISM 제조업 PMI (월간)")
st.caption("매월 첫째 영업일 발표 | ismworld.org | 수동 영구 유지")

prev_ism_m, prev_ism_m_date = _latest("ISM_MANUFACTURING")
_render_dday_caption(
    last_input_date=prev_ism_m_date,
    next_release_date=_next_release_ism_mfg(),
    cycle_days=30,
    label="ISM 제조업",
)

if prev_ism_m is not None:
    st.info(f"최근 입력값: **{prev_ism_m:.1f}** ({prev_ism_m_date})")

with st.form("form_ism_mfg"):
    col1, col2 = st.columns(2)
    with col1:
        ism_m_date = st.date_input("발표일", value=date.today(), key="ism_m_date")
    with col2:
        ism_m_val = st.number_input(
            "PMI 수치 (기준선 50)",
            min_value=0.0, max_value=100.0,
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
        save_manual(ism_m_date.isoformat(), "ISM_MANUFACTURING", ism_m_val, ism_m_memo)
        st.success(f"저장 완료: ISM 제조업 = {ism_m_val:.1f} ({ism_m_date})")

st.markdown("---")


# ══════════════════════════════════════════════════════════════════════
# ③ ISM 서비스업 PMI (월간) — 매월 셋째 영업일 발표
# ══════════════════════════════════════════════════════════════════════

st.subheader("🏢 ISM 서비스업 PMI (월간)")
st.caption("매월 셋째 영업일 발표 | ismworld.org | 수동 영구 유지")

prev_ism_s, prev_ism_s_date = _latest("ISM_SERVICES")
_render_dday_caption(
    last_input_date=prev_ism_s_date,
    next_release_date=_next_release_ism_svc(),
    cycle_days=30,
    label="ISM 서비스업",
)

if prev_ism_s is not None:
    st.info(f"최근 입력값: **{prev_ism_s:.1f}** ({prev_ism_s_date})")

with st.form("form_ism_svc"):
    col1, col2 = st.columns(2)
    with col1:
        ism_s_date = st.date_input("발표일", value=date.today(), key="ism_s_date")
    with col2:
        ism_s_val = st.number_input(
            "PMI 수치 (기준선 50)",
            min_value=0.0, max_value=100.0,
            value=float(prev_ism_s) if prev_ism_s else 50.0,
            step=0.1, key="ism_s_val"
        )
    ism_s_memo = st.text_input("메모 (선택)", key="ism_s_memo")
    submitted = st.form_submit_button("💾 저장")
    if submitted:
        save_manual(ism_s_date.isoformat(), "ISM_SERVICES", ism_s_val, ism_s_memo)
        st.success(f"저장 완료: ISM 서비스업 = {ism_s_val:.1f} ({ism_s_date})")

st.markdown("---")


# ══════════════════════════════════════════════════════════════════════
# ④ BofA FMS Cash Level (월간) — 매월 둘째 화요일 발표
# ══════════════════════════════════════════════════════════════════════

st.subheader("💵 BofA FMS 현금 비중 (월간)")
st.caption("매월 둘째 화요일 발표 | BofA Global Research | 자동화 불가 — 수동 영구 유지")

prev_fms, prev_fms_date = _latest("BofA_FMS_CASH")
_render_dday_caption(
    last_input_date=prev_fms_date,
    next_release_date=_next_release_bofa_fms(),
    cycle_days=30,
    label="BofA FMS",
)

if prev_fms is not None:
    st.info(f"최근 입력값: **{prev_fms:.1f}%** ({prev_fms_date})")

with st.form("form_fms"):
    col1, col2 = st.columns(2)
    with col1:
        fms_date = st.date_input("발표일", value=date.today(), key="fms_date")
    with col2:
        fms_val = st.number_input(
            "현금 비중 % (예: 4.8)",
            min_value=0.0, max_value=20.0,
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
        save_manual(fms_date.isoformat(), "BofA_FMS_CASH", fms_val, fms_memo)
        st.success(f"저장 완료: BofA FMS Cash = {fms_val:.1f}% ({fms_date})")

st.markdown("---")

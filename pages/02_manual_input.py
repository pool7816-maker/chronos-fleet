# ══════════════════════════════════════════════════════════════════════
# pages/02_manual_input.py
#
# 크로노스 함대 — 수동 입력 허브
# Bull-Bear Spread, ISM, BofA FMS 수동 입력 + 포트폴리오 현재 비중 입력
#
# 사용법:
#   streamlit run app.py 후 사이드바에서 접근
# ══════════════════════════════════════════════════════════════════════

import streamlit as st
from datetime import date, timedelta
from database import save_manual, save_portfolio_holdings, get_connection

st.title("✏️ 수동 입력 허브")
st.caption("자동 수집이 안 되는 지표와 포트폴리오 현재 비중을 입력합니다.")

# ── 최근 입력값 조회 헬퍼 ─────────────────────
def _latest(keyword):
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

st.markdown("---")

# ══════════════════════════════════════════════
# ① AAII Bull-Bear Spread (주간)
# ══════════════════════════════════════════════

st.subheader("📊 AAII Bull-Bear Spread (주간)")
st.caption("매주 목요일 발표 | aaii.com/sentiment-survey")

prev_val, prev_date = _latest("Bull-Bear Spread")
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

# ══════════════════════════════════════════════
# ② ISM 제조업 PMI (월간)
# ══════════════════════════════════════════════

st.subheader("🏭 ISM 제조업 PMI (월간)")
st.caption("매월 첫째 영업일 발표 | ismworld.org")

prev_ism_m, prev_ism_m_date = _latest("ISM_MANUFACTURING")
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

# ══════════════════════════════════════════════
# ③ ISM 서비스업 PMI (월간)
# ══════════════════════════════════════════════

st.subheader("🏢 ISM 서비스업 PMI (월간)")
st.caption("매월 셋째 영업일 발표 | ismworld.org")

prev_ism_s, prev_ism_s_date = _latest("ISM_SERVICES")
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

# ══════════════════════════════════════════════
# ④ BofA FMS Cash Level (월간)
# ══════════════════════════════════════════════

st.subheader("💵 BofA FMS 현금 비중 (월간)")
st.caption("매월 중순 발표 | BofA Global Research")

prev_fms, prev_fms_date = _latest("BofA_FMS_CASH")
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


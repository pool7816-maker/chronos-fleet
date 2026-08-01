"""크로노스 함대 Streamlit 진입점 — Phase 41 명시적 운용 메뉴."""

import streamlit as st

from ui.app_shell import render_sidebar_health


st.set_page_config(
    page_title="크로노스 함대",
    page_icon="⚓",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.sidebar.title("⚓ 크로노스 함대")
st.sidebar.caption("현재 상태 → 전략 → 포트폴리오 → 실행")

pages = {
    "오늘의 운용": [
        st.Page("pages/01_current_status.py", title="현재 전황", icon="📡", default=True),
        st.Page("pages/01_strategy_tactics.py", title="전략·전술", icon="🧭"),
        st.Page("pages/01_portfolio.py", title="포트폴리오", icon="💼"),
        st.Page("pages/09_ask.py", title="AI 상담", icon="💬"),
    ],
    "실행·기록": [
        st.Page("pages/04_trades.py", title="거래·현금 기록", icon="🧾"),
        st.Page("pages/02_manual_input.py", title="입력·대사 센터", icon="🔧"),
        st.Page("pages/08_review_journal.py", title="투자 일지·리뷰", icon="📓"),
    ],
    "분석·연구": [
        st.Page("pages/03_history.py", title="시장·전략 이력", icon="📈"),
        st.Page("pages/07_ai_analysis.py", title="AI 정밀 분석", icon="🔬"),
        st.Page("pages/06_backtest.py", title="백테스트 연구실", icon="🧪"),
        st.Page("pages/05_performance.py", title="성과·벤치마크", icon="📊"),
    ],
    "시스템": [
        st.Page("pages/10_system_health.py", title="시스템 상태·복구", icon="🩺"),
    ],
}

navigation = st.navigation(pages)
render_sidebar_health()
navigation.run()

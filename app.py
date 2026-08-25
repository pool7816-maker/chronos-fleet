"""크로노스 함대 Streamlit 진입점 — Phase 41 명시적 운용 메뉴."""

import streamlit as st

from config import APP_NAVIGATION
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
    group["section"]: [
        st.Page(
            page["file"],
            title=page["title"],
            icon=page["icon"],
            default=bool(page.get("default")),
        )
        for page in group["pages"]
    ]
    for group in APP_NAVIGATION
}

navigation = st.navigation(pages)
render_sidebar_health()
navigation.run()

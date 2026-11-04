"""크로노스 함대 Streamlit 진입점 — Phase 41 명시적 운용 메뉴."""

import streamlit as st

from config import APP_NAVIGATION
from ui.app_shell import render_sidebar_health
from write_authority import legacy_interface, policy as write_policy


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
if write_policy() != "LEGACY":
    st.sidebar.info("매매·현금·배당·수동 지표는 각 화면에서 미리보기 후 기록할 수 있습니다. 위성·판단·결산 등은 안내된 공통 기록 화면에서 진행하세요.")
with legacy_interface():
    render_sidebar_health()
    navigation.run()

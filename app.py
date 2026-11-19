"""크로노스 함대 Streamlit 운용 메뉴."""

import streamlit as st

from config import APP_NAVIGATION
from ui.app_shell import render_sidebar_health
from write_authority import legacy_interface


st.set_page_config(
    page_title="크로노스 함대",
    page_icon="⚓",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.sidebar.title("⚓ 크로노스 함대")

pages = {
    group["section"]: [
        st.Page(
            page["file"],
            title=page["title"],
            icon=page["icon"],
            default=bool(page.get("default")),
            visibility=page.get("visibility", "visible"),
        )
        for page in group["pages"]
    ]
    for group in APP_NAVIGATION
}

navigation = st.navigation(pages)
with legacy_interface():
    render_sidebar_health()
    navigation.run()

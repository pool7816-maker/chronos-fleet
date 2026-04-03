# ══════════════════════════════════════════════════════════════════════
# app.py
#
# 크로노스 함대 Streamlit 앱 진입점
#
# 사용법:
#   streamlit run app.py
# ══════════════════════════════════════════════════════════════════════

import streamlit as st

st.set_page_config(
    page_title="크로노스 함대",
    page_icon="⚓",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.sidebar.title("⚓ 크로노스 함대")
st.sidebar.markdown("---")
st.sidebar.caption("v5.0 | QLD·RSSB·EDV·RSSY·KMLM·CTA·GDE·AVUV")

st.title("⚓ 크로노스 함대 — 전략 사령부")
st.info("좌측 메뉴에서 페이지를 선택하세요. 페이지는 순차적으로 구현됩니다.")
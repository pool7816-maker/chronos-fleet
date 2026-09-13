"""Non-AI tax evidence entry point. Loading the panel does not query tax data."""
import streamlit as st

from advisor.tax_review import render_tax_review
from database import kst_today


def render_tax_review_panel() -> None:
    with st.expander("💰 세금 자료 확인"):
        st.caption("저장 거래의 실현손익 추정과 원가 확인 대상을 조회합니다. AI API 키는 필요하지 않습니다.")
        year = st.number_input("확인할 연도", min_value=1900, max_value=kst_today().year,
                               value=kst_today().year, step=1, key="tax_review_year")
        if st.button("💰 세금 자료 확인", key="btn_tax"):
            with st.spinner("실현손익 자료 확인 중..."):
                try:
                    from analyzers.regime import _calc_realized_gains
                    estimate = _calc_realized_gains(int(year))
                except Exception:
                    st.error("세금 자료를 읽지 못했습니다. 손익·세액이 0원이라는 뜻이 아닙니다.")
                    return
                st.markdown(render_tax_review(estimate, int(year)))

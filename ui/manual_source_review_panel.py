"""Explicit text-only preview for Streamlit; financial writes use the shared app."""
import hashlib

from manual_source_review import MAX_TEXT_BYTES, review_excerpt, supported_indicators


def render_manual_source_review(today):
    import streamlit as st

    with st.expander("ISM·FMS 원문에서 수치 확인"):
        st.caption("사용할 수 있는 원문의 대상월과 현재값 주변 문장만 선택하세요. 텍스트를 로컬에서 분석하며 저장하지 않습니다.")
        specs = {s.keyword: s for s in supported_indicators()}
        with st.form("monthly_source_excerpt"):
            keyword = st.selectbox("원문 지표", list(specs), index=None,
                                   format_func=lambda code: specs[code].label_kr)
            month_day = st.date_input("원문 대상월 선택 · 일자는 사용하지 않음", value=None, max_value=today)
            # input-governance: allow-free-text — user-selected source text is narrative evidence, never a category.
            text = st.text_area("대상월·현재값 주변 원문", max_chars=MAX_TEXT_BYTES)
            submitted = st.form_submit_button("원문 수치 확인")
        if submitted:
            if keyword is None or month_day is None:
                st.warning("지표와 대상월을 선택하세요.")
                return
            try:
                result = review_excerpt({"keyword": keyword, "text": text,
                    "observation_month": month_day.strftime("%Y-%m"),
                    "expected_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()}, as_of=today)
            except (ValueError, UnicodeError) as exc:
                st.warning(str(exc))
                return
            st.info(result["message"])
            if result["candidate"]:
                candidate = result["candidate"]
                st.metric(specs[keyword].label_kr, f"{candidate['value']:g} {candidate['unit']}")
                st.caption(f"원문 대상월 {candidate['observation_month']} · 원문 {candidate['line_number']}행 · 원천 진위 미인증")
                st.text(candidate["evidence_text"])
                st.caption("확인한 자료의 저장은 PC·모바일 앱의 ‘수동 관측값과 개인 비용·위험 제약’에서 진행하세요. 그 화면에서도 원문 입력 보조를 사용할 수 있습니다.")

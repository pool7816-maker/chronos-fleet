"""External texts can be saved/read without a model, API key, or analysis call."""
import streamlit as st

from database import kst_today, save_external_intelligence
from external_intelligence import (
    REPORT_SOURCES, REPORT_TYPES, MAX_REPORT_CHARS,
    source_label, report_type_label, list_reports, read_report,
)


def render_external_intelligence_panel():
    st.caption("기존 외부 자료 DB에 원문만 보관합니다. AI 분석·현재 시장 대조는 실행하지 않습니다.")
    from ui.recording_routes import legacy_writes_allowed, render_common_recording_link
    if not legacy_writes_allowed():
        render_common_recording_link(st, "외부 원문 보관")
    else:
        with st.form("external_raw_save"):
            stored_date = st.date_input("보관일", value=kst_today(), max_value=kst_today(), key="external_stored_date")
            st.caption("보관일은 원출처 발표일이 아닙니다. 발표일·제목·링크는 원문에 포함해 주세요.")
            source = st.selectbox("출처", options=list(REPORT_SOURCES), format_func=source_label, key="external_source")
            kind = st.selectbox("유형", options=list(REPORT_TYPES), format_func=report_type_label, key="external_type")
            raw = st.text_area("리포트 원문", height=250, key="external_raw")
            st.caption(f"최대 {MAX_REPORT_CHARS:,}자. 한도를 넘으면 일부만 저장하지 않고 저장을 거부합니다.")
            if st.form_submit_button("원문만 저장", key="external_save"):
                if not raw.strip():
                    st.error("저장할 원문을 입력해 주세요.")
                elif len(raw) > MAX_REPORT_CHARS:
                    st.error(f"원문이 {len(raw):,}자로 보관 한도를 넘었습니다. 저장하지 않았습니다.")
                elif save_external_intelligence(stored_date.isoformat(), source, kind, raw, "", 0, ""):
                    st.success("원문을 저장했습니다. AI 분석·충돌 검증은 수행하지 않았습니다.")
                else:
                    st.error("원문 저장에 실패했습니다. 입력은 남겨두었습니다. DB 상태와 저장 권한을 확인하세요.")

    st.subheader("외부 자료 보관함")
    page = int(st.number_input("목록 페이지", min_value=1, value=1, step=1, key="external_archive_page"))
    try:
        listing = list_reports(page)
    except Exception:
        st.error("보관함을 읽지 못했습니다. 자료 없음과는 다릅니다.")
        return
    st.caption(f"전체 {listing['total']:,}건 · {page}/{listing['page_count']}페이지 · 페이지당 최대 50건")
    if not listing["rows"]:
        st.info("이 페이지에 자료가 없습니다." if listing["total"] else "저장된 외부 자료가 없습니다.")
        return
    labels = {row["id"]: f"#{row['id']} · {row['date']} · {source_label(row['source'])} · {report_type_label(row['report_type'])}"
              for row in listing["rows"]}
    selected = st.selectbox("자료 선택", options=list(labels), format_func=labels.get, key="external_archive_id")
    if st.button("본문 보기", key="external_archive_read"):
        try:
            report = read_report(selected)
        except Exception:
            st.error("본문을 읽지 못했거나 안전한 조회 크기를 초과했습니다. 일부만 정상 본문으로 표시하지 않습니다.")
            return
        if report is None:
            st.warning("선택한 자료가 없습니다. 목록을 다시 확인하세요.")
            return
        st.caption("저장된 원문 전체입니다. 과거 저장 시 잘린 부분이나 원출처 완전성이 복구·검증됐다는 뜻은 아닙니다.")
        st.text(report["raw_text"])
        if report["summary"]:
            st.markdown("**과거 저장 AI 요약 — 현재 판단·검증 결과가 아님**")
            st.text(report["summary"])
        else:
            st.caption("저장된 AI 요약이 없습니다. AI 대조를 완료한 자료로 취급하지 않습니다.")
        if report["historical_conflict_flag"]:
            st.warning("과거 충돌 표시가 있습니다. 현재 시스템과 다시 대조한 결과는 아닙니다.")

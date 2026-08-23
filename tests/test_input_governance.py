from datetime import date
from pathlib import Path

from ui.input_governance import (
    FREE_TEXT_EXCEPTION_MARKER,
    audit_streamlit_free_text_source,
    audit_streamlit_free_text_tree,
    parse_optional_iso_date,
    serialize_optional_iso_date,
)


ROOT = Path(__file__).resolve().parents[1]


def test_current_app_has_no_unapproved_free_text_classification_inputs():
    assert audit_streamlit_free_text_tree(ROOT) == []


def test_structured_category_and_date_text_inputs_are_rejected():
    findings = audit_streamlit_free_text_source(
        'st.text_input("위험 분류")\nst.text_input("평가 기준일")\n')
    assert [item.label for item in findings] == ["위험 분류", "평가 기준일"]


def test_narrative_search_and_open_identifier_inputs_are_allowed():
    source = (
            (
                'st.text_input("메모")\n'
            'st.text_input("티커 검색")\n'
            'st.text_input("외부 문서·ID")\n'
            'st.text_area("리포트 원문")\n'
            )
    )
    assert audit_streamlit_free_text_source(source) == []


def test_explicit_reasoned_exception_is_allowed():
    source = (
            (
                f'# {FREE_TEXT_EXCEPTION_MARKER} — 정량값과 정성 원칙을 함께 보존\n'
                'column.text_input(f"{label} · 값")\n'
            )
    )
    assert audit_streamlit_free_text_source(source) == []


def test_optional_dates_are_standardized_without_erasing_legacy_values():
    parsed, legacy = parse_optional_iso_date("2026-08-24")
    assert parsed == date(2026, 8, 24)
    assert legacy is None
    assert serialize_optional_iso_date(parsed) == "2026-08-24"

    parsed, legacy = parse_optional_iso_date("작년 11월")
    assert parsed is None
    assert legacy == "작년 11월"
    assert serialize_optional_iso_date(None, legacy) == "작년 11월"
    assert serialize_optional_iso_date(None) is None


def test_trade_page_uses_date_widgets_for_editable_dates():
    source = (ROOT / "pages" / "04_trades.py").read_text(encoding="utf-8")
    assert 'st.text_input("날짜 (YYYY-MM-DD)"' not in source
    assert '"외부 평가 기준일 (선택)"' in source
    assert "edit_date = st.date_input(" in source

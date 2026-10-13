"""새 전략 전환 화면의 정보 우선순위와 밴드 묶음 계약."""

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_strategy_page_shows_v2_production_transition_before_archived_reference():
    source = (ROOT / "pages" / "01_strategy_tactics.py").read_text(encoding="utf-8")

    assert source.index('st.subheader(f"{production_policy_display_name()} 전환 운용")') < source.index(
        'f"보관된 기존 전략 v5 비교 결과 · {len(actions)}건"'
    )
    assert 'with st.expander(title, expanded=False):' in source
    assert 'st.subheader(f"오늘의 실제 운용' not in source
    assert "canonical 계산기와 사용자 승인이 필요합니다" in source


def test_candidate_band_rows_are_rendered_as_separate_cards():
    components = (ROOT / "ui" / "console_components.py").read_text(encoding="utf-8")
    strategy = (ROOT / "pages" / "01_strategy_tactics.py").read_text(encoding="utf-8")
    portfolio = (ROOT / "pages" / "01_portfolio.py").read_text(encoding="utf-8")

    assert "def render_band_card" in components
    assert "with st.container(border=True):" in components
    assert strategy.count("render_band_card(row)") == 2
    assert portfolio.count("render_band_card(row)") == 2


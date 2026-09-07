from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_trade_entry_sections_follow_operating_order():
    source = (ROOT / "pages" / "04_trades.py").read_text(encoding="utf-8")
    portfolio_index = source.index('st.subheader("➕ 포트폴리오 매매 입력")')
    satellite_index = source.index('st.subheader("🛸 위성 매매")')
    cash_index = source.index('st.subheader("💵 현금 입출금")')
    assert portfolio_index < satellite_index < cash_index


def test_satellite_classification_uses_selectors_not_comma_separated_free_text():
    source = (ROOT / "pages" / "04_trades.py").read_text(encoding="utf-8")
    assert "concentration_group_options" in source
    assert "risk_tag_options" in source
    assert "위험 노출 태그 (선택, 쉼표 구분)" not in source
    assert "1) 주 집중그룹 · 하나 선택 · 4% 판정" in source
    assert "2) 겹치는 위험 노출 · 복수 선택 · 설명용" in source
    assert "risk_tag_option_label" in source


def test_recommendation_is_not_an_implicit_saved_default():
    source = (ROOT / "pages" / "04_trades.py").read_text(encoding="utf-8")
    assert "추천안을 선택란에 넣기" in source
    assert "추천은 아직 확정값이 아닙니다" in source
    assert 'or str(_sat_recommended.get("group") or "")' not in source
    assert 'or str(_edit_recommended.get("group") or "")' not in source
    assert "_sat_tag_default = canonical_risk_tags" in source
    assert "_edit_tag_default = canonical_risk_tags" in source


def test_portfolio_exposes_grouped_satellite_view():
    source = (ROOT / "pages" / "01_portfolio.py").read_text(encoding="utf-8")
    assert "build_satellite_group_view" in source
    assert "위성 집중그룹" in source
    assert "4%까지 잔여" in source
    assert "확정 집중그룹" in source
    assert "기타·분류 재검토는 실제 산업군이 아니어서" in source
    assert "초과 {abs(float(headroom)):.2f}%p" in source

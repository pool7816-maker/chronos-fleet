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


def test_portfolio_exposes_grouped_satellite_view():
    source = (ROOT / "pages" / "01_portfolio.py").read_text(encoding="utf-8")
    assert "build_satellite_group_view" in source
    assert "위성 집중그룹" in source
    assert "4%까지 잔여" in source

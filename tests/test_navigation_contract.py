from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_navigation_has_required_order_and_titles():
    text = (ROOT / "app.py").read_text(encoding="utf-8")
    labels = [
        "현재 전황", "전략·전술", "포트폴리오", "AI 상담",
        "거래·현금 기록", "입력·대사 센터", "투자 일지·리뷰",
        "시장·전략 이력", "AI 정밀 분석", "백테스트 연구실", "성과·벤치마크",
        "시스템 상태·복구",
    ]
    positions = [text.index(f'title="{label}"') for label in labels]
    assert positions == sorted(positions)


def test_subpages_do_not_call_set_page_config():
    offenders = []
    for path in (ROOT / "pages").glob("*.py"):
        if "st.set_page_config" in path.read_text(encoding="utf-8"):
            offenders.append(path.name)
    assert offenders == []


def test_current_status_uses_dynamic_tactic_count_and_separates_summary_from_raw():
    text = (ROOT / "pages" / "01_current_status.py").read_text(encoding="utf-8")

    assert "(12개" not in text
    assert "len(_risk_rows)" in text
    assert '"적용 범위"' in text
    assert '"발표주기"' in text
    assert '"원천 시리즈"' in text

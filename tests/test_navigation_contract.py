from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_navigation_has_required_order_and_titles():
    from config import APP_NAVIGATION

    pages = [page for group in APP_NAVIGATION for page in group["pages"]]
    assert [page["title"] for page in pages if page.get("visibility") != "hidden"] == [
        "오늘", "보유·거래", "전략·연구", "성과", "관리",
    ]
    assert [page["id"] for page in pages if page.get("default")] == ["current_status"]
    assert {page["id"] for page in pages if page.get("visibility") == "hidden"} == {
        "trades", "manual_input", "review_journal", "history",
    }


def test_related_pages_link_to_registered_hidden_routes():
    from config import PAGES

    relationship = {
        "trades": "portfolio",
        "manual_input": "system_health",
        "review_journal": "performance",
        "history": "strategy_tactics",
    }
    pages = {page["id"]: page for page in PAGES}
    for child, parent in relationship.items():
        assert pages[child]["file"] in (ROOT / pages[parent]["file"]).read_text(encoding="utf-8")


def test_navigation_registry_excludes_archived_pages_and_app_uses_registry():
    from config import APP_NAVIGATION

    files = {
        page["file"]
        for group in APP_NAVIGATION
        for page in group["pages"]
    }
    assert "pages/01_dashboard.py" not in files
    assert "pages/05_comparison.py" not in files
    assert "pages/06_backtest.py" not in files
    app_text = (ROOT / "app.py").read_text(encoding="utf-8")
    assert "from config import APP_NAVIGATION" in app_text
    assert "pages/06_backtest.py" not in app_text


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

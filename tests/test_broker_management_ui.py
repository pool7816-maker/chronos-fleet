"""Verify consolidated broker controls keep their individual read boundaries."""

from pathlib import Path

from streamlit.testing.v1 import AppTest


def _app():
    from ui.broker_management_panel import render_broker_management_panel

    render_broker_management_panel()


def test_management_keeps_all_broker_controls_and_reads_only_selected_review(monkeypatch):
    from tests.test_broker_review import make_review

    reads = []

    def load_review():
        reads.append("review")
        return make_review()

    def unexpected_read():
        reads.append("other")
        raise AssertionError("Each evidence loader requires its own explicit click")

    monkeypatch.setattr("broker_review_store.load_latest_review", load_review)
    for path in (
        "broker_review_store.load_latest_trade_candidates",
        "broker_rollforward_store.load_latest_fx_review",
        "broker_rollforward_store.load_latest_history_review",
        "broker_collection_review.load_broker_collection_review",
        "server_monitor.read_broker_status",
        "broker_sync_review.load_sync_review",
        "broker_sync_snapshot.load_account_snapshot",
    ):
        monkeypatch.setattr(path, unexpected_read)

    app = AppTest.from_function(_app).run()
    assert not app.exception and not app.error
    assert {button.key for button in app.button} == {
        "broker_review_load", "broker_candidates_load", "broker_fx_review_load",
        "broker_history_reconciliation_load", "broker_collection_monitor_load",
        "broker_collection_load", "broker_sync_load",
    }
    assert reads == []

    app.button(key="broker_review_load").click().run()
    assert not app.exception and not app.error and app.dataframe
    assert reads == ["review"]
    app.run()
    assert not app.exception and not app.error and app.dataframe
    assert reads == ["review"]


def test_management_dividend_report_requires_explicit_review(temp_db, monkeypatch):
    calls = []

    def load():
        calls.append("review")
        return {"status": "READY", "read_only": True, "through_day": "2026-11-18",
                "counts": {"dividend": 0, "existing_overlap": 0, "source_only": 0,
                           "confirmed_usd_net": 0, "confirmed_tax_link": 0, "missing_native_days": 1},
                "dividends": [], "withholding": []}

    monkeypatch.setattr("broker_meritz_dividend_review.load_review", load)
    filename = Path(__file__).resolve().parents[1] / "pages/10_system_health.py"
    app = AppTest.from_file(filename, default_timeout=30).run()
    assert not app.exception
    assert not any(button.key == "meritz_dividend_review_load" for button in app.button)
    app.radio(key="management_view").set_value("broker").run()
    assert not app.exception and calls == []
    app.button(key="meritz_dividend_review_load").click().run()
    assert not app.exception and calls == ["review"]
    assert any("원문을 확인하지 못한 날짜가 1일" in warning.value for warning in app.warning)

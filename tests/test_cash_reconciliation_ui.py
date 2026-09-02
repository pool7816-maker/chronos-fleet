"""사용 가능 현금 버튼의 실제 Streamlit 실행 경계."""

from __future__ import annotations

from streamlit.testing.v1 import AppTest


def _render_cash_panel():
    from ui.cash_reconciliation_panel import render_cash_reconciliation_panel

    render_cash_reconciliation_panel(
        key_prefix="test",
        heading=False,
        show_summary=False,
    )


def _view(ledger: float = 100.0) -> dict:
    return {"evidence": {"ledger_cash_usd": ledger}}


def _run_cash_save(monkeypatch, service_result: dict):
    from ui import cash_reconciliation_panel

    calls = []
    monkeypatch.setattr(
        cash_reconciliation_panel,
        "load_cash_reconciliation_view",
        lambda: _view(),
    )
    monkeypatch.setattr(
        cash_reconciliation_panel,
        "save_available_cash_balance_and_sync",
        lambda **kwargs: calls.append(kwargs) or service_result,
    )

    app = AppTest.from_function(
        _render_cash_panel,
        default_timeout=15,
    )
    app.run()
    cash_input = next(
        item for item in app.number_input if item.label == "실제 사용 가능 USD"
    )
    cash_input.set_value(125.25).run()
    save_button = next(
        item for item in app.button if item.label == "💾 사용 가능 현금 확정"
    )
    save_button.click().run()
    return app, calls


def test_cash_save_button_completes_without_runtime_exception(monkeypatch):
    app, calls = _run_cash_save(
        monkeypatch,
        {
            "status": "complete",
            "saved": True,
            "as_of_date": "2026-09-02",
            "save_result": {
                "saved": True,
                "ledger_adjustment_usd": 25.25,
            },
            "sync_result": {
                "status": "complete",
                "reason": "PORTFOLIO_AND_POLICY_REFRESHED",
            },
        },
    )

    assert not app.exception
    assert calls == [
        {
            "available_cash_usd": 125.25,
            "adjustment_type": "RECONCILIATION",
        }
    ]
    assert any("포트폴리오·전환안 즉시 반영" in toast.value for toast in app.toast)


def test_cash_save_button_reports_partial_sync_without_losing_save(monkeypatch):
    app, calls = _run_cash_save(
        monkeypatch,
        {
            "status": "partial",
            "saved": True,
            "as_of_date": "2026-09-02",
            "save_result": {
                "saved": True,
                "ledger_adjustment_usd": 25.25,
            },
            "sync_result": {
                "status": "partial",
                "reason": "POLICY_REFRESH_FAILED",
            },
        },
    )

    assert not app.exception
    assert len(calls) == 1
    assert any(
        "사용 가능 현금과 CASH 원장은 저장됐지만" in warning.value
        for warning in app.warning
    )

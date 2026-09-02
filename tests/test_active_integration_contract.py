from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def _source(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def test_active_ledger_mutations_refresh_portfolio_and_policy_dependents():
    trades = _source("pages/04_trades.py")
    comparison = _source("pages/05_comparison.py")
    cash_panel = _source("ui/cash_reconciliation_panel.py")
    constraints = _source("ui/user_constraints_panel.py")

    assert "synchronize_portfolio_dependents(" in trades
    assert "save_dividend(" in trades
    assert "save_available_cash_balance_and_sync(" in cash_panel
    assert "synchronize_portfolio_dependents(" not in cash_panel
    assert "synchronize_policy_dependents()" in trades
    assert "synchronize_policy_dependents()" in constraints
    assert "INSERT INTO trades" not in comparison
    assert "reconcile_cash_ledger_balance(" in comparison
    assert "synchronize_portfolio_dependents(" in comparison
    assert "save_dividend(" in comparison


def test_active_manual_writes_do_not_claim_success_without_commit_result():
    manual = _source("pages/02_manual_input.py")
    history = _source("pages/03_history.py")
    ai_analysis = _source("pages/07_ai_analysis.py")

    assert "if not save_manual(" in manual
    assert "INSERT OR REPLACE INTO market_indicators" not in history
    assert "save_market_indicator_rows(" in history
    assert "if save_external_intelligence(" in ai_analysis


def test_ask_marks_optional_context_failures_instead_of_silent_omission():
    ask = _source("pages/09_ask.py")
    start = ask.index("def _build_system_context()")
    end = ask.index("def _build_methodology_context", start)
    system_context = ask[start:end]

    assert "except Exception:\n        pass" not in system_context
    assert "[보조 문맥 누락]" in system_context


def test_cash_form_does_not_mislabel_untracked_krw_as_cash_ledger():
    trades = _source("pages/04_trades.py")

    assert '"원화 입금"' not in trades
    assert '"원화 출금"' not in trades
    assert "달러 매매만 있었다면" in trades

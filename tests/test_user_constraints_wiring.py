from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def _source(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def test_manual_input_has_one_explicit_constraints_panel():
    page = _source("pages/02_manual_input.py")
    panel = _source("ui/user_constraints_panel.py")
    assert "render_user_constraints_panel" in page
    assert "st.form(" in panel
    assert "st.form_submit_button" in panel
    assert "save_user_investment_constraints" in panel
    assert "save_strategy_migration_state" not in panel
    assert "orders_enabled" not in panel


def test_decision_packet_carries_risk_budget_and_user_constraints():
    builder = _source("advisor/context_builder.py")
    assert '"risk_budget"' in builder
    assert '"user_constraints"' in builder

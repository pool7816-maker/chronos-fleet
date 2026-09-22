"""Shared validation survives removal of the obsolete AI chat confirmation UI."""
import pytest

from advisor.ask_inputs import (
    CASH_CHOICES, SCENARIO_CHOICES, SCENARIO_FIELDS,
    confirm_calculator_inputs, question_hash,
)
from analyzers.trade_session import resolve_trade_session


def test_only_retained_calculator_fields_are_exposed():
    import ui.ask_inputs as inputs
    assert callable(inputs.render_calculator_fields)
    assert not hasattr(inputs, "render_ask_turn_input")


@pytest.mark.parametrize("field,value", [
    ("cash_choice", "unknown"), ("amount_krw", -1), ("amount_krw", 1.2),
    ("question_hash", "another_question"),
])
def test_invalid_or_cross_question_input_is_rejected(field, value):
    question = "M1 QQQM 전환 신규 자금 0원"
    intent, _ = resolve_trade_session(question)
    values = {"cash_choice": "INCLUDE", "amount_krw": 0,
              "question_hash": question_hash(question), field: value}
    with pytest.raises(ValueError):
        confirm_calculator_inputs(intent, question, values)


def test_vocabulary_unique():
    for choices in (CASH_CHOICES, SCENARIO_CHOICES, SCENARIO_FIELDS):
        assert len(set(choices.values())) == len(choices)

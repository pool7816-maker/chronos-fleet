from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from advisor.ask_inputs import (
    CASH_CHOICES, SCENARIO_CHOICES, SCENARIO_FIELDS,
    confirm_calculator_inputs, confirmation_summary, question_hash,
)
from analyzers.trade_session import resolve_trade_session


def _ui_app():
    import streamlit as st
    from ui.ask_inputs import render_ask_turn_input
    question, intent, session = render_ask_turn_input(
        st.chat_input("질문"), previous=st.session_state.get("previous"))
    if question:
        st.session_state["previous"] = session
        st.session_state["results"] = [*st.session_state.get("results", []), intent]


def test_m1_requires_click_and_uses_single_ledger_cash_choice():
    at = AppTest.from_function(_ui_app).run()
    at.chat_input[0].set_value("M1 QQQM 전환에 현금 포함하고 신규 자금 100만원").run()
    assert not at.exception
    assert "results" not in at.session_state
    assert at.radio[0].value == "EXCLUDE"
    assert at.number_input[0].value == 1000000
    at.radio[0].set_value("INCLUDE")
    at.number_input[0].set_value(2000000)
    at.button[0].click().run()
    assert not at.exception
    result = at.session_state["results"][0]
    assert result["include_settled_cash"] is True
    assert result["amount_krw"] == 2000000
    assert "2,000,000원" in confirmation_summary(result)
    assert "사용 가능 원장 현금 포함" in confirmation_summary(result)
    at.run()
    assert len(at.session_state["results"]) == 1
    at.chat_input[0].set_value("M1 QQQM 전환 신규 자금 0원").run()
    assert at.radio[0].value == "EXCLUDE"
    at.button[0].click().run()
    assert at.session_state["results"][-1]["include_settled_cash"] is False


def test_deep_buy_natural_language_is_not_confirmation_and_mdd_is_structured():
    at = AppTest.from_function(_ui_app).run()
    at.chat_input[0].set_value(
        "딥바이 MDD -20% 선발대 체결 완료 20일선 안착 확인 60일선 돌파 확인").run()
    assert "results" not in at.session_state
    assert all(widget.value == "UNCONFIRMED" for widget in at.selectbox)
    at.number_input[1].set_value(-25.0)
    at.selectbox[0].set_value("ASSUMED")
    at.selectbox[1].set_value("ASSUMED")
    at.button[0].click().run()
    assert not at.exception
    result = at.session_state["results"][0]
    assert result["qqq_mdd_pct"] == -25
    assert result["scout_executed"] and result["sma20_confirmed"]
    assert not result["sma60_confirmed"]
    assert result["input_confirmation"]["authority"] == "CALCULATION_ONLY_NOT_TRADE_APPROVAL"


def test_replacement_and_cancel_do_not_reuse_pending_confirmation():
    at = AppTest.from_function(_ui_app).run()
    at.chat_input[0].set_value("M1 QQQM 전환 신규 자금 100만원").run()
    old_key = at.radio[0].key
    at.radio[0].set_value("INCLUDE")
    at.chat_input[0].set_value("M1 QQQM 전환 신규 자금 200만원").run()
    assert at.radio[0].key != old_key
    assert at.radio[0].value == "EXCLUDE"
    at.button[1].click().run()
    assert not at.exception
    assert "results" not in at.session_state
    assert "ask_pending_calculator_input" not in at.session_state
    at.chat_input[0].set_value("현재 상황 설명해줘").run()
    assert len(at.session_state["results"]) == 1
    assert not at.radio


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


def test_vocabulary_unique_and_page_passes_only_confirmed_inputs():
    for choices in (CASH_CHOICES, SCENARIO_CHOICES, SCENARIO_FIELDS):
        assert len(set(choices.values())) == len(choices)
    source = (Path(__file__).resolve().parents[1] / "pages/09_ask.py").read_text("utf-8")
    assert source.index("user_q, _intent, _trade_session = _render_ask_turn_input(") < source.index("if user_q:")
    assert 'qqq_mdd_pct=_intent.get("qqq_mdd_pct")' in source
    assert "_mdd_match" not in source
    assert 'st.session_state.pop("ask_pending_calculator_input", None)' in source

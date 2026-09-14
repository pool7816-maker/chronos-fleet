"""A small confirmation form, before any context fetch or provider request."""
from __future__ import annotations

from uuid import uuid4
import streamlit as st

from advisor.ask_inputs import (
    CASH_CHOICES, CONFIRMATION_KINDS, SCENARIO_CHOICES, SCENARIO_FIELDS,
    confirm_calculator_inputs, question_hash,
)
from analyzers.trade_session import resolve_trade_session


def render_calculator_fields(intent: dict, question: str, *, prefix: str) -> dict:
    """Shared fields; rendering is neither submission nor trade approval."""
    deep_buy = intent["kind"] == "DEEP_BUY_SCENARIO"
    values = {"question_hash": question_hash(question)}
    values["amount_krw"] = int(st.number_input(
        "추가 자금 (원)" if deep_buy else "새로 넣을 자금 (원)",
        min_value=0, value=max(0, int(intent.get("amount_krw") or 0)),
        step=10000, key=f"{prefix}_amount"))
    if deep_buy:
        st.caption("모의계산 전제입니다. 실제 체결·탄약 증거를 대신하지 않습니다. "
                   "추가 자금은 승인된 고정 탄약 분모에 자동 합산되지 않습니다.")
        parsed_mdd = intent.get("qqq_mdd_pct")
        default_mdd = -abs(float(parsed_mdd)) if parsed_mdd is not None else None
        if default_mdd is not None and not -100 <= default_mdd <= 0:
            default_mdd = None
        values["qqq_mdd_pct"] = st.number_input(
            "가정할 QQQ 낙폭 (%) · 비우면 현재 관측값", min_value=-100.0,
            max_value=0.0, value=default_mdd, step=1.0, key=f"{prefix}_mdd")
        for field, label in SCENARIO_FIELDS.items():
            values[field] = st.selectbox(label, list(SCENARIO_CHOICES),
                format_func=SCENARIO_CHOICES.__getitem__, key=f"{prefix}_{field}")
    else:
        values["cash_choice"] = st.radio("기존 사용 가능 USD 현금", list(CASH_CHOICES),
            format_func=CASH_CHOICES.__getitem__, key=f"{prefix}_cash")
        st.caption("현금 금액은 원장에서 읽습니다. 여기서 잔액을 다시 입력하지 않습니다.")
    return values


def render_ask_turn_input(question: str | None, *, previous: dict | None = None):
    """Return a turn only after confirmation; reruns never re-submit it."""
    pending_key = "ask_pending_calculator_input"
    if question:
        intent, session = resolve_trade_session(question, previous=previous)
        st.session_state.pop(pending_key, None)
        if intent.get("kind") not in CONFIRMATION_KINDS:
            return question, intent, session
        st.session_state[pending_key] = {
            "question": question, "intent": intent, "session": session,
            "widget_key": f"ask_confirm_{uuid4().hex}",
        }
    pending = st.session_state.get(pending_key)
    if not pending:
        return None, {}, None
    intent = pending["intent"]
    prefix = pending["widget_key"]
    st.info("계산에 쓸 입력만 확인해 주세요. 거래 기록·잔액·실제 주문은 바뀌지 않습니다.")
    st.write(pending["question"])
    with st.form(prefix):
        values = render_calculator_fields(intent, pending["question"], prefix=prefix)
        submitted = st.form_submit_button("입력 확인 후 검토안 계산", type="primary")
        cancelled = st.form_submit_button("취소")
    if cancelled:
        st.session_state.pop(pending_key, None)
        st.caption("계산을 취소했습니다. 새 질문을 입력해 주세요.")
        return None, {}, None
    if not submitted:
        return None, {}, None
    confirmed = confirm_calculator_inputs(intent, pending["question"], values)
    session = {**pending["session"], "last_intent": confirmed}
    st.session_state.pop(pending_key, None)
    return pending["question"], confirmed, session

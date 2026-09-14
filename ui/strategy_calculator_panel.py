"""Non-AI strategy forms. Reruns hide old results and never recalculate."""
from __future__ import annotations

import streamlit as st

from advisor.ask_inputs import CALCULATOR_CHOICES
from ui.ask_inputs import render_calculator_fields


def render_strategy_calculator_panel() -> None:
    with st.expander("🧮 전략 전환·하락 시나리오 계산", expanded=False):
        st.caption("AI 연결 없이 현재 자료로 검토합니다. 거래·현금·탄약 원장은 바뀌지 "
                   "않으며 실제 주문 승인이 아닙니다. 비용은 저장된 공통 설정을 사용합니다.")
        kind = st.radio("계산 종류", list(CALCULATOR_CHOICES),
                        format_func=CALCULATOR_CHOICES.__getitem__, key="strategy_calculator_kind")
        values = render_calculator_fields(
            {"kind": kind}, CALCULATOR_CHOICES[kind], prefix=f"strategy_calculator_{kind}")
        st.caption("입력 변경 시 이전 결과는 숨겨집니다. 아래 버튼을 눌러 다시 계산해 주세요. "
                   "결과는 계산 시점의 검토안이며 실제 주문 직전 최신 자료 확인이 필요합니다.")
        if not st.button("입력 확인 후 검토안 계산", type="primary", key="strategy_calculator_run"):
            return
        try:
            from advisor.local_calculator import calculate_strategy_review
            with st.spinner("현재 자료로 검토안 계산 중..."):
                result = calculate_strategy_review(kind, values)
        except Exception:
            st.error("검토안을 계산하지 못했습니다. 자료 연결·입력 상태를 확인해 주세요. "
                     "이전 결과나 추정 수량으로 대체하지 않습니다.")
            return
        st.caption(result["confirmation"])
        identity = result["identity"]
        st.caption(f"계산 시각: {identity.get('built_at')} · 판단 패킷: {identity.get('packet_id')}")
        if result["blocked"]:
            st.warning("현재 조건에서는 수량을 실행값으로 사용할 수 없습니다.")
        st.markdown(result["text"])
        if result.get("plan_id"):
            st.caption(f"계획 ID: {result['plan_id']} · 검증 해시: {result['plan_hash']}")

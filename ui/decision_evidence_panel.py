"""Structured evidence scenario and explicit offline replay controls."""
from decision_evidence import KINDS, ACTIONS, FUNDING


def scenario_inputs(st, available):
    st.caption("저장 시점의 DB 입력과 v2 계산을 함께 보관합니다. 계산된 계획을 저장 전에 검토했다는 인증은 아닙니다. 과거 복기는 포함하지 않습니다.")
    kind = st.selectbox("함께 검토할 시나리오", list(KINDS), format_func=KINDS.get,
                        disabled=not available, key="evidence_scenario")
    req = {"kind": kind}
    if kind == "ORDER":
        req["ticker"] = st.text_input("계획 검토 티커", key="evidence_ticker")
        req["action"] = st.selectbox("계획 행동", list(ACTIONS), format_func=ACTIONS.get)
        req["amount_krw"] = int(st.number_input("검토 금액 (원)", min_value=0, max_value=10**12, value=0))
        req["funding_source"] = st.selectbox("검토 자금 출처", list(FUNDING), format_func=FUNDING.get)
        use_limit = st.checkbox("검토 지정가 입력", value=False)
        if use_limit:
            req["limit_price_usd"] = st.number_input("검토 지정가 (달러)", min_value=0.01, value=1.0)
    elif kind == "CONTRIBUTION":
        req["amount_krw"] = int(st.number_input("적립 검토 금액 (원)", min_value=0, max_value=10**12, value=0))
    elif kind == "M1_TRANSITION":
        from strategy_registry import destination_strategic_tickers
        req["new_capital_krw"] = int(st.number_input("새 자본 검토 금액 (원)", min_value=0, max_value=10**12, value=0))
        req["include_settled_cash"] = st.checkbox("결제 현금도 검토", value=False)
        req["bridge_source_tickers"] = st.multiselect("전환 매도 검토 자산", sorted(destination_strategic_tickers() - {"CASH", "CASH_EQUIV"}))
    elif kind == "DEEP_BUY_SCENARIO":
        req["qqq_mdd_pct"] = st.number_input("QQQ 낙폭 가정 (%)", min_value=-100.0, max_value=0.0, value=0.0)
        req["available_capital_krw"] = int(st.number_input("딥바이 검토 자금 (원)", min_value=0, max_value=10**12, value=0))
        req["scout_executed"] = st.checkbox("정찰 실행을 확인함", value=False)
        req["sma20_confirmed"] = st.checkbox("20일선 조건을 확인함", value=False)
        req["sma60_confirmed"] = st.checkbox("60일선 조건을 확인함", value=False)
    return req


def render_saved_evidence(st, event):
    reference = event["context_at_recording"].get("evidence")
    if not reference:
        st.caption("이 판단에는 당시 패킷·계획 근거가 보관되지 않았습니다.")
        return
    from database import get_connection
    from decision_evidence import read, replay
    from advisor.contracts import canonical_json
    try:
        con = get_connection()
        try:
            con.execute("BEGIN")
            evidence = read(con, event["event_id"])
        finally:
            con.close()
        st.caption("당시 패킷: " + reference["packet_id"] + " · 계획: " + (reference["plan_id"] or "수량 계획 없음"))
        st.download_button("판단 근거 원문 내려받기", canonical_json(evidence).encode("utf-8"),
                           event["event_id"] + "_evidence.json", mime="application/json")
        generation=evidence["payload"]["packet"].get("annex_generation")
        if generation:
            st.caption("보관 당시 새 이력: " + generation["state"] + " · " + generation["reason_code"])
            with st.expander("새 판단 이력 연결 근거"):
                st.json(generation)
        st.caption("당시 입력의 재현 확인입니다. 장기 v2 성과·거래 이전 지식·원천 진위를 인증하지 않습니다.")
        if st.button("보관 입력으로 계획 다시 대조", key="evidence_replay_" + event["event_id"]):
            result = replay(evidence)
            if result["state"] == "MATCH":
                st.success("보관된 입력으로 계산한 패킷 해시가 같습니다.")
            else:
                st.error("보관된 패킷과 재계산 결과가 다릅니다.")
            st.json(result)
    except Exception as exc:
        st.error(f"판단 근거를 확인하지 못했습니다: {type(exc).__name__}: {exc}")

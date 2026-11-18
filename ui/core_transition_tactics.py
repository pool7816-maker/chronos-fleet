"""Show the tactical consequences of a staged core review."""

import streamlit as st

from analyzers.core_transition_plan import bond_research_rows
from config import CORE_TRANSITION_POLICY


_REGIME_LABELS = {
    "DEFENSE_AVAILABLE": "채권 방어 가능",
    "BASE_MIXED": "혼합",
    "DURATION_STRESS": "듀레이션 스트레스",
    "DEFENSE_IMPAIRED": "채권 방어 약화",
}


def render_transition_tactics(stage, allocation=None):
    st.markdown("#### 단계별 전술 검토")
    advanced = stage["progress_pct"] > 0
    ticker = CORE_TRANSITION_POLICY["tech_solo_harvest_ticker"]
    band = stage["bands"].get(ticker)
    st.write("**재원 우선순위.** 현행 Hard Cap 검토와 상태별 현금 확보를 먼저 하고, "
             "교체 부족분은 신규 적립금과 새 단계에서 허용되는 분할 매도 재원으로 비교합니다.")
    if advanced:
        st.write("**M1 재원.** 후보에서는 CTA 고정 브리지 대신 유효 Hard Cap 초과분을 우선 평가합니다. "
                 "Soft Max 초과분은 신규매수 제외와 자연 희석을 우선 비교합니다.")
        st.write(f"**인플레이션 특수.** 후보는 단계 Hard Cap을 기준으로 합니다. "
                 f"KMLM 상한 확대와 {ticker} 합산 특례는 별도 연구 가설입니다.")
        if band and ticker in stage["new_buy_tickers"]:
            st.write(f"**기술주 단독 급락.** {ticker}는 단계 목표 {band['target']:.2%} 초과일 때만 "
                     "수확 가설을 검토합니다. 수익권과 위기 유형을 대조하고 목표 위의 초과분 중 "
                     "최대 보유수량 15%를 공통 수확 한도로 평가합니다.")
    else:
        st.write("**현행 기준점.** CTA→QQQM은 다른 우선 축소 후보가 없을 때 검토하는 재원입니다. "
                 "인플레이션 특수는 현행 KMLM·GDE 한도를 따릅니다.")
    momentum = (*stage["new_buy_tickers"], "QQQM")
    st.caption("모멘텀 검증 후보 · " + " · ".join(momentum) + " · 실배분은 검증 관문 이후")
    if allocation is not None:
        weights = allocation["weights_pct"]
        with st.expander("증권사 USD 조회와 선택 단계 밴드의 차이"):
            st.caption("동일 조회 분모의 비중 비교입니다. 시장 상태·수량·결제 현금은 현행 계산기에서 확인합니다.")
            st.dataframe([{
                "자산": name,
                "조회 비중 (%)": round(weights.get(name, 0.0), 3),
                "목표까지 차이 (%p)": round(100 * bounds["target"] - weights.get(name, 0.0), 3),
                "후보 Hard Cap 초과 (%p)": round(max(0.0, weights.get(name, 0.0) - 100 * bounds["hard_cap"]), 3),
            } for name, bounds in stage["bands"].items()], hide_index=True, width="stretch")
    with st.expander("채권 방어 레짐별 배분 · 연구"):
        try:
            regimes = bond_research_rows(stage)
        except ValueError as exc:
            st.error(str(exc))
            return
        st.dataframe([
            {"연구 상태": _REGIME_LABELS[state], **{t: f"{value:.3%}" for t, value in targets.items()}}
            for state, targets in regimes.items()
        ], hide_index=True, width="stretch")

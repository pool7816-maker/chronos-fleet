"""Explicit, read-only display of Meritz USD RP and reported interest."""

import streamlit as st


_STATE_KEY = "meritz_rp_interest_review"
_SIDE_LABELS = {"BUY": "매수", "REDEEM": "환매"}


def render_meritz_rp_review_panel() -> None:
    from broker_meritz_rp_review import (
        INTEREST_KIND_LABELS,
        INTEREST_STATUS_LABELS,
        RP_STATUS_LABELS,
        load_review,
    )

    with st.expander("메리츠 USD RP 대사"):
        if st.button("RP 현금·이자 근거 확인", key="meritz_rp_review_load"):
            st.session_state[_STATE_KEY] = load_review()

        result = st.session_state.get(_STATE_KEY)
        if result is None:
            return
        if result["status"] != "READY":
            st.warning("완료된 메리츠 거래 이력을 확인한 뒤 다시 조회하세요.")
            return

        counts = result["counts"]
        st.caption(f"확인 범위 {result['through_day']}까지 · 읽기 전용 대사")
        st.write(
            f"매수 {counts['purchases']}건 · USD 차감 확인 {counts['confirmed_debits']}건 · "
            f"매수 보류 {counts['held_purchases']}건"
        )
        st.write(f"환매 {counts['redemptions']}건 · USD 입금 확인 {counts['confirmed_credits']}건")
        if counts["missing_native_days"]:
            st.warning(f"거래 원문을 확인하지 못한 날짜가 {counts['missing_native_days']}일 있습니다.")
        if counts["redemptions"]:
            st.caption("환매 원금과 이자를 구분할 근거가 필요합니다.")
        if result["rows"]:
            st.dataframe([
                {"거래일": row["day"], "구분": _SIDE_LABELS[row["side"]],
                 "보고 외화 거래액": row["reported_foreign_amount"],
                 "확인된 차감액 (USD)": row["confirmed_debit_usd"],
                 "확인된 환매 입금액 (USD)": row["confirmed_credit_usd"],
                 "대사 상태": RP_STATUS_LABELS[row["status"]]}
                for row in result["rows"]
            ], hide_index=True, width="stretch")
        if result["interest_rows"]:
            st.markdown("**증권사 보고 이자**")
            st.caption("이자 순입금과 세금은 별도 근거가 필요합니다.")
            st.dataframe([
                {"거래일": row["day"], "구분": INTEREST_KIND_LABELS[row["kind"]],
                 "보고 외화 이자액": row["reported_foreign_interest"],
                 "원문 거래 통화": row["reported_currency"] or "미확인",
                 "대사 상태": INTEREST_STATUS_LABELS[row["status"]]}
                for row in result["interest_rows"]
            ], hide_index=True, width="stretch")

"""Explicit, read-only display of Meritz dividend reconciliation."""

import streamlit as st


_STATE_KEY = "meritz_dividend_review"


def render_meritz_dividend_review_panel() -> None:
    from broker_meritz_dividend_review import REVIEW_LABELS, load_review

    with st.expander("메리츠 배당·원천징수 대사"):
        if st.button("배당·원천징수 근거 확인", key="meritz_dividend_review_load"):
            st.session_state[_STATE_KEY] = load_review()

        result = st.session_state.get(_STATE_KEY)
        if result is None:
            return
        if result["status"] != "READY":
            st.warning("완료된 증권사 이력과 원장을 확인한 뒤 다시 조회하세요.")
            return

        counts = result["counts"]
        st.caption(f"확인 범위 {result['through_day']}까지 · 읽기 전용 대사")
        st.write(
            f"배당 {counts['dividend']}건 · 기존 기록 일치 후보 {counts['existing_overlap']}건 · "
            f"증권사 원문만 확인 {counts['source_only']}건"
        )
        st.write(
            f"USD 순입금 확인 {counts['confirmed_usd_net']}건 · 세금 원거래 연결 {counts['confirmed_tax_link']}건"
        )
        if counts["missing_native_days"]:
            st.warning(f"선택된 근거의 원문을 확인하지 못한 날짜가 {counts['missing_native_days']}일 있습니다.")
        if result["dividends"]:
            st.dataframe([
                {"거래일": row["day"], "종목": row["ticker"] or "미확인",
                 "보고 외화 거래액": row["observed_foreign_amount"],
                 "외화 잔고 차액": row["foreign_balance_delta"], "확인된 순입금 (USD)": row["confirmed_net_usd"],
                 "원장 대조": REVIEW_LABELS[row["ledger_match"]], "세금 연결": REVIEW_LABELS[row["withholding_match"]]}
                for row in result["dividends"]
            ], hide_index=True, width="stretch")
        if result["withholding"]:
            st.markdown("**증권사 보고 세금 내역**")
            st.dataframe([
                {"거래일": row["day"], "종목": row["ticker"] or "미확인",
                 "보고 소득세·주민세 합계": row["reported_tax_fields_total"],
                 "확인된 통화": row["tax_currency"] or "미확인",
                 "원거래": REVIEW_LABELS[row["link_status"]]}
                for row in result["withholding"]
            ], hide_index=True, width="stretch")

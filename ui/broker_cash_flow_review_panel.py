"""Explicit, read-only review of broker cash and securities movements."""

import streamlit as st

from broker_history_reconciliation import KIND_LABELS
from broker_security_movement_review import (
    ACQUISITION_STATUS_LABELS,
    SPLIT_BOOK_STATUS_LABELS,
    SPLIT_VALUE_STATUS_LABELS,
)
from record_taxonomy import BROKER_PROVIDERS


_STATE_KEY = "broker_cash_flow_review"
_DIRECTION_LABELS = {"IN": "들어옴", "OUT": "나감"}
_PRESENCE_LABELS = {True: "있음", False: "없음", None: "미확인"}


def render_broker_cash_flow_review_panel() -> None:
    from broker_cash_flow_review import (
        CLASSIFICATION_LABELS,
        LEDGER_STATUS_LABELS,
        SOURCE_STATUS_LABELS,
        load_review,
    )

    with st.expander("입출금·증권 대체 대사"):
        if st.button("입출금·증권 대체 근거 확인", key="broker_cash_flow_review_load"):
            st.session_state.pop(_STATE_KEY, None)
            st.session_state[_STATE_KEY] = load_review()

        result = st.session_state.get(_STATE_KEY)
        if result is None:
            return
        if result["status"] != "READY":
            st.warning("증권사 발행 이력과 기존 원장을 확인한 뒤 다시 조회하세요.")
            return

        st.caption(f"검토 범위 {result['through_day']}까지 · 읽기 전용 대사")
        coverage_summary = []
        for coverage in result["coverage"]:
            provider = BROKER_PROVIDERS[coverage["provider"]]
            through = coverage["through_day"]
            coverage_summary.append(f"{provider} {through}까지" if through else f"{provider} 종료일 미확인")
            if coverage["missing_days"]:
                st.warning(f"{provider} 원문을 확인하지 못한 날짜가 {coverage['missing_days']}일 있습니다.")
        st.caption(" · ".join(coverage_summary))

        counts = result["counts"]
        st.write(
            f"원천 관측 · 입금 {counts['deposits']}건 · 출금 {counts['withdrawals']}건 · "
            f"증권 대체 {counts['security_transfers']}건"
        )
        st.write(
            f"토스 결제 보고 {counts['settled_toss_cash']}건 · "
            f"메리츠 원화 잔고 차액 일치 {counts['meritz_krw_delta_matches']}건"
        )
        st.write(
            f"원장 일치 후보 {counts['possible_ledger_matches']}건 · "
            f"복수 후보 {counts['ambiguous_ledger_matches']}건"
        )

        cash_rows, securities_rows = [], []
        for row in result["rows"]:
            details = {
                "증권사": BROKER_PROVIDERS[row["provider"]],
                "원천 기준일": row["day"],
                "방향": _DIRECTION_LABELS.get(row["direction"], "미확인"),
                "원천 상태": SOURCE_STATUS_LABELS[row["source_status"]],
                "분류 상태": CLASSIFICATION_LABELS[row["classification"]],
            }
            if row["kind"] == "TRANSFER":
                securities_rows.append(details)
            else:
                cash_rows.append({
                    **details, "유형": KIND_LABELS[row["kind"]],
                    "통화": row["currency"] or "미확인",
                    "보고 금액": row["reported_amount"],
                    "원장 대조": LEDGER_STATUS_LABELS[row["ledger_status"]],
                    "원장 후보 수": row["ledger_candidates"],
                })

        if cash_rows:
            st.markdown("**입출금**")
            st.caption(
                "금액은 거래별 통화로 표시합니다. 원장 일치는 검토 후보이며, "
                "내부·외부 이체를 구분하려면 상대 계좌의 입출금 근거가 필요합니다."
            )
            st.dataframe(cash_rows, hide_index=True, width="stretch", column_order=(
                "증권사", "원천 기준일", "유형", "방향", "통화", "보고 금액",
                "원천 상태", "원장 대조", "원장 후보 수", "분류 상태",
            ))
        if securities_rows:
            st.markdown("**증권 대체**")
            st.dataframe(securities_rows, hide_index=True, width="stretch")

        security_review = result.get("security_review")
        if security_review is not None:
            _render_security_candidates(security_review)


def _render_security_candidates(review: dict) -> None:
    if review["status"] == "READY":
        _render_transfer_candidates(review)
    else:
        st.warning("증권 대체 후보를 확인하려면 양쪽 증권사의 원문 범위가 필요합니다.")
    if review.get("split_status", review["status"]) == "READY":
        _render_split_candidates(review)
    else:
        st.warning("액면분할 후보를 확인하려면 메리츠 원문 범위가 필요합니다.")


def _render_transfer_candidates(review: dict) -> None:
    counts = review["counts"]
    transfer_pairs = review["transfer_pairs"]
    if transfer_pairs or counts["unpaired_meritz"] or counts["unpaired_toss"]:
        st.markdown("**증권 대체 연결 후보**")
        st.caption(
            f"연결 후보 {counts['transfer_candidates']}건 · "
            f"상대 거래 미확인 메리츠 {counts['unpaired_meritz']}건, 토스 {counts['unpaired_toss']}건"
        )
        if transfer_pairs:
            st.caption("실제 대체를 확인하려면 양쪽 거래를 연결하는 별도 근거가 필요합니다.")
            st.caption("이전된 취득분을 확인하려면 출고 수량을 취득일·원가·통화가 있는 실제 취득 기록과 연결해야 합니다.")
            transfer_rows = []
            for row in transfer_pairs:
                acquisition = row.get("acquisition")
                transfer_rows.append({
                    "종목": row["ticker"], "토스 기준일": row["toss_day"],
                    "메리츠 기준일": row["meritz_day"], "수량": row["quantity"],
                    "이전 결제 매수": acquisition["reported_buy_rows"] if acquisition is not None else None,
                    "수량 대조": (ACQUISITION_STATUS_LABELS[acquisition["quantity_status"]]
                              if acquisition is not None else "자료 미조회"),
                })
            st.dataframe(transfer_rows, hide_index=True, width="stretch", column_config={
                "이전 결제 매수": st.column_config.NumberColumn(format="%d"),
            })


def _render_split_candidates(review: dict) -> None:
    counts = review["counts"]
    split_pairs = review["split_pairs"]
    if split_pairs or counts["unpaired_split_rows"]:
        st.markdown("**액면분할 후보**")
        st.caption(f"분할 후보 {counts['split_candidates']}건 · 짝 미확인 원문 {counts['unpaired_split_rows']}건")
        if split_pairs:
            st.caption("실제 분할 여부와 적용 내용을 확인하려면 공식 기업행사 자료가 필요합니다.")
            st.caption(
                "단가×수량은 증권사 입고·출고 보고값을 비교합니다. "
                "취득원가와 단주대금은 별도 증빙으로 확인해야 합니다."
            )
            split_rows = []
            for row in split_pairs:
                source = row.get("source_check")
                book = row.get("book")
                split_rows.append({
                    "종목": row["ticker"], "원천 기준일": row["day"],
                    "출고 수량": row["out_quantity"], "입고 수량": row["in_quantity"],
                    "보고 단가×수량": (SPLIT_VALUE_STATUS_LABELS[source["value_status"]]
                                    if source is not None else "자료 미조회"),
                    "원문 소수점 수량": (_PRESENCE_LABELS[source["has_fractional_quantity"]]
                                    if source is not None else "자료 미조회"),
                    "장부 수량 (전일 → 당일)": (
                        " → ".join(SPLIT_BOOK_STATUS_LABELS[book[key]] for key in ("before", "report_day"))
                        if book is not None else "자료 미조회"
                    ),
                    "후속 보유 기준점": (_PRESENCE_LABELS[book["later_checkpoint"]]
                                    if book is not None else "자료 미조회"),
                })
            st.dataframe(split_rows, hide_index=True, width="stretch")

"""Explicit inspection of supplied trade candidates; never saves financial facts."""
from ui.broker_review_panel import _display_number
from broker_review import LABELS as BROKER_LABELS


def _candidate_labels():
    from broker_trade_candidates import LABELS
    return LABELS


def render_broker_candidate_panel(*, load_candidates, key_prefix="broker_candidates"):
    import streamlit as st

    with st.expander("증권사 체결 근거와 장부 후보", expanded=False):
        st.caption("보관한 거래 근거에서 검토 후보를 읽습니다. 원장·현금·기존 시작점은 변경하지 않습니다.")
        cache_key = key_prefix + "_cached"
        if st.button("저장한 거래 근거로 후보 대조", key=key_prefix + "_load"):
            st.session_state.pop(cache_key, None)
            try:
                result = load_candidates()
                if (not isinstance(result, dict) or result.get("contract") != "chronos.broker_trade_candidates.v1"
                        or result.get("financial_import_allowed") is not False or result.get("canonical_write") is not False
                        or result.get("original_opening_changed") is not False
                        or not isinstance(result.get("candidates"), list) or not isinstance(result.get("counts"), dict)):
                    raise ValueError()
                st.session_state[cache_key] = result
            except Exception:
                st.error("거래 후보의 근거를 확인하지 못했습니다. 이전 결과는 지웠습니다. 저장 자료와 원장 조회 상태를 확인해 주세요.")
        result = st.session_state.get(cache_key)
        if result is None:
            st.info("버튼을 누르면 저장한 근거와 장부를 읽습니다. 화면을 열거나 다시 실행하는 것만으로 조회하지 않습니다.")
            return
        labels = _candidate_labels()
        st.write(labels.get(result.get("state"), "검토 필요"))
        st.caption(f"후보 대조 시각: {result.get('reviewed_at', '미확인')}")
        counts = result["counts"]
        metrics = st.columns(3)
        metrics[0].metric("거래 검토 후보", counts.get("candidates", 0))
        metrics[1].metric("기존 기록과 대조 필요", counts.get("possible_matches", 0) + counts.get("ambiguous_matches", 0))
        metrics[2].metric("차단된 후보", counts.get("blocked", 0))
        rows = []
        for candidate in result["candidates"]:
            missing = candidate.get("missing_codes", [])
            matches = candidate.get("possible_existing_trade_ids", [])
            match_count = candidate.get("possible_existing_trade_count")
            if type(match_count) is not int or match_count < 0:
                match_count = len(matches) if isinstance(matches, list) else 0
            rows.append({"증권사": BROKER_LABELS.get(candidate.get("provider"), "증권사 미확인"),
                "주문일": candidate.get("order_day") or "미확인", "종목": candidate.get("symbol") or "미확인",
                "구분": labels.get(candidate.get("action"), "거래 유형 검토"),
                "수량": _display_number(candidate.get("quantity")), "평균 단가": _display_number(candidate.get("average_price")),
                "체결 금액": _display_number(candidate.get("gross_amount")), "통화": candidate.get("currency") or "미확인",
                "수수료 USD": _display_number(candidate.get("fee_usd")),
                "기존 기록 후보 수": match_count,
                "대조 상태": labels.get(candidate.get("state"), "검토 필요"),
                "미확인 사항": " · ".join(labels.get(code, "추가 근거 검토") for code in missing)})
        if rows:
            st.dataframe(rows, hide_index=True, width="stretch")
        else:
            st.info("선택한 자료에서 검토할 체결 후보가 없습니다.")
        st.caption("표시는 소수점 두 자리이며 원본 수량·가격·금액의 정밀도와 대조 상태는 유지합니다.")
        st.info("주문일은 결제일을 확정하지 않습니다. 수수료·환율·취소/정정 관계와 기존 기록을 검토한 뒤 금융 반영 여부를 판단해야 합니다. 이 화면에는 저장 기능이 없습니다.")

"""Pure review; optional explicit-click storage uses the common writer only."""


def render_account_startpoint_panel(st, *, reviewed_at=None, enable_storage=False):
    from datetime import datetime, timezone
    import hashlib
    from account_startpoint import (CONTRACT, CURRENCY, PRICE_BASIS, HOLDING_STATES, PENDING_STATES, SOURCE_KINDS,
                                    PENDING_KINDS, review)
    from research_observations import digest, encode

    with st.expander("계좌 성과 시작점 검토", expanded=False):
        st.caption("확인 가능한 기준일의 달러 계좌 한 개를 검토합니다. 후보 보관은 거래·현금·보유·세금 원장을 바꾸지 않으며, 과거 성과를 복원하거나 성과 추적을 시작하지 않습니다.")
        if enable_storage:
            from ui.streamlit_recording_panel import render_startpoint_history
            render_startpoint_history(st)
        as_of = st.date_input("잔고 기준일", value=None, key="startpoint_date")
        cash = st.number_input("결제된 현금 (USD, 미결제 대금과 분리)", min_value=0., max_value=1e15,
                               value=None, step=1., key="startpoint_cash")
        holding_state = st.radio("보유 내역 확인", list(HOLDING_STATES), format_func=HOLDING_STATES.get,
                                 key="startpoint_holding_state")
        holdings = []
        if holding_state == "ITEMIZED":
            count = st.number_input("입력할 보유 종목 수", min_value=1, max_value=100, value=1, key="startpoint_holding_count")
            for index in range(count):
                cols = st.columns(3)
                ticker = cols[0].text_input(f"티커 {index+1}", value="", key=f"startpoint_ticker_{index}").strip().upper()
                quantity = cols[1].number_input(f"보유 수량 {index+1}", min_value=0., max_value=1e12, value=None,
                                                step=.01, format="%.8f", key=f"startpoint_quantity_{index}")
                close = cols[2].number_input(f"기준일 비조정 종가 (USD) {index+1}", min_value=0., max_value=1e12,
                                             value=None, step=.01, key=f"startpoint_close_{index}")
                holdings.append({"ticker":ticker,"quantity":quantity,"close_usd":close})
        pending_state = st.radio("미결제 내역 확인", list(PENDING_STATES), format_func=PENDING_STATES.get,
                                 key="startpoint_pending_state")
        pending = []
        if pending_state == "ITEMIZED":
            count = st.number_input("입력할 미결제 내역 수", min_value=1, max_value=100, value=1, key="startpoint_pending_count")
            for index in range(count):
                cols = st.columns(3)
                kind = cols[0].selectbox(f"미결제 유형 {index+1}", list(PENDING_KINDS), format_func=PENDING_KINDS.get,
                                         key=f"startpoint_pending_kind_{index}")
                amount = cols[1].number_input(f"미결제 금액 (USD) {index+1}", min_value=0., max_value=1e15,
                                               value=None, step=.01, key=f"startpoint_pending_amount_{index}")
                due = cols[2].date_input(f"미결제 결제일 {index+1}", value=None, key=f"startpoint_due_{index}")
                pending.append({"id":f"opening-pending-{index+1}","kind":kind,"amount_usd":amount,
                                "settlement_date":due.isoformat() if due else None})
        source_kind = st.radio("시작 잔고 근거", list(SOURCE_KINDS), format_func=SOURCE_KINDS.get,
                               key="startpoint_source_kind")
        document_sha = None
        if source_kind == "DOCUMENT_HASH":
            document = st.file_uploader("선택한 잔고 근거 파일", type=["pdf","png","jpg","jpeg","csv","xlsx","json"],
                                        key="startpoint_document")
            st.caption("선택 파일은 내용 해시로만 연결합니다. 원본 진위나 항목 대조를 인증하지 않습니다.")
            if document is not None:
                if document.size > 4_000_000:
                    st.warning("근거 파일은 4MB 이하로 선택해 주세요.")
                else:
                    document_sha = hashlib.sha256(document.getvalue()).hexdigest()
        checks = {
            "settled_cash":st.checkbox("현금은 결제 완료 금액이며 미결제 금액과 구분했습니다", value=False, key="startpoint_check_cash"),
            "closing_values":st.checkbox("모든 금액·수량·종가는 같은 완료 거래일의 마감 기준입니다", value=False, key="startpoint_check_close"),
            "one_account_complete":st.checkbox("선택한 달러 계좌의 보유·현금·미결제를 빠짐없이 확인했습니다", value=False, key="startpoint_check_scope"),
            "reviewed":st.checkbox("공매도·신용·다른 통화가 없는 검토용 입력임을 확인했습니다", value=False, key="startpoint_check_reviewed"),
        }
        candidate = {"contract":CONTRACT,"scope":"ONE_USD_LONG_ONLY_ACCOUNT","currency":CURRENCY,"price_basis":PRICE_BASIS,
            "as_of_date":as_of.isoformat() if as_of else None,"cash_usd":cash,
            "holdings":{"state":holding_state,"items":holdings},"pending":{"state":pending_state,"items":pending},
            "evidence":{"kind":source_kind,"document_sha256":document_sha},"confirmations":checks}
        selection = digest(candidate)
        if st.button("시작점 검토", key="startpoint_review"):
            try:
                at = reviewed_at or datetime.now(timezone.utc).isoformat(timespec="microseconds")
                result = review(candidate, at)
                st.session_state["startpoint_output"] = {"selection":selection,"candidate":candidate,"result":result,"reviewed_at":at}
            except (ValueError, TypeError, KeyError, OverflowError):
                st.session_state.pop("startpoint_output", None)
                st.error("기준일·티커·수량·금액·결제일을 확인해 주세요. 완료 거래일의 양수 잔고와 지원하는 미결제 내역만 검토할 수 있습니다.")
        saved = st.session_state.get("startpoint_output")
        if not saved or saved["selection"] != selection:
            st.session_state.pop("startpoint_output", None)
            return
        body = saved["result"]["payload"]
        if body["issues"]:
            for issue in body["issues"]: st.info(issue["label"])
            return
        st.success("시작점 후보 검토를 완료했습니다. 계좌 잔고는 저장되지 않았습니다.")
        cols = st.columns(2)
        cols[0].metric("검토 시작 평가액 (USD)", f"{body['opening_valuation']['nav_usd']:,.2f}")
        cols[1].metric("검토 사용 가능 현금 (USD)", f"{body['opening_valuation']['available_cash_usd']:,.2f}")
        st.caption("이 기준일 이전의 원금·수익률을 복원한 결과는 아닙니다. 이후 실제 거래·입출금·비용·가격을 확인해 연결해야 성과를 계산할 수 있습니다.")
        st.download_button("시작점 검토 자료 받기", encode({"candidate":saved["candidate"],"review":saved["result"]}),
                           "account_startpoint_review.json", mime="application/json", key="startpoint_download")
        if enable_storage:
            from ui.streamlit_recording_panel import _review_and_save
            memo = st.text_input("시작점 보관 메모 (선택)", key="api_startpoint_memo")
            body = {"candidate":saved["candidate"], "reviewed_at":saved["reviewed_at"],
                    "review_sha256":saved["result"]["sha256"], "memo":memo}
            _review_and_save(st, "api_startpoint", "ACCOUNT_STARTPOINT_DECLARE", body, {"kind":"ACCOUNT_STARTPOINT"})

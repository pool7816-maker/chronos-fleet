"""Explicit read-only review of a pinned opening and subsequent declared facts."""
OPENING_SOURCES = {"UNSELECTED": "시작점 선택 전", "REVIEW_FILE": "내려받은 시작점 검토 파일",
                   "STORED_VERSION": "보관한 시작점의 특정 버전"}
FOLLOWUP_SOURCES = {"JSON_FILE": "이후 사건·가격 JSON", "LOCAL_DATABASE": "기존 자료로 후보 준비"}


def _read_upload(upload):
    from research_observations import ResearchError, read_json
    if upload.size > 4_000_000:
        raise ResearchError("ACCOUNT_REPORT_UPLOAD_SIZE")
    return read_json(upload.getvalue())


def _stored_list():
    from platform_api_core import readonly_snapshot
    from platform_startpoint_commands import snapshot, TARGET
    with readonly_snapshot() as scope:
        return snapshot(scope.connection, TARGET)


def _stored_version(request_id, reviewed_at):
    from platform_api_core import readonly_snapshot
    from declared_account_report import load_stored_opening
    with readonly_snapshot() as scope:
        return load_stored_opening(scope.connection, request_id, reviewed_at)


def render_declared_account_report_panel(st, *, reviewed_at=None):
    from datetime import datetime, timezone
    from research_observations import digest, encode
    from declared_account_report import review, template, verify_opening

    with st.expander("확인한 시작점 이후의 성과 검토", expanded=False):
        st.caption("시작점 후보와 이후 실제 사건·비조정 가격을 연결해 달러 성과를 계산합니다. 계좌 전체 과거 성과와 기존 참고 성과는 별도입니다.")
        source = st.radio("성과 시작점 자료", list(OPENING_SOURCES), format_func=OPENING_SOURCES.get,
                          key="declared_report_opening_source")
        now = reviewed_at or datetime.now(timezone.utc).isoformat(timespec="microseconds")
        document, storage = None, None
        if source == "REVIEW_FILE":
            uploaded = st.file_uploader("시작점 검토 JSON", type=["json"], key="declared_report_opening_upload")
            if uploaded is not None:
                try:
                    document = _read_upload(uploaded)
                except (ValueError, TypeError, OSError):
                    st.session_state.pop("declared_report_output", None)
                    st.error("시작점 검토 파일을 읽지 못했습니다. 기존 파일과 근거를 보존해 주세요.")
                    return
        elif source == "STORED_VERSION":
            if st.button("보관된 시작점 목록 읽기", key="declared_report_history_load"):
                st.session_state.pop("declared_report_stored", None)
                st.session_state.pop("declared_report_history", None)
                st.session_state.pop("declared_report_output", None)
                try:
                    st.session_state["declared_report_history"] = _stored_list()
                except Exception:
                    st.error("보관 목록을 확인하지 못했습니다. 기존 시작점은 보존됩니다.")
            history = st.session_state.get("declared_report_history")
            if history is not None:
                choices = {item["request_id"]: item for item in history["recent_versions"]}
                if not choices:
                    st.info("보관한 시작점이 없습니다. 확인 전 잔고로 시작점을 만들지 않습니다.")
                else:
                    selected = st.selectbox("계산에 쓸 시작점 버전", list(choices), index=None,
                        format_func=lambda key: f"{choices[key]['version']} · {choices[key]['as_of_date']} · {choices[key]['recorded_at']}",
                        key="declared_report_stored_id")
                    st.caption("최근 25개 버전입니다. 최신 버전을 자동 선택하지 않으며 이전 저장 이력은 보존됩니다." if history["truncated"]
                               else "버전을 직접 선택한 뒤 원래 확인서와 내용을 대조해 불러옵니다.")
                    if st.button("선택한 시작점 읽기", key="declared_report_stored_load", disabled=selected is None):
                        st.session_state.pop("declared_report_stored", None)
                        st.session_state.pop("declared_report_output", None)
                        try:
                            st.session_state["declared_report_stored"] = _stored_version(selected, now)
                        except Exception:
                            st.error("선택한 시작점의 내용·확인서를 검증하지 못했습니다. 다른 버전으로 대신하지 않습니다.")
                    saved = st.session_state.get("declared_report_stored")
                    if saved and saved["storage"]["request_id"] == selected:
                        document, storage = saved["document"], saved["storage"]
                        st.caption(f"선택한 보관 버전 {storage['version']} · 원래 저장 시각 {storage['recorded_at']}")
        if document is None:
            st.session_state.pop("declared_report_output", None)
            return
        try:
            opening = verify_opening(document, now)
            blank = template(document, now)
        except (ValueError, TypeError, KeyError, OverflowError):
            st.session_state.pop("declared_report_output", None)
            st.error("시작점 검토 당시 내용·해시·확인이 일치하지 않습니다. 원래 자료를 확인해 주세요.")
            return
        st.caption(f"선택한 시작점 마감 {opening['date']} · 검토 해시 {document['review']['sha256'][:12]}")
        st.download_button("선택 시작점 검토 파일 받기", encode(document), "selected_account_startpoint.json",
                           mime="application/json", key="declared_report_opening_download")
        st.download_button("이후 사건·가격 자료 양식 받기", encode(blank), "account_followup_template.json",
                           mime="application/json", key="declared_report_template_download")
        st.caption("양식은 날짜·수수료·사건을 채우지 않은 미완성 자료입니다. 자동으로 원장을 변환하거나 가격을 받지 않습니다.")
        followup_source = st.radio("이후 자료 준비 방법", list(FOLLOWUP_SOURCES), format_func=FOLLOWUP_SOURCES.get,
                                   key="declared_report_followup_source")
        prepared = None
        if followup_source == "LOCAL_DATABASE":
            from ui.account_followup_preparation_panel import render as render_preparation
            local = render_preparation(st, document, storage, now)
            if local is None:
                st.session_state.pop("declared_report_output", None)
                return
            followup, prepared = local
        else:
            st.session_state.pop("declared_report_preparation", None)
            uploaded = st.file_uploader("이후 사건·가격 JSON", type=["json"], key="declared_report_followup_upload")
            if uploaded is None:
                st.session_state.pop("declared_report_output", None)
                st.info("시작점 다음 거래일부터 선택 종료일까지의 가격·사건 자료가 필요합니다.")
                return
            try:
                followup = _read_upload(uploaded)
            except (ValueError, TypeError, OSError):
                st.session_state.pop("declared_report_output", None)
                st.error("이후 자료는 4MB 이하의 유효한 JSON으로 선택해 주세요.")
                return
        try:
            selection = digest([document, followup, storage, prepared])
        except (ValueError, TypeError, OSError):
            st.session_state.pop("declared_report_output", None)
            st.error("이후 자료는 4MB 이하의 유효한 JSON으로 선택해 주세요.")
            return
        confirmed = st.checkbox("선택한 시작점과 이후 자료를 검토용으로 계산합니다", value=False, key="declared_report_confirm")
        if st.button("시작점 이후 성과 검토", key="declared_report_calculate", disabled=not confirmed):
            st.session_state.pop("declared_report_output", None)
            if prepared is not None:
                from ui.account_followup_preparation_panel import revalidate
                try:
                    revalidate(document, storage, prepared, now)
                except Exception:
                    st.error("기존 자료가 바뀌었거나 다시 확인할 수 없습니다. 후속 후보를 새로 준비하고 확인해 주세요.")
                    return
            try:
                st.session_state["declared_report_output"] = {"selection": selection, "result": review(document, followup, now)}
            except (ValueError, TypeError, KeyError, OverflowError):
                st.error("종료일·연속 거래일·비용·결제일·가격과 시작점 연결을 확인해 주세요. 누락 값은 추정하지 않습니다.")
        saved = st.session_state.get("declared_report_output")
        if not saved or saved["selection"] != selection or not confirmed:
            st.session_state.pop("declared_report_output", None)
            return
        result = saved["result"]
        body = result["payload"]
        if body["issues"]:
            for item in body["issues"]:
                st.info(item["label"])
        else:
            account = body["account"]["payload"]
            book = account["replay"]["payload"]
            cols = st.columns(3)
            cols[0].metric("종료 평가액 (USD)", f"{book['rows'][-1]['nav_usd']:,.2f}")
            cols[1].metric("일말 흐름 가정 수익률", f"{book['linked_return_pct']:,.2f}%")
            cols[2].metric("입출금 제외 순손익 (USD)", f"{book['net_investment_pnl_usd']:,.2f}")
            mwr = account["money_weighted_return"]["payload"]
            if mwr["state"] == "CALCULATED_UNIQUE_DECLARED_IRR":
                st.metric("금액가중 수익률 (연율, ACT/365)", f"{mwr['annualized_return_pct']:,.2f}%")
            else:
                st.info("금액가중 수익률은 단일 해 또는 수치 안정성 확인 대기입니다.")
            st.caption(f"계산 구간 {body['from_date']} 마감 ~ {body['through_date']} 마감 · {len(book['rows'])}거래일. 실제 계좌 인증·성과 추적 시작은 아닙니다.")
            import pandas as pd
            curve = [{"거래일": body["from_date"], "선언 계좌": 100.}]
            curve.extend({"거래일": row["date"], "선언 계좌": row["linked_index_base_100"]} for row in book["rows"])
            if body["qqq_comparison"]:
                curve[0]["QQQ+선언 현금"] = 100.
                for row, paired in zip(curve[1:], body["qqq_comparison"]["payload"]["rows"]):
                    row["QQQ+선언 현금"] = paired["qqq_index_base_100"]
            st.line_chart(pd.DataFrame(curve).set_index("거래일"))
            st.caption(f"입출금 효과를 구분한 시작값 100 · 검토 시각 {body['reviewed_at']}")
            rows = [{"종목": row["ticker"], "기간 손익 (USD)": row["net_period_pnl_usd"],
                     "매매 비용 (USD)": row["trade_fees_usd"],
                     "배당 순액 (USD)": row["gross_distributions_usd"] - row["withholding_usd"]}
                    for row in body["period_attribution"]["payload"]["securities"]]
            if rows:
                st.dataframe(rows, hide_index=True, width="stretch")
            costs = body["period_attribution"]["payload"]["unallocated_account_cost_pnl_usd"]
            st.caption(f"종목에 배분하지 않은 계좌 비용 손익 USD {costs:,.2f}. 기간 손익은 세금 FIFO 실현손익·종목별 수익률 기여와 다릅니다.")
            if body["qqq_comparison"]:
                pair = body["qqq_comparison"]["payload"]
                st.metric("QQQ+선언 현금 대비 수익률 차이 (%p)", f"{pair['return_difference_pp']:,.2f}")
                st.caption("동일 초기 자본·외부 흐름·평가일의 선언 경로 비교입니다. QQQ 100% 매수보유·동일 실거래 비용 인증은 아닙니다.")
            else:
                st.info("QQQ 비교 자료가 없어 비교 수익률은 계산하지 않았습니다.")
        portable = {"contract": "chronos.declared_account_report_artifact.v1", "opening": document,
                    "followup": followup, "storage_reference": storage, "result": result}
        if prepared is not None:
            portable["preparation"] = prepared
        st.download_button("검토 결과·입력 받기", encode(portable), "declared_account_report_" + result["sha256"][:12] + ".json",
                           mime="application/json", key="declared_report_download")
        for limitation in body["limitations"]:
            st.caption(limitation)

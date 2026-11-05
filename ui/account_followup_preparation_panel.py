"""Click-only preparation; never starts collection or treats silence as fact."""
from copy import deepcopy
from datetime import timedelta

from analyzers.execution_lineage import latest_completed_xnys_session
from declared_account_report import CONFIRMATIONS, verify_opening
from research_observations import ResearchError, day, digest, encode


def _read(document, storage, through_date, reviewed_at):
    from platform_api_core import readonly_snapshot
    from declared_account_report import load_stored_opening
    from account_followup_preparation import capture
    with readonly_snapshot() as scope:
        if storage is not None:
            saved = load_stored_opening(scope.connection, storage["request_id"], reviewed_at)
            if saved["document"] != document or saved["storage"] != storage:
                raise ResearchError("FOLLOWUP_PREPARATION_STORED_SELECTION_CHANGED")
        return capture(scope.connection, document, through_date, reviewed_at)


def revalidate(document, storage, prepared, reviewed_at):
    """A fresh read on calculation only. Never silently swap the user's input."""
    from account_followup_events import CONTRACT as EVENTS_CONTRACT, review as review_events
    try:
        from account_followup_receipt_hints import BUNDLE_CONTRACT
        if prepared["payload"]["contract"] == BUNDLE_CONTRACT:
            from ui.account_followup_receipt_hints_panel import revalidate as revalidate_hints
            revalidate_hints(document, storage, prepared, reviewed_at)
            return
        if prepared["payload"]["contract"] == EVENTS_CONTRACT:
            body = prepared["payload"]
            if review_events(document, body["preparation"], body["inputs"], body["reviewed_at"]) != prepared:
                raise ResearchError("FOLLOWUP_PREPARATION_EVENT_REVIEW_CHANGED")
            prepared = body["preparation"]
        current = _read(document, storage, prepared["payload"]["through_date"], reviewed_at)
        old, new = prepared["payload"], current["payload"]
        if any(old[key] != new[key] for key in ("source_sha256", "draft", "state", "startpoint_document_sha256")):
            raise ResearchError("FOLLOWUP_PREPARATION_STALE_SOURCE")
    except Exception:
        # The parent hides results; discard this capture as well so an old set
        # of confirmations cannot be retried after a failed or changed read.
        from streamlit import session_state
        session_state.pop("declared_report_preparation", None)
        session_state.pop("declared_report_output", None)
        raise


def render(st, document, storage, reviewed_at):
    """Return an explicitly confirmed draft plus the exact preparation or None."""
    from account_followup_preparation import MAX_DAYS, confirm_draft
    opening = verify_opening(document, reviewed_at)
    start = day(opening["date"])
    completed = day(latest_completed_xnys_session(reviewed_at)["latest_completed_session_date"])
    if completed <= start:
        st.session_state.pop("declared_report_preparation", None)
        st.info(f"시작점은 {start.isoformat()} 마감입니다. 그 이후 미국 거래일이 아직 마감되지 않아 후속 자료를 준비할 수 없습니다. 최근 완료 거래일: {completed.isoformat()}.")
        return None
    opening_context = digest([document, storage])
    if st.session_state.get("declared_report_prepare_opening") != opening_context:
        st.session_state["declared_report_prepare_opening"] = opening_context
        st.session_state.pop("declared_report_prepare_end", None)
        st.session_state.pop("declared_report_preparation", None)
    through = st.date_input("기존 자료를 확인할 종료 거래일", value=None,
        min_value=start + timedelta(days=1), max_value=min(completed, start + timedelta(days=MAX_DAYS)),
        key="declared_report_prepare_end")
    end = through.isoformat() if through is not None else None
    context = digest([document, storage, end])
    saved = st.session_state.get("declared_report_preparation")
    if saved and saved["context"] != context:
        st.session_state.pop("declared_report_preparation", None)
        saved = None
    st.caption("기존 DB를 읽어 가격 후보와 새 기록을 확인합니다. 새 가격 수집·원장 저장은 없습니다. 기록이 보이지 않는 구간도 실제 사건·가격 확인이 필요합니다.")
    if st.button("기존 자료로 후속 후보 준비", disabled=end is None, key="declared_report_prepare"):
        st.session_state.pop("declared_report_preparation", None)
        st.session_state.pop("declared_report_output", None)
        try:
            result = _read(document, storage, end, reviewed_at)
            serial = st.session_state.get("declared_report_prepare_serial", 0) + 1
            st.session_state["declared_report_prepare_serial"] = serial
            saved = {"context": context, "result": result, "serial": serial}
            st.session_state["declared_report_preparation"] = saved
        except Exception:
            saved = None
            st.error("완료된 미국 거래일과 기존 자료를 확인해 주세요. 자료가 크거나 읽기에 실패하면 후보를 만들지 않습니다.")
    if saved is None:
        return None
    prepared = saved["result"]
    body = prepared["payload"]
    st.caption(f"자료를 읽은 시각 {body['read_at']} · {len(body['required_sessions'])}거래일 · 이후 구간 거래 행 {len(body['observed_period_trades'])}개 · 시작점 검토 이후 기록 {len(body['subsequent_records'])}개")
    candidates = [{"거래일": row["date"], "종목": row["ticker"], "가격 후보 (USD)": ', '.join(str(v) for v in row["values"]),
                   "상태": {"MISSING": "가격 없음", "CONFLICT": "가격 충돌", "SINGLE_NUMERIC_CANDIDATE": "단일 수치 · 조정 방식 미확인"}[row["state"]]}
                  for row in body["price_candidates"]]
    if candidates:
        st.dataframe(candidates, hide_index=True, width="stretch")
    artifact = {"opening": document, "storage_reference": storage, "preparation": prepared}
    st.download_button("후속 후보·근거 받기", encode(artifact), "account_followup_preparation.json",
                       mime="application/json", key="declared_report_preparation_download")
    if body["state"] != "UNCONFIRMED_NO_RECORDED_EVENT_DRAFT":
        st.info("누락·충돌 가격 또는 검토할 기록이 있습니다. 원래 근거를 보존하고 사건·비용·날짜를 직접 검토합니다.")
        for code in sorted({item["code"] for item in body["issues"]}):
            labels = {"UNAVAILABLE_SCHEMA": "필요한 원장·확인서 구조가 없습니다.",
                "PERIOD_RECORDS_NEED_EVENT_REVIEW": "구간에 기록된 거래·현금 행의 사건·비용·날짜 검토가 필요합니다.",
                "SUBSEQUENT_RECORDS_NEED_REVIEW": "시작점 검토 뒤의 새 기록·과거 기록 정정 여부를 확인해야 합니다.",
                "INVALID_LEDGER_DATE": "날짜를 확인할 수 없는 원장 행이 있습니다.",
                "INVALID_RECEIPT_TIME": "확보 시각을 확인할 수 없는 기록 확인서가 있습니다.",
                "FUTURE_RECEIPT": "현재 시각 이후로 표시된 기록 확인서가 있습니다.",
                "INVALID_OR_UNKNOWN_PRICE_DATE": "관측일·반영일을 확인할 수 없는 가격 행이 있습니다.",
                "PRICE_MISSING": "필요 거래일·보유 종목의 가격이 없습니다.",
                "PRICE_CONFLICT": "같은 거래일·종목에 서로 다른 가격이 있습니다."}
            st.caption(labels[code])
        from ui.account_followup_events_panel import render as render_events
        return render_events(st, document, prepared, saved["serial"], reviewed_at, storage=storage)
    # Absence of observed records is not event completeness: the same structured
    # path also accepts actual events absent from this bounded capture.
    from ui.account_followup_events_panel import render as render_events
    declared = render_events(st, document, prepared, saved["serial"], reviewed_at, storage=storage)
    if st.session_state.get(f"declared_event_{saved['serial']}_opened"):
        return declared
    st.warning("이 후보의 사건 목록은 비어 있지만 사건이 없었다는 증거는 아닙니다. 실제 거래·입출금·배당·분할·비용이 있었다면 이 후보를 계산하지 말고 사건 자료를 검토해 주세요. 저장 가격의 조정 방식도 아직 미확인입니다.")
    checks = {key: st.checkbox(label, value=False,
              key=f"declared_report_local_{saved['serial']}_{key}") for key, label in CONFIRMATIONS.items()}
    if not all(checks.values()):
        return None
    return confirm_draft(document, prepared, deepcopy(checks), reviewed_at), prepared

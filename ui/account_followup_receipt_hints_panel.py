"""Click-only receipt hints. Passive reruns operate on captured session data."""
from copy import deepcopy

from account_followup_receipt_hints import (MAX_HINTS, bundle, capture, choices, unbundle, validate_hint)
from research_observations import ResearchError, day, instant


def _source(con, document, storage, prepared, reviewed_at):
    from account_followup_preparation import capture as capture_source
    from declared_account_report import load_stored_opening
    if storage is not None:
        saved = load_stored_opening(con, storage["request_id"], reviewed_at)
        if saved["document"] != document or saved["storage"] != storage:
            raise ResearchError("RECEIPT_HINT_STORED_SELECTION_CHANGED")
    current = capture_source(con, document, prepared["payload"]["through_date"], reviewed_at)
    if any(current["payload"][key] != prepared["payload"][key] for key in
           ("source_sha256", "state", "draft", "startpoint_document_sha256")):
        raise ResearchError("RECEIPT_HINT_PREPARATION_STALE")
    return current


def read_hint(document, storage, prepared, reference, reviewed_at):
    from platform_api_core import readonly_snapshot
    with readonly_snapshot() as scope:
        _source(scope.connection, document, storage, prepared, reviewed_at)
        return capture(scope.connection, document, prepared, reference, reviewed_at)


def revalidate(document, storage, wrapped, reviewed_at):
    """Recheck all selected originals and the opening in one owner snapshot."""
    from platform_api_core import readonly_snapshot
    from account_followup_events import review
    event_review, bindings = unbundle(wrapped)
    body = event_review["payload"]
    if review(document, body["preparation"], body["inputs"], body["reviewed_at"]) != event_review:
        raise ResearchError("RECEIPT_HINT_EVENT_REVIEW_CHANGED")
    with readonly_snapshot() as scope:
        current = _source(scope.connection, document, storage, body["preparation"], reviewed_at)
        for binding in bindings:
            previous = validate_hint(body["preparation"], binding["hint"])
            if instant(previous["read_at"]) > instant(reviewed_at):
                raise ResearchError("RECEIPT_HINT_FUTURE_READ")
            refreshed = capture(scope.connection, document, body["preparation"], previous["reference"], reviewed_at)["payload"]
            if any(previous[key] != refreshed[key] for key in previous if key != "read_at"):
                raise ResearchError("RECEIPT_HINT_CHANGED")
    return current


def slot_is_empty(state, prefix, index):
    key = prefix + f"_{index}_"
    for name in list(state):
        if name.startswith(key):
            value = state[name]
            if name == key + "kind" and value in (None, "UNREVIEWED"):
                continue
            if value is not None and value != "":
                return False
    return True


def apply_hint(state, prepared, prefix, index, hint):
    """Fill a selected untouched slot once, before its widgets are instantiated."""
    body = validate_hint(prepared, hint)
    bindings = list(state.get(prefix + "_receipt_bindings", []))
    event_id = f"event-{index + 1:03d}"
    count = state.get(prefix + "_count")
    if (type(index) is not int or type(count) is not int or not 0 <= index < count
            or not slot_is_empty(state, prefix, index) or len(bindings) >= MAX_HINTS
            or any(item["hint"]["payload"]["request_id"] == body["request_id"]
                   or item["event_id"] == event_id for item in bindings)):
        raise ResearchError("RECEIPT_HINT_ALREADY_USED_OR_EDITED")
    candidate = body["candidate"]
    key = prefix + f"_{index}_"
    assignments = {key + "kind": "DIVIDEND", key + "DIVIDEND_date": None,
                   key + "DIVIDEND_evidence": candidate["evidence"]}
    for field, value in candidate["facts"].items():
        assignments[key + "DIVIDEND_" + field] = day(value) if field == "pay_date" and value is not None else value
    for name, value in assignments.items():
        state[name] = value
    state[prefix + "_receipt_bindings"] = bindings + [{"event_id": event_id, "hint": deepcopy(hint)}]
    state.pop("declared_report_output", None)


def render(st, document, storage, prepared, prefix, reviewed_at, count):
    available = choices(prepared)
    if not available:
        return True
    with st.expander("저장된 배당 기록으로 미확인 초안 채우기"):
        st.caption("선택한 배당 기록을 다시 확인해 알려진 종목·입금일·금액만 채웁니다. 수급권 발생일과 모르는 세전 금액·원천세는 비워 두며, 사건 연결과 확인 항목은 직접 검토합니다. 증권사 원본을 대조했다는 뜻은 아닙니다.")
        options = {item["reference"]: item for item in available}
        selected = st.selectbox("초안의 근거로 읽을 배당 기록", list(options), index=None,
            format_func=lambda ref: options[ref]["row"]["request_id"] + " · " + options[ref]["row"]["recorded_at"],
            key=prefix + "_receipt_selection")
        target = st.selectbox("채울 미입력 사건", list(range(count or 0)), index=None,
            format_func=lambda index: f"사건 {index + 1}", key=prefix + "_receipt_target")
        used = st.session_state.get(prefix + "_receipt_bindings", [])
        blocked = (selected is None or target is None or not slot_is_empty(st.session_state, prefix, target)
                   or any(item["hint"]["payload"]["reference"] == selected for item in used))
        if st.button("선택한 배당 사실로 미확인 초안만 채우기", disabled=blocked, key=prefix + "_receipt_apply"):
            st.session_state.pop("declared_report_output", None)
            try:
                # Reject reuse/edits before doing any new read.
                if not slot_is_empty(st.session_state, prefix, target):
                    raise ResearchError("RECEIPT_HINT_ALREADY_USED_OR_EDITED")
                hint = read_hint(document, storage, prepared, selected, reviewed_at)
                apply_hint(st.session_state, prepared, prefix, target, hint)
            except Exception:
                st.session_state.pop("declared_report_preparation", None)
                st.error("선택 자료가 바뀌었거나 다시 확인할 수 없습니다. 입력을 덮지 않으며 기존 자료로 후보를 새로 준비해 주세요.")
                return False
        if used:
            st.caption("이미 사용한 확인서나 편집한 사건에는 다시 채우지 않습니다. 수급권 발생일은 직접 확인해 주세요.")
    return True


def wrap_if_used(state, prefix, event_review):
    bindings = state.get(prefix + "_receipt_bindings", [])
    return bundle(event_review, bindings) if bindings else event_review

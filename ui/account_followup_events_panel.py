"""Structured, explicit declarations on an already captured read-only source."""
from datetime import timedelta

from account_followup_events import (DATE_LABELS, DISPOSITIONS, EVENT_FIELDS, EVENT_KINDS,
    FIELD_LABELS, MAX_EVENTS, RESOLVABLE_ISSUES, blank_inputs, confirm_draft, observations, review)
from declared_account_report import CONFIRMATIONS
from research_observations import day, digest, encode

ISSUE_LABELS = {"EVENT_COUNT_UNREVIEWED": "구간 사건 수를 직접 확인해 주세요. 0건도 명시 확인이 필요합니다.",
    "EVENT_KIND_UNREVIEWED": "각 사건의 유형을 직접 선택해 주세요.",
    "EVENT_FACTS_MISSING": "각 사건의 실제 수치·날짜·외부 문서/사건 ID가 필요합니다. 비용 0도 직접 확인해야 합니다.",
    "OBSERVATION_UNREVIEWED": "관측한 원장 행과 확인서를 각각 검토해 주세요.",
    "OBSERVATION_EVENT_REQUIRED": "연결할 사건 하나를 선택해 주세요.",
    "OBSERVATION_REASON_REQUIRED": "사건에 연결하지 않는 근거를 메모로 남겨 주세요.",
    "ADDITIONAL_PRICE_REQUIRED": "새 보유 종목의 해당 거래일 비조정 종가와 문서 ID를 확인해 주세요."}


def render(st, document, prepared, serial, reviewed_at, storage=None):
    """Only an explicit receipt-hint click reads; other rendering is in memory."""
    body = prepared["payload"]
    if any(item["code"] not in RESOLVABLE_ISSUES for item in body["issues"]):
        st.info("먼저 기존 가격·날짜·원장 구조 문제를 확인해 주세요. 사건 입력으로 자료 공백을 추정하지 않습니다.")
        return None
    prefix = f"declared_event_{serial}"
    if st.button("사건·연결 검토 열기", key=prefix + "_open"):
        st.session_state[prefix + "_opened"] = True
        st.session_state.pop("declared_report_output", None)
    if not st.session_state.get(prefix + "_opened"):
        st.caption("사건 있는 구간도 아래 검토를 열어 수치·날짜를 직접 입력할 수 있습니다. 원래 원장과 확인서는 그대로 보존됩니다.")
        return None
    st.warning("아래 입력은 이 성과 검토에만 쓰입니다. 원장의 현금 행·메모를 배당·입출금으로 자동 해석하지 않습니다. 배당은 지급일과 수급권 발생일을 구분하며, 매매 수수료·원천세·결제일을 추정하지 않습니다.")
    try:
        inputs = blank_inputs(prepared)
        observed = observations(prepared)
    except (ValueError, TypeError, KeyError):
        st.error("한 번에 검토할 자료 한도를 넘었습니다. 원래 자료를 보존하고 기존 사건·가격 JSON 경로를 이용해 주세요.")
        return None
    count = st.number_input("검토 구간의 실제 사건 수 (없으면 직접 0 입력)", value=None,
        min_value=0, max_value=MAX_EVENTS, step=1, key=prefix + "_count")
    inputs["event_count"] = count
    from ui.account_followup_receipt_hints_panel import render as render_hints, wrap_if_used
    if not render_hints(st, document, storage, prepared, prefix, reviewed_at, count):
        return None
    start = day(body["from_date"]) + timedelta(days=1)
    end = day(body["through_date"])
    for index in range(count or 0):
        event_id, event_key = f"event-{index + 1:03d}", prefix + f"_{index}"
        with st.expander(f"사건 {index + 1} · 위에서 아래 순서로 같은 날 사건 반영", expanded=True):
            kind = st.selectbox("사건 유형", list(EVENT_KINDS), format_func=EVENT_KINDS.get, key=event_key + "_kind")
            if kind == "UNREVIEWED":
                inputs["events"].append({"id": event_id, "kind": kind, "date": None, "facts": {}, "evidence": ""})
                continue
            on = st.date_input(DATE_LABELS[kind], value=None, min_value=start, max_value=end,
                               key=event_key + "_" + kind + "_date")
            # input-governance: allow-free-text — 실제 증권사 문서/체결/배당의 열린 식별자이며 분류에 쓰지 않는다.
            evidence = st.text_input("외부 문서·사건 ID", value="", max_chars=2000, key=event_key + "_" + kind + "_evidence")
            facts = {}
            for field in EVENT_FIELDS[kind]:
                key = event_key + "_" + kind + "_" + field
                if field == "ticker":
                    # input-governance: allow-free-text — 티커는 열린 증권 식별자이며 분류 코드를 대신하지 않는다.
                    facts[field] = st.text_input(FIELD_LABELS[field], value="", max_chars=12, key=key).strip().upper()
                elif field in ("settlement_date", "pay_date"):
                    minimum = min(on or start, st.session_state.get(key) or on or start)
                    selected = st.date_input(FIELD_LABELS[field], value=None, min_value=minimum, key=key)
                    facts[field] = selected.isoformat() if selected is not None else None
                else:
                    facts[field] = st.number_input(FIELD_LABELS[field], value=None, min_value=0.0, format="%.8f", key=key)
            inputs["events"].append({"id": event_id, "kind": kind, "date": on.isoformat() if on else None,
                                     "facts": facts, "evidence": evidence})
    if observed:
        st.caption("같은 경제 사건의 원장 행과 확인서를 한 사건에 함께 연결하면 한 번만 계산합니다. 관측 자료 하나를 여러 사건에 중복 연결할 수 없습니다. 묶음 확인서는 참고 자료로 검토하고 각 실제 사건 ID를 따로 입력해 주세요.")
    choices = {value["id"]: f"사건 {index + 1} · {EVENT_KINDS[value['kind']]}"
               for index, value in enumerate(inputs["events"])}
    for index, row in enumerate(observed):
        key = prefix + f"_observation_{index}"
        decision = inputs["observations"][index]
        with st.expander(f"관측 자료 {index + 1} · {row['table']} · {row['reference'][:12]}"):
            st.json(row["row"])
            disposition = st.selectbox("관측 자료 검토", list(DISPOSITIONS), format_func=DISPOSITIONS.get, key=key + "_disposition")
            decision["disposition"] = disposition
            if disposition == "LINK_EVENT":
                decision["event_id"] = st.selectbox("연결할 실제 사건", list(choices), index=None,
                    format_func=choices.get, key=key + "_event")
            elif disposition != "UNREVIEWED":
                decision["memo"] = st.text_area("사건에 연결하지 않는 근거 메모", value="", max_chars=2000,
                                                key=key + "_" + disposition + "_memo")
    # First inspect requirements in memory. No database/provider call occurs.
    try:
        partial = review(document, prepared, inputs, reviewed_at)
        for slot in partial["payload"]["required_additional_prices"]:
            key = prefix + "_price_" + slot["date"] + "_" + slot["ticker"]
            price = st.number_input(f"{slot['date']} · {slot['ticker']} 비조정 종가 (USD)", value=None,
                                    min_value=0.0, format="%.8f", key=key)
            evidence = st.text_input(f"{slot['date']} · {slot['ticker']} 가격 문서 ID", value="", max_chars=2000, key=key + "_evidence")
            inputs["additional_prices"].append({**slot, "price_usd": price, "evidence": evidence})
        context = digest([prepared["sha256"], inputs])
        previous = st.session_state.get(prefix + "_review_context")
        if previous is None or previous["sha256"] != context:
            previous = {"sha256": context, "reviewed_at": reviewed_at}
            st.session_state[prefix + "_review_context"] = previous
        reviewed = review(document, prepared, inputs, previous["reviewed_at"])
        auditable = wrap_if_used(st.session_state, prefix, reviewed)
    except (ValueError, TypeError, KeyError, OverflowError):
        st.session_state.pop("declared_report_output", None)
        st.error("사건의 중복 연결·실제 수량·수급권/지급/결제일·비용을 확인해 주세요. 빈 값·모르는 값은 0이나 추정일로 바꾸지 않습니다.")
        return None
    st.download_button("사건 검토 입력·원래 근거 받기", encode({"opening": document, "event_review": auditable}),
                       "account_followup_event_review.json", mime="application/json", key=prefix + "_download")
    if reviewed["payload"]["issues"]:
        for code in sorted({item["code"] for item in reviewed["payload"]["issues"]}):
            st.caption(ISSUE_LABELS.get(code, "기존 자료의 누락·충돌·날짜를 다시 확인해 주세요."))
        return None
    st.caption("사건 목록과 각 관측 자료의 검토를 마쳤습니다. 사건 0건·비용 0·공급 완전성도 아래 확인 전에는 확정하지 않습니다. 새 준비 또는 입력 변경 때 네 확인을 다시 받습니다.")
    # Hash excludes wall-clock review time: passive reruns retain a user's checks;
    # every event, link, explanation and price edit creates fresh false checks.
    confirmation_key = digest([prepared["sha256"], inputs])
    checks = {key: st.checkbox(label, value=False, key=f"{prefix}_{confirmation_key}_{key}")
              for key, label in CONFIRMATIONS.items()}
    if not all(checks.values()):
        return None
    return confirm_draft(document, reviewed, checks, reviewed_at), auditable

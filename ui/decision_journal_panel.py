"""Structured journal forms. Only confirmed submissions write; no import side effects."""
from __future__ import annotations
from datetime import date


def render_decision_journal_panel(st):
    from database import get_connection, kst_today
    from decision_journal import (INTENTIONS, TIMINGS, GRADES, METRICS, capability, read_events,
                                  trade_candidates, record_decision, change_trade_link, record_review, digest)
    from research_topics import topic_options
    with st.expander("판단 기록 · 거래 연결 · 과정과 결과"):
        st.caption("판단은 원문을 보존합니다. 정정·거래 연결 해제·재평가는 새 기록으로 남깁니다.")
        try:
            con = get_connection()
            try:
                con.execute("BEGIN")
                state = capability(con)
                if not state["available"]:
                    st.info("판단 기록 기능은 선택 DB 이관(버전 8)을 승인·적용한 뒤 사용할 수 있습니다. 기존 기능은 계속 사용할 수 있습니다.")
                    return
                from decision_evidence import capability as evidence_capability
                evidence_available = evidence_capability(con)
                catalog = read_events(con, limit=100)
                trades = trade_candidates(con)
            finally:
                con.close()
        except Exception as exc:
            st.error(f"판단 자료를 읽을 수 없습니다: {type(exc).__name__}")
            return
        events = catalog["events"]
        if catalog["truncated"]:
            st.caption("화면에는 최근 기록 100개를 표시합니다. 전체 자료는 기간을 좁혀 상담 읽기 도구로 조회할 수 있습니다.")
        from ui.recording_routes import legacy_writes_allowed, render_common_recording_link
        if not legacy_writes_allowed():
            render_common_recording_link(st, "판단 원문·거래 연결·과정과 결과 평가")
            if events:
                choices = {e["event_id"]: f'{e["decision_date"]} · {e["ticker"] or "전체"} · {INTENTIONS[e["intention"]]}' for e in events}
                selected = st.selectbox("저장된 판단 보기", list(choices), format_func=choices.get, key="api_decision_read")
                st.json(next(e for e in events if e["event_id"] == selected))
            else:
                st.info("저장된 판단이 없습니다.")
            return

        today = kst_today()
        topics = {item["code"]: item["label"] for item in topic_options()}
        labels = {event["event_id"]: f"{event['decision_date']} · {event['ticker'] or '전체'} · {INTENTIONS[event['intention']]} · {event['event_id'][-8:]}"
                  for event in events}
        from ui.decision_evidence_panel import scenario_inputs, render_saved_evidence
        if not evidence_available:
            st.caption("당시 근거 보관은 별도 승인 DB 버전 9 이관 후 사용할 수 있습니다.")
        evidence_request = scenario_inputs(st, evidence_available)
        with st.form("decision_new"):
            st.write("새 판단 기록")
            timing = st.selectbox("기록 방식", list(TIMINGS), format_func=TIMINGS.get)
            decision_date = st.date_input("판단일", value=today, max_value=today)
            intention = st.selectbox("행동 방향", list(INTENTIONS), format_func=INTENTIONS.get, index=None)
            topic = st.selectbox("판단 주제", list(topics), format_func=topics.get, index=None)
            ticker = st.text_input("티커 (전체 판단이면 비워둠)")
            thesis = st.text_area("판단 근거 메모")
            condition = st.text_area("행동 조건 메모")
            invalidation = st.text_area("반증·철회 조건 메모")
            alternative = st.text_area("보류·다른 선택의 이유 메모")
            source_ref = st.text_input("참고 문서·ID (선택)")
            source_excerpt = st.text_area("당시 참고 원문 발췌 (선택)")
            correction = st.selectbox("정정 대상 판단 (선택)", [None, *labels],
                                      format_func=lambda key: labels[key] if key else "신규 판단")
            capture_evidence = st.checkbox("지금 판단의 입력·패킷·검토 계획도 보관", value=False, disabled=not evidence_available)
            confirmed = st.checkbox("이 판단과 기록 방식을 확인했습니다", value=False)
            submit = st.form_submit_button("판단 저장")
        if submit:
            if not confirmed or intention is None or topic is None:
                st.warning("행동·주제를 선택하고 확인 표시를 해주세요.")
            else:
                try:
                    record_decision(decision_date=decision_date.isoformat(), intention=intention,
                                    timing=timing, topic=topic, ticker=ticker, thesis=thesis,
                                    condition=condition, invalidation=invalidation, alternative=alternative,
                                    source_ref=source_ref, source_excerpt=source_excerpt, correction_of=correction,
                                    capture_evidence=capture_evidence, evidence_request=evidence_request if capture_evidence else None)
                    st.success("판단을 저장했습니다.")
                    st.rerun()
                except Exception as exc:
                    st.error(f"저장하지 못했습니다: {type(exc).__name__}: {exc}")
        if not events:
            st.caption("저장된 판단이 없습니다.")
            return
        selected = st.selectbox("검토할 판단", list(labels), format_func=labels.get)
        event = next(item for item in events if item["event_id"] == selected)
        st.write(event["thesis"])
        render_saved_evidence(st, event)
        st.caption(f"실제 기록 시각: {event['recorded_at']} · {TIMINGS[event['timing']]} · 과거 사전 지식·주문 권한을 인증하지 않습니다.")
        if event["active_trade_links"]:
            st.dataframe([{"거래 ID": link["trade_id"], "원장 동일성": link["ledger_state"],
                           "저장 당시 티커": link["trade_snapshot"]["ticker"],
                           "저장 당시 거래일": link["trade_snapshot"]["date"]}
                          for link in event["active_trade_links"]], hide_index=True)
        trade_labels = {row["id"]: f"{row['date']} · {row['ticker']} · {row['action']} · {row['quantity']}주 · ID {row['id']}"
                        for row in trades}
        active = {row["trade_id"]: row for row in event["active_trade_links"]}
        with st.form("decision_link_" + selected):
            trade_id = st.selectbox("실제 원장 거래 연결", list(trade_labels), format_func=trade_labels.get, index=None)
            link_note = st.text_area("연결 이유 메모")
            link_confirm = st.checkbox("실제 거래 연결을 확인했습니다", value=False)
            link_submit = st.form_submit_button("거래 연결", disabled=not trades)
        if link_submit and link_confirm and trade_id is not None:
            trade = next(row for row in trades if row["id"] == trade_id)
            previous = next((row for row in reversed(event["trade_link_history"]) if row["trade_id"] == trade_id), None)
            try:
                change_trade_link(event_id=selected, trade_id=trade_id, operation="LINK",
                                  expected_trade_sha256=trade["sha256"], expected_link_id=previous["id"] if previous else None,
                                  memo=link_note)
                st.success("거래를 연결했습니다.")
                st.rerun()
            except Exception as exc:
                st.error(f"연결하지 못했습니다: {type(exc).__name__}: {exc}")
        if active:
            with st.form("decision_unlink_" + selected):
                unlink_id = st.selectbox("해제할 거래 연결", list(active), index=None)
                unlink_note = st.text_area("해제·정정 이유 메모")
                unlink_confirm = st.checkbox("연결 해제를 확인했습니다", value=False)
                unlink_submit = st.form_submit_button("연결 해제 기록")
            if unlink_submit and unlink_confirm and unlink_id is not None:
                try:
                    change_trade_link(event_id=selected, trade_id=unlink_id, operation="UNLINK",
                                      expected_link_id=active[unlink_id]["id"], memo=unlink_note)
                    st.success("해제 이력을 추가했습니다.")
                    st.rerun()
                except Exception as exc:
                    st.error(f"해제하지 못했습니다: {type(exc).__name__}: {exc}")
        latest = event["latest_review"]
        if latest:
            st.write(f"최근 평가: 과정 {GRADES[latest['process_grade']]} / 결과 {GRADES[latest['outcome_grade']]}")
        with st.form("decision_review_" + selected):
            review_date = st.date_input("평가일", value=today, min_value=date.fromisoformat(event["decision_date"]), max_value=today)
            process = st.selectbox("과정 평가", list(GRADES), format_func=GRADES.get)
            outcome = st.selectbox("결과 평가", list(GRADES), format_func=GRADES.get)
            process_note = st.text_area("과정 근거 메모 (규칙·정보·행동)")
            outcome_note = st.text_area("결과 근거 메모 (관찰·운·미실행)")
            metric = st.selectbox("참고 정량값", list(METRICS), format_func=METRICS.get)
            value = st.number_input("참고 측정값", value=0.0)
            start = st.date_input("측정 시작일", value=today, max_value=today)
            end = st.date_input("측정 종료일", value=today, max_value=today)
            reference = st.text_input("측정 근거 문서·ID (정량값 입력 시 필수)")
            st.caption("정량값은 사용자가 확인한 참고값입니다. 시스템이 수익률을 계산하거나 판단의 기여도를 인증한 값은 아닙니다.")
            review_confirm = st.checkbox("과정과 결과를 각각 평가했습니다", value=False)
            review_submit = st.form_submit_button("평가 추가")
        if review_submit and review_confirm:
            try:
                record_review(event_id=selected, review_date=review_date.isoformat(), process_grade=process,
                              outcome_grade=outcome, process_note=process_note, outcome_note=outcome_note,
                              metric=metric, metric_value=value if metric != "NONE" else None,
                              measurement_start=start.isoformat() if metric != "NONE" else None,
                              measurement_end=end.isoformat() if metric != "NONE" else None, source_ref=reference,
                              expected_review_id=latest["id"] if latest else None,
                              expected_links_sha256=digest(event["active_trade_links"]))
                st.success("평가를 추가했습니다. 이전 평가도 보존됩니다.")
                st.rerun()
            except Exception as exc:
                st.error(f"평가하지 못했습니다: {type(exc).__name__}: {exc}")
        with st.expander("원문·연결·평가 전체 이력"):
            st.json(event)

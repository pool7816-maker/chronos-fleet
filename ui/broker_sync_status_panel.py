"""Read the same coverage as the mobile app, without network or financial saves."""
def render(st):
    from broker_sync_status import load
    with st.expander("자동 동기화 범위와 처리 상태"):
        requested = st.button("동기화 범위 확인", key="broker_sync_status_load")
        if not requested and not st.session_state.get("broker_sync_status_opened"):
            st.caption("수집·기장 상태와 모든 관측 유형의 처리 범위를 확인합니다.")
            return
        st.session_state["broker_sync_status_opened"] = True
        try:
            value = load()
        except (OSError, ValueError, RuntimeError, KeyError, TypeError, AttributeError):
            st.warning("동기화 범위와 처리 상태를 확인하지 못했습니다.")
            return
        if value["status"] == "UNAVAILABLE":
            st.warning("검증된 증권사 자료가 없습니다.")
            return
        st.caption("매일 10:20 KST · 부팅 3분 뒤 수집 · 화면은 30초마다 변경 확인")
        st.write(value["scope"])
        st.write(value["accounting_note"])
        st.write(value["cash_basis_note"])
        st.caption(f"보유·잔액: {value['snapshot_label']} · 종료일 검증: {value['history_through']}까지")
        if not value["current_day"].get("current"):
            st.warning("당일 내역 전체를 확인하지 못했습니다.")
        st.caption(value["ledger_label"])
        st.dataframe([{"증권사": r["provider_label"], "유형": r["label"],
                       "보관 관측 행": r["source_rows"], "금융 반영": r["mode_label"]}
                      for r in value["types"]], hide_index=True, width="stretch")

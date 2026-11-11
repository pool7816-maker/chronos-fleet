"""Refresh only after local evidence changes; never initiate collection or writes."""


def watch_broker_publication(st, *, key):
    from broker_refresh import read_refresh_marker
    initial_call = True

    @st.fragment(run_every=30)
    def watch():
        marker = read_refresh_marker(include_ledger=True)
        previous = st.session_state.get(key)
        st.session_state[key] = marker["key"]
        # A normal full run is already loading the new view below. Rerunning
        # before its widgets render can discard their previous session values.
        if not initial_call and previous is not None and previous != marker["key"]:
            st.rerun(scope="app")
        st.caption("30초마다 수집 완료 여부를 확인해 새 자료로 갱신합니다.")

    watch()
    initial_call = False

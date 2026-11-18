from datetime import datetime
from pathlib import Path

from streamlit.testing.v1 import AppTest

import broker_refresh as refresh


def test_marker_changes_on_collection_publication_config_and_freshness_boundary(tmp_path, monkeypatch):
    root = tmp_path
    values = {"collection": b"one", "config": b"one", "publication": b"one"}
    monkeypatch.setattr(refresh.state, "_root", lambda *a, **k: root)
    monkeypatch.setattr(refresh.state, "_read_pointer", lambda *a: values["collection"])
    monkeypatch.setattr(refresh, "_optional", lambda path, limit: values["config" if path.name == refresh.CONFIG_NAME else "publication"])
    now = datetime.fromisoformat("2026-11-11T09:00:00+09:00")
    previous = refresh.read_refresh_marker(now=now, state_root=root)
    assert previous["status"] == "AVAILABLE"
    assert str(root) not in str(previous) and "one" not in str(previous)
    assert refresh.read_refresh_marker(now=now, state_root=root) == previous
    for key in values:
        values[key] = b"two"
        latest = refresh.read_refresh_marker(now=now, state_root=root)
        assert latest["key"] != previous["key"]
        previous = latest
    assert refresh.read_refresh_marker(now=datetime.fromisoformat("2026-11-11T23:00:00+09:00"), state_root=root) != previous


def test_missing_and_unreadable_state_are_distinct(tmp_path, monkeypatch):
    absent = refresh.read_refresh_marker(state_root=tmp_path / "missing")
    assert absent["status"] == "NOT_CONFIGURED"
    monkeypatch.setattr(refresh.state, "_root", lambda *a, **k: (_ for _ in ()).throw(OSError()))
    assert refresh.read_refresh_marker(state_root=tmp_path)["status"] == "UNAVAILABLE"


def test_midnight_expires_intraday_views_before_the_next_daily_collection(tmp_path,monkeypatch):
    monkeypatch.setattr(refresh.state,'_root',lambda *a,**k:tmp_path)
    monkeypatch.setattr(refresh.state,'_read_pointer',lambda *a:b'unchanged collection')
    monkeypatch.setattr(refresh,'_optional',lambda *a:b'unchanged publication')
    before=datetime.fromisoformat('2026-11-11T23:59:59+09:00')
    after=datetime.fromisoformat('2026-11-12T00:00:00+09:00')
    first=refresh.read_refresh_marker(now=before,state_root=tmp_path)
    second=refresh.read_refresh_marker(now=after,state_root=tmp_path)
    assert first['status']==second['status']=='AVAILABLE' and first['key']!=second['key']
    assert refresh.read_refresh_marker(now=after,state_root=tmp_path)==second


def test_streamlit_change_watcher_keeps_no_change_readonly_and_reruns_once(monkeypatch):
    marker = {"key": "first", "status": "AVAILABLE"}
    monkeypatch.setattr(refresh, "read_refresh_marker", lambda **_: marker.copy())

    def app():
        import streamlit as st
        from ui.broker_refresh_panel import watch_broker_publication
        watch_broker_publication(st, key="fixture_publication")
        st.session_state["runs"] = st.session_state.get("runs", 0) + 1
        st.text_input("메모", key="note")

    at = AppTest.from_function(app).run()
    assert not at.exception and at.session_state["runs"] == 1
    at.text_input[0].input("작성 중 메모").run()
    assert not at.exception and at.text_input[0].value == "작성 중 메모"
    marker["key"] = "second"
    at.run()
    assert not at.exception and at.session_state["fixture_publication"] == "second"
    assert at.text_input[0].value == "작성 중 메모"


def test_financial_post_after_publication_changes_marker_without_another_collection(temp_db, tmp_path):
    first = refresh.read_refresh_marker(state_root=tmp_path/"absent", include_ledger=True)
    with temp_db.conn() as con:
        con.execute("INSERT INTO trades(date,ticker,action,quantity,price) VALUES('2026-11-01','QQQ','BUY',1,10)")
    second = refresh.read_refresh_marker(state_root=tmp_path/"absent", include_ledger=True)
    assert first["key"] != second["key"]


def test_same_day_policy_republication_refreshes_open_app_without_broker_collection(temp_db, tmp_path):
    root = tmp_path / "absent"
    now = datetime.fromisoformat("2026-11-19T09:00:00+09:00")
    with temp_db.conn() as con:
        con.execute(
            "INSERT INTO strategy_policy_snapshot VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            ("2026-11-19", "adaptive_growth_v2", "adaptive_growth_v2",
             "adaptive_transition_live", "M1_POLICY_TRANSITION_LIVE", "Green", "ok", "a" * 64,
             '{"market_state":"Green","qld_effective_cap":{"cap":0.15}}', "{}", now.isoformat()),
        )
    first = refresh.read_refresh_marker(now=now, state_root=root, include_ledger=True)
    with temp_db.conn() as con:
        con.execute("UPDATE strategy_policy_snapshot SET policy_json=?",
                    ('{"market_state":"Green","qld_effective_cap":{"cap":0.25}}',))
    second = refresh.read_refresh_marker(now=now, state_root=root, include_ledger=True)
    assert first["key"] != second["key"]
    assert second == refresh.read_refresh_marker(now=now, state_root=root, include_ledger=True)


def test_completed_us_session_invalidates_a_previous_day_trim_without_new_data(temp_db, tmp_path):
    root = tmp_path / "absent"
    before = datetime.fromisoformat("2026-11-19T05:59:59+09:00")
    after = datetime.fromisoformat("2026-11-19T06:00:00+09:00")
    old_view = refresh.read_refresh_marker(now=before, state_root=root, include_ledger=True)
    new_view = refresh.read_refresh_marker(now=after, state_root=root, include_ledger=True)
    assert old_view["status"] == new_view["status"] == "NOT_CONFIGURED"
    assert old_view["key"] != new_view["key"]

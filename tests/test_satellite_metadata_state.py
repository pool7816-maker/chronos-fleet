"""Real Streamlit keyed-widget regression for the two satellite forms."""
import ast
from pathlib import Path

from streamlit.testing.v1 import AppTest


def _two_forms():
    import streamlit as st
    from ui.satellite_metadata_state import metadata_widget_key
    metadata = st.session_state.setdefault("saved_metadata", {
        "concentration_group": "OLD", "risk_exposure_tags": ["OLD_TAG"]})
    for prefix in ("trade", "metadata"):
        with st.form(prefix):
            st.selectbox("group", ["OLD", "NEW"],
                index=["OLD", "NEW"].index(metadata["concentration_group"]),
                key=metadata_widget_key(prefix + "_group", "WMT", metadata))
            st.multiselect("tags", ["OLD_TAG", "NEW_TAG"],
                default=metadata["risk_exposure_tags"],
                key=metadata_widget_key(prefix + "_tags", "WMT", metadata))
            st.form_submit_button("save")


def test_both_forms_reload_saved_group_and_tags_after_other_form_save():
    app = AppTest.from_function(_two_forms, default_timeout=15).run()
    assert not app.exception
    old_keys = [item.key for item in app.selectbox]
    app.session_state["saved_metadata"] = {
        "concentration_group": "NEW", "risk_exposure_tags": ["NEW_TAG"]}
    app.run()
    assert not app.exception
    assert [item.value for item in app.selectbox] == ["NEW", "NEW"]
    assert [item.value for item in app.multiselect] == [["NEW_TAG"], ["NEW_TAG"]]
    assert all(item.key not in old_keys for item in app.selectbox)


def test_real_page_versions_all_metadata_widget_identities():
    source = (Path(__file__).resolve().parents[1] / "pages/04_trades.py").read_text(encoding="utf-8-sig")
    calls = [n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Name) and n.func.id == "metadata_widget_key"]
    assert {n.args[0].value for n in calls} == {
        "sat_group", "sat_tags", "sat_eval_ref", "sat_eval_asof",
        "sat_meta_group", "sat_meta_tags", "sat_meta_ref", "sat_meta_asof"}

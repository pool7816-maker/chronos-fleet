"""Synthetic uploads and real Streamlit clicks; no native/private files."""
from copy import deepcopy
import hashlib

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import ui.aaii_native_review_panel as panel

SCRIPT = "from ui.aaii_native_review_panel import render_aaii_native_review_panel\nrender_aaii_native_review_panel()"
DEFAULT_REVIEW_FILE = panel._review_file


class Upload:
    def __init__(self, raw, *, size=None):
        self.raw, self.size = raw, len(raw) if size is None else size
        self.name, self.file_id = 'sentiment.xls', 'SAME_SYNTHETIC_FILE_ID'
    def getvalue(self):
        return self.raw


def candidate(raw, retrieved_at):
    rows = [
        {'reported_date':'2026-11-05','bullish':42.514,'neutral':25.0,'bearish':32.486,'value':10.028,
         'valid_candidate':True,'native_row':{'quality_codes':[]}},
        {'reported_date':'2026-10-29','bullish':None,'neutral':None,'bearish':None,'value':None,
         'valid_candidate':False,'native_row':{'quality_codes':['MISSING_COMPONENT']}}]
    return {'contract':'chronos.aaii_candidate.v1','authority':'CANDIDATE_ONLY','canonical_write':False,
        'schema':'NATIVE_XLS_REPORTED_V1','scale':'fraction','raw_sha256':hashlib.sha256(raw).hexdigest(),
        'retrieved_at':retrieved_at,'selected':deepcopy(rows[0]),'observations':rows,
        'native_quality':{'candidate_valid_rows':1,'flagged_rows':1,'missing_component_rows':1,
            'invalid_component_rows':0,'sum_diagnostic_conflict_rows':0,'cached_spread_conflict_rows':0,
            'history_complete_without_flags':False,'manual_form_removal_allowed':False}}


@pytest.fixture
def setup(monkeypatch):
    selected, calls = [None], []
    monkeypatch.setattr(st, 'file_uploader', lambda *args, **kwargs: selected[0])
    monkeypatch.setattr(panel, '_quality_labels', lambda: {'MISSING_COMPONENT':'구성 값 누락'})
    def parse(raw, *, retrieved_at):
        calls.append((raw, retrieved_at))
        if raw == b'BAD':
            raise ValueError('PRIVATE_FAILURE_BODY')
        return candidate(raw, retrieved_at)
    monkeypatch.setattr(panel, '_review_file', parse)
    return selected, calls


def test_file_selection_and_reruns_do_not_parse_then_button_shows_precise_candidate(setup):
    selected, calls = setup
    at = AppTest.from_string(SCRIPT).run()
    assert not at.exception and not calls and at.button[0].disabled
    selected[0] = Upload(b'ABC')
    at.run()
    at.run()
    assert not calls and not at.metric
    at.button[0].click().run()
    assert not at.exception and len(calls) == 1
    assert [item.value for item in at.metric] == ['42.51 %','25.00 %','32.49 %','10.03 %p']
    assert at.session_state['aaii_native_cached']['selected']['value'] == 10.028
    assert at.dataframe[1].value['Reported Date'].tolist() == ['2026-10-29']
    at.run()
    assert len(calls) == 1
    assert any('2026-10-29 ~ 2026-11-05' in caption.value for caption in at.caption)


def test_same_file_metadata_but_changed_bytes_clears_previous_review_before_click(setup):
    selected, calls = setup
    selected[0] = Upload(b'ABC')
    at = AppTest.from_string(SCRIPT).run()
    at.button[0].click().run()
    assert at.metric and len(calls) == 1
    selected[0] = Upload(b'XYZ')
    at.run()
    assert not at.exception and not at.metric and len(calls) == 1
    assert 'aaii_native_cached' not in at.session_state
    at.button[0].click().run()
    assert len(calls) == 2
    assert at.session_state['aaii_native_cached']['raw_sha256'] == hashlib.sha256(b'XYZ').hexdigest()


def test_invalid_new_file_or_removal_clears_previous_without_exposing_error(setup):
    selected, calls = setup
    selected[0] = Upload(b'ABC')
    at = AppTest.from_string(SCRIPT).run()
    at.button[0].click().run()
    selected[0] = Upload(b'BAD')
    at.run()
    at.button[0].click().run()
    assert not at.exception and not at.metric
    assert 'aaii_native_cached' not in at.session_state
    assert 'PRIVATE_FAILURE_BODY' not in at.error[0].value
    selected[0] = None
    at.run()
    assert not at.metric and at.button[0].disabled


def test_upload_limit_rejects_before_parser_and_default_parser_is_lazy(setup, monkeypatch):
    selected, calls = setup
    selected[0] = Upload(b'ABC', size=panel.MAX_UPLOAD_BYTES + 1)
    at = AppTest.from_string(SCRIPT).run()
    assert not at.exception and at.button[0].disabled and not calls
    selected[0] = Upload(b'ABC')
    import collectors.aaii
    captures = []
    monkeypatch.setattr(panel, '_review_file', DEFAULT_REVIEW_FILE)
    monkeypatch.setattr(st, 'file_uploader', lambda *args, **kwargs: selected[0])
    monkeypatch.setattr(panel, '_quality_labels', lambda: {'MISSING_COMPONENT':'구성 값 누락'})
    def native(raw, **kwargs):
        captures.append(kwargs)
        return candidate(raw, kwargs['retrieved_at'])
    monkeypatch.setattr(collectors.aaii, 'parse_candidate', native)
    at = AppTest.from_string(SCRIPT).run()
    assert not captures
    at.button[0].click().run()
    assert not at.exception and len(captures) == 1
    assert captures[0]['schema'] == 'NATIVE_XLS_REPORTED_V1' and captures[0]['scale'] == 'fraction'

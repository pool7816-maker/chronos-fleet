"""Synthetic-only coverage for compact consultation and precise research reads."""
from copy import deepcopy

import pytest

from advisor.consultation_context import project_packet
from chronos_mcp.research import ResearchCatalog, RecordChanged
from chronos_mcp.research_sections import read_sections
from chronos_mcp.service import ChronosToolService, DecisionSessionRequired, SESSION_TTL_SECONDS
from tests.test_chronos_mcp import _packet, SCOPE
from tests.test_advisor_research import put


@pytest.fixture
def compact(monkeypatch):
    version = ['v1']
    journal = {'profile': 'balanced', 'sources': [{'sha256': 'journal1'}],
               'text': 'synthetic reference'}
    monkeypatch.setattr('advisor.consultation_context.journal_reference', lambda *args: deepcopy(journal))
    service = ChronosToolService(packet_loader=lambda *args: _packet(),
                                data_version_reader=lambda: version[0])
    return service, version, journal


def first(service, **kwargs):
    return service.get_advisor_context(SCOPE, context_mode='summary', **kwargs)


def follow(service, result, **kwargs):
    return first(service, decision_session_id=result['decision_session']['decision_session_id'],
                 previous_context_id=result['context_id'], **kwargs)


def test_summary_is_loss_declared_and_never_mutates_packet():
    packet = _packet()
    before = deepcopy(packet)
    summary = project_packet(packet)
    assert packet == before
    for key in ['cash', 'holdings', 'bands', 'revision', 'total_value_usd']:
        assert summary['portfolio'][key] == packet['portfolio'][key]
    assert summary['market'] == packet['market']
    assert summary['data_quality'] == packet['data_quality']
    assert summary['source_packet_identity'] == packet['identity']
    assert summary['execution_authority'] is False
    assert 'plan' not in summary['execution_status']
    assert [t['id'] for t in summary['tactics']['active_details']] == ['tactic-1']
    assert len(summary['tactics']['states']) == 17
    assert summary['omitted']


def test_explicit_ack_skips_unchanged_payload_only(compact):
    service, _, _ = compact
    initial = first(service)
    unchanged = follow(service, initial)
    assert unchanged['context_delivery']['state'] == 'UNCHANGED_REFERENCE'
    assert 'decision_summary' not in unchanged and 'journal_reference' not in unchanged
    assert unchanged['context_id'] == initial['context_id']
    assert unchanged['source_check']['data_version_checked']
    assert not unchanged['source_check']['whole_database_snapshot_verified']
    replay = first(service, decision_session_id=initial['decision_session']['decision_session_id'])
    assert replay['context_delivery']['state'] == 'SUMMARY'
    assert replay['decision_summary'] == initial['decision_summary']


def test_wrong_or_cross_session_ack_does_not_suppress_body(compact):
    service, _, _ = compact
    initial = first(service)
    new_session = first(service, previous_context_id=initial['context_id'])
    assert 'decision_summary' in new_session
    result = first(service, decision_session_id=initial['decision_session']['decision_session_id'],
                   previous_context_id='invented')
    assert 'decision_summary' in result


def test_source_change_blocks_reuse_and_all_followup_tools(compact):
    service, version, _ = compact
    initial = first(service)
    version[0] = 'v2'
    with pytest.raises(RecordChanged, match='DATA_CHANGED'):
        follow(service, initial)
    with pytest.raises(RecordChanged, match='DATA_CHANGED'):
        service.get_current_status(SCOPE, initial['decision_session']['decision_session_id'])
    assert first(service)['context_delivery']['state'] == 'SUMMARY'


def test_journal_change_resends_without_old_reference(compact):
    service, _, journal = compact
    initial = first(service)
    journal['sources'] = [{'sha256': 'journal2'}]
    journal['text'] = 'new month reference'
    updated = follow(service, initial)
    assert updated['context_id'] != initial['context_id']
    assert updated['journal_reference']['text'] == 'new month reference'


def test_max_frozen_age_is_not_extended_by_repeated_use(compact):
    service, _, _ = compact
    initial = first(service)
    session = service._sessions[initial['decision_session']['decision_session_id']]
    session.created_monotonic -= SESSION_TTL_SECONDS + 1
    with pytest.raises(DecisionSessionRequired):
        follow(service, initial)


def test_data_change_during_start_blocks():
    versions = iter(['one', 'two'])
    service = ChronosToolService(packet_loader=lambda *args: _packet(),
                                data_version_reader=lambda: next(versions))
    with pytest.raises(RecordChanged, match='DURING_PACKET_BUILD'):
        first(service)


def test_methodology_change_blocks_summary_reuse(compact, monkeypatch):
    service, _, _ = compact
    initial = first(service)
    monkeypatch.setattr(service._methodology_catalog, 'fingerprint', lambda: 'updated-source')
    with pytest.raises(RecordChanged, match='METHODOLOGY_CHANGED'):
        follow(service, initial)


def test_summary_rejects_old_untracked_full_session(compact):
    service, _, _ = compact
    old = service._start_session(SCOPE)
    with pytest.raises(RecordChanged, match='DATA_BASELINE_MISSING'):
        first(service, decision_session_id=old.session_id)


def test_no_journal_is_not_successfully_read(compact):
    service, _, journal = compact
    journal['sources'] = []
    journal['text'] = '[일지] Google Drive 미연결'
    result = first(service)
    assert not result['source_check']['journals_reselected_and_read']
    assert result['source_check']['journal_reselection_attempted']
    assert '미연결' in result['journal_reference']['text']


def test_summary_started_session_preserves_full_plan_tool(compact):
    service, _, _ = compact
    initial = first(service)
    session = service._sessions[initial['decision_session']['decision_session_id']]
    assert session.root_packet['execution']['plan'] == _packet()['execution']['plan']
    full = service.get_advisor_context(SCOPE, decision_session_id=session.session_id)
    assert full['advisor_context']['decision_packet']['execution']['plan'] == session.root_packet['execution']['plan']


@pytest.fixture
def research(tmp_path):
    body = '# 서문\n' + ('무관한 서문. ' * 1500)
    body += '\n## 위험 시나리오\n### 조건\n지표 A 악화\n### 대응\n승인 전 보류\n'
    body += '\n## 방송 학습\n' + ('비교에서 불필요. ' * 900)
    path = put(tmp_path, '2026/2026.08/2026년_8월_월간리뷰.md', body)
    catalog = ResearchCatalog(tmp_path)
    selection = catalog.query('MARKET_ANALYSIS', cadence='monthly', count=1)
    rid = selection.records[0].metadata['record_id']
    return catalog, selection, rid, path, body


def test_title_index_then_selected_section_no_unrelated_body(research):
    catalog, selection, rid, _, body = research
    index = catalog.read(selection, rid, view='sections')
    assert 'content' not in index and index['body_read'] is False
    row = next(r for r in index['sections'] if r['title'] == '위험 시나리오')
    result = catalog.read(selection, rid, view='section', section_id=row['section_id'])
    assert result['content'] == body[result['start_character']:result['end_character_exclusive']]
    assert '지표 A 악화' in result['content'] and '승인 전 보류' in result['content']
    assert '무관한 서문' not in result['content'] and '비교에서 불필요' not in result['content']
    assert result['section_complete'] and result['partial_body']
    assert result['cloud_latest_verified'] is False
    assert len(result['content']) < 100


def test_selected_section_still_rejects_changed_source(research):
    catalog, selection, rid, path, _ = research
    index = catalog.read(selection, rid, view='sections')
    path.write_text('changed', encoding='utf-8')
    with pytest.raises(RecordChanged):
        catalog.read(selection, rid, view='section', section_id=index['sections'][0]['section_id'])


def test_topic_index_is_bounded_and_empty_is_not_document_absence(research):
    catalog, selection, rid, _, _ = research
    risk = catalog.read(selection, rid, view='sections', section_topic='risk')
    assert risk['section_count'] == 3  # parent risk, condition, response
    assert risk['section_count'] < risk['document_section_count']
    assert all('방송' not in r['title'] for r in risk['sections'])
    empty = catalog.read(selection, rid, view='sections', section_topic='reflection')
    assert empty['sections'] == [] and empty['document_section_count'] > 0


def test_database_version_tracks_main_and_wal_without_reading_db(tmp_path, monkeypatch):
    from advisor.consultation_context import database_stamp
    path = tmp_path / 'synthetic.db'
    path.write_bytes(b'fake')
    monkeypatch.setattr('database.require_database_path', lambda: str(path))
    before = database_stamp()
    assert before == database_stamp()
    wal = tmp_path / 'synthetic.db-wal'
    wal.write_bytes(b'new')
    after = database_stamp()
    assert before != after
    path.unlink()
    with pytest.raises(RecordChanged, match='UNAVAILABLE'):
        database_stamp()


@pytest.mark.parametrize('kwargs', [dict(view='bad'), dict(view='section', section_id='../file'),
    dict(view='sections', part=-1), dict(view='sections', part=999), dict(section_id='s0')])
def test_invalid_section_requests_fail(research, kwargs):
    catalog, selection, rid, _, _ = research
    with pytest.raises(ValueError):
        catalog.read(selection, rid, **kwargs)


def test_nested_section_pagination_and_code_fences():
    body = 'PART 1. 위험\n```\n# NOT_A_HEADING\n```\n### 조건\n' + 'X' * 7000
    index = read_sections(body, 'sections', None, 0)
    assert len(index['sections']) == 2
    row = index['sections'][0]
    parts = [read_sections(body, 'section', row['section_id'], p) for p in range(3)]
    assert ''.join(p['content'] for p in parts) == body
    assert all(len(p['content']) <= 3000 for p in parts)
    assert parts[-1]['next_part'] is None
    assert not parts[-1]['section_complete']  # only the final fragment was read in this call


def test_preamble_excludes_following_headings():
    body = 'preamble\n# Real section\nbody\n'
    index = read_sections(body, 'sections', None, 0)
    result = read_sections(body, 'section', 's0', 0)
    assert result['content'] == 'preamble\n'
    assert index['sections'][1]['parent_titles'] == []


def test_summary_and_sections_are_exposed_without_new_tools():
    import asyncio
    from chronos_mcp.server import build_server
    server = build_server(ChronosToolService(packet_loader=lambda *args: _packet()))
    tools = asyncio.run(server.list_tools())
    context = next(t for t in tools if t.name == 'chronos_get_advisor_context')
    read = next(t for t in tools if t.name == 'chronos_read_record')
    assert context.input_schema['properties']['context_mode']['default'] == 'full'
    assert 'section_id' in read.input_schema['properties']
    assert len(tools) == 14

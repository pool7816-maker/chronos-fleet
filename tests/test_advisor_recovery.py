"""Recovery at the public error boundary; all changed sources are synthetic."""
import sqlite3

import pytest

from advisor.consultation_context import database_stamp
from chronos_mcp.methodology import DOCUMENTS, MethodologyCatalog
from chronos_mcp.runtime_guard import RuntimeSourceGuard
from chronos_mcp.server import _safe_call
from chronos_mcp.service import ChronosToolService, SESSION_TTL_SECONDS
from tests.test_advisor_context_efficiency import compact, first, follow
from tests.test_advisor_journal_refresh import sources, put
from tests.test_chronos_mcp import _packet, SCOPE


@pytest.mark.parametrize('reason', ['idle', 'absolute', 'restart'])
def test_expired_or_lost_session_recovers_without_old_ids(compact, reason):
    service, _, _ = compact
    initial = first(service)
    sid = initial['decision_session']['decision_session_id']
    if reason == 'restart':
        service._sessions.clear()
    else:
        session = service._sessions[sid]
        if reason == 'idle':
            session.last_used_monotonic -= SESSION_TTL_SECONDS + 1
        else:
            session.created_monotonic -= SESSION_TTL_SECONDS + 1
    failed = _safe_call(follow, service, initial)
    assert failed['error']['code'] == 'DECISION_SESSION_REQUIRED'
    assert '기존' in failed['error']['recovery'] and '없이' in failed['error']['recovery']
    recovered = first(service)
    assert recovered['decision_session']['decision_session_id'] != sid
    assert recovered['context_delivery']['state'] == 'SUMMARY'


def test_lost_body_recovery_then_acknowledge(compact):
    service, _, _ = compact
    initial = first(service)
    restored = first(service, decision_session_id=initial['decision_session']['decision_session_id'])
    assert restored['decision_summary'] == initial['decision_summary']
    assert restored['journal_reference'] == initial['journal_reference']
    assert follow(service, restored)['context_delivery']['state'] == 'UNCHANGED_REFERENCE'


def test_profile_change_is_not_empty_data_or_reusable_context(compact, monkeypatch):
    service, _, _ = compact
    initial = first(service)
    session = service._sessions[initial['decision_session']['decision_session_id']]
    session.profile_bound_at_packet_build = True
    session.profile_sha256 = 'before'
    monkeypatch.setattr(service._record_catalog, 'profile', lambda **kw: {'sha256':'after'})
    failed = _safe_call(follow, service, initial)
    assert failed['error']['code'] == 'RECORD_CHANGED'
    assert failed['error']['message'].startswith('PROFILE_CHANGED')
    assert '기존 세션 ID 없이' in failed['error']['recovery']
    assert 'decision_summary' not in failed


def test_real_methodology_file_update_rebinds_new_session(tmp_path, monkeypatch):
    for _, relative in DOCUMENTS:
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('# synthetic methodology\n', encoding='utf-8')
    monkeypatch.setattr('advisor.consultation_context.journal_reference', lambda *a: {'sources':[]})
    service = ChronosToolService(lambda *a: _packet(), methodology_catalog=MethodologyCatalog(tmp_path))
    initial = first(service)
    (tmp_path / DOCUMENTS[0][1]).write_text('# revised synthetic methodology\n', encoding='utf-8')
    failed = _safe_call(follow, service, initial)
    assert failed['error']['message'].startswith('METHODOLOGY_CHANGED')
    recovered = first(service)
    assert recovered['decision_session']['methodology_sha256'] != initial['decision_session']['methodology_sha256']


def test_data_change_during_journal_read_does_not_acknowledge_old_payload(compact, monkeypatch):
    service, versions, journal = compact
    initial = first(service)
    def race(*args):
        versions[0] = 'new database version'
        return journal
    monkeypatch.setattr('advisor.consultation_context.journal_reference', race)
    failed = _safe_call(follow, service, initial)
    assert failed['error']['message'].startswith('DATA_CHANGED')
    assert 'context_id' not in failed
    assert first(service)['context_delivery']['state'] == 'SUMMARY'


def test_real_new_month_and_changed_section_reach_existing_session(sources):
    service = ChronosToolService(lambda *a: _packet())
    put(sources, '2026/2026.09/2026년_9월_월간리뷰.md', '# 위험\nSEPTEMBER\n')
    old = first(service)
    path = put(sources, '2026/2026.10/2026년_10월_월간리뷰.md', '# 위험\nOCTOBER\n')
    updated = follow(service, old)
    assert updated['context_delivery']['state'] == 'SUMMARY'
    assert 'OCTOBER' in updated['journal_reference']['text']
    assert 'SEPTEMBER' not in updated['journal_reference']['text']
    path.write_text('# 위험\nREVISED_OCTOBER\n', encoding='utf-8')
    revised = follow(service, updated)
    assert revised['context_id'] != updated['context_id']
    assert 'REVISED_OCTOBER' in revised['journal_reference']['text']


def test_changed_runtime_requires_restart_not_new_session(compact, tmp_path):
    service, _, _ = compact
    module = tmp_path / 'synthetic.py'
    module.write_text('VERSION=1\n', encoding='utf-8')
    service._runtime_guard = RuntimeSourceGuard(tmp_path)
    initial = first(service)
    module.write_text('VERSION=2\n', encoding='utf-8')
    assert _safe_call(follow, service, initial)['error']['code'] == 'RUNTIME_RESTART_REQUIRED'
    assert _safe_call(first, service)['error']['code'] == 'RUNTIME_RESTART_REQUIRED'


def test_sqlite_reads_stable_but_checkpoint_conservatively_invalidates(tmp_path, monkeypatch):
    path = tmp_path / 'test.db'
    monkeypatch.setattr('database.require_database_path', lambda: str(path))
    writer = sqlite3.connect(path)
    try:
        writer.execute('PRAGMA journal_mode=WAL')
        writer.execute('CREATE TABLE test_data(value INTEGER)')
        writer.execute('INSERT INTO test_data VALUES (1)')
        writer.commit()
        before = database_stamp()
        for _ in range(3):
            reader = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)
            try:
                assert reader.execute('SELECT value FROM test_data').fetchone() == (1,)
            finally:
                reader.close()
            assert database_stamp() == before
        writer.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchall()
        assert writer.execute('SELECT value FROM test_data').fetchone() == (1,)
        assert database_stamp() != before  # storage changed, business value did not
    finally:
        writer.close()

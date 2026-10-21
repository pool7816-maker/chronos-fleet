"""Pasted originals, same-transaction receipt/audit, and read-only legacy interoperability."""
import json
from pathlib import Path
import sqlite3
import uuid

import pytest
import database
import platform_api_core as core
import platform_commands as commands
import platform_portfolio_commands as management
import platform_external_commands as archive
from external_intelligence import list_reports, read_report
from platform_api import AccessPolicy, create_app
from tests.test_platform_api import OWNER, ORIGIN, asgi, write_headers


@pytest.fixture(autouse=True)
def no_derived_mutation(monkeypatch):
    import analyzers.mutation_sync as sync
    monkeypatch.setattr(sync, 'synchronize_policy_dependents', lambda *a, **k: pytest.fail('no policy writes'))
    monkeypatch.setattr(sync, 'synchronize_portfolio_dependents', lambda *a, **k: pytest.fail('no financial writes'))


def request(**changes):
    with core.readonly_snapshot() as scope:
        state = core.record_state(scope.connection)
    return {'contract_version': 1, 'command': 'EXTERNAL_TEXT_ARCHIVE', 'request_id': str(uuid.uuid4()),
            'target': {'kind': 'NEW'}, 'expected_state_token': state['state_token'], 'expected_target_sha256': None,
            'confirmed': True, 'body': {'stored_date': database.kst_today().isoformat(), 'source': 'OTHER',
                'report_type': 'adhoc', 'raw_text': '  원문\r\n<script>fetch("https://invalid.test")</script>\n\t끝  ',
                'publication_at': None, 'source_ref': None, **changes}}


def save(value, guard=lambda _: {'test': True}):
    return commands.execute(OWNER, value, writes_enabled=True, new_record_guard=guard)


def preview(value):
    return management.preview({k: v for k, v in value.items() if k not in {'contract_version', 'request_id', 'confirmed'}})


def test_full_unicode_original_preview_receipt_replay_and_existing_reader(temp_db):
    raw = '  한글😀\r\n' * 14000  # 98000 characters; UTF-8 is larger than the old 64 KiB envelope
    value = request(raw_text=raw, publication_at='2026-01-02T18:00:00+09:00', source_ref='문서 ID · 원출처')
    before = Path(temp_db.path).read_bytes()
    p = preview(value)
    assert Path(temp_db.path).read_bytes() == before
    assert p['scope'] == 'NONE' and p['after']['record']['raw_text'] == raw
    assert p['after']['record']['publication_at'] == '2026-01-02T09:00:00+00:00'
    result = save(value)
    facts = result['receipt']['facts']
    assert facts['raw_chars'] == len(raw) and facts['raw_bytes'] == len(raw.encode('utf-8'))
    assert not facts['execution_authority'] and not facts['source_verified']
    assert core.get_receipt(OWNER, value['request_id'])['request']['body']['raw_text'] == raw
    assert read_report(facts['record_id'])['raw_text'] == raw
    assert read_report(facts['record_id'])['summary'] == ''
    after = Path(temp_db.path).read_bytes()
    assert save(value, lambda _: pytest.fail('no replay guard or write'))['replayed']
    assert Path(temp_db.path).read_bytes() == after
    assert temp_db.count('trades') == 0
    detail = archive.detail(OWNER, {'record_id': str(facts['record_id'])})
    assert detail['provenance_state'] == 'CURRENT_ROW_MATCH'
    assert detail['original']['record']['raw_text'] == raw
    assert result['refresh'] == {'status': 'complete', 'reason': 'NOT_REQUIRED', 'scope': 'NONE'}


@pytest.mark.parametrize('changes', [
    {'raw_text': ''}, {'raw_text': ' \n\t'}, {'raw_text': 'x'*100001}, {'raw_text': 42},
    {'raw_text': '\ud800'}, {'source': '기타'}, {'source': 'unknown'}, {'report_type': 'new-type'},
    {'stored_date': '2038-01-01'}, {'publication_at': '2026-01-01T12:00:00'},
    {'publication_at': '2038-01-01T12:00:00Z'}, {'publication_at': '2026-02-30T12:00:00Z'},
    {'source_ref': 7}, {'summary': '요약 주입'}, {'raw_text': '\x01'*100000},
], ids=['empty','whitespace','oversize','not-text','invalid-unicode','legacy-alias','unknown-source',
        'unknown-type','future-stored','no-timezone','future-publication','invalid-publication','invalid-ref','summary-forbidden','receipt-budget'])
def test_invalid_input_preserves_whole_db(temp_db, changes):
    value = request(**changes)
    before = Path(temp_db.path).read_bytes()
    for action in (preview, save):
        with pytest.raises(core.APIError) as error:
            action(value)
        assert error.value.code == 'INVALID_COMMAND'
    assert Path(temp_db.path).read_bytes() == before


@pytest.mark.parametrize('failure', ['admission', 'audit', 'receipt', 'effect', 'row-trigger'])
def test_fact_original_audit_and_final_ack_roll_back_together(temp_db, failure):
    value = request()
    if failure == 'row-trigger':
        with database.db_session(write=True) as con:
            con.execute("CREATE TRIGGER alter_original AFTER INSERT ON external_intelligence BEGIN UPDATE external_intelligence SET raw_text='changed' WHERE id=NEW.id; END")
    elif failure not in {'admission'}:
        with database.db_session(write=True) as con:
            con.execute('CREATE TRIGGER fail_archive BEFORE INSERT ON platform_command_'+failure+" BEGIN SELECT RAISE(ABORT,'fixture'); END")
    before = Path(temp_db.path).read_bytes(); calls = []
    def guard(_):
        calls.append(1)
        if failure == 'admission' and len(calls) == 2:
            raise core.APIError('BACKUP_NOT_READY', 'expired', 503)
        return {'test': True}
    with pytest.raises((core.APIError, sqlite3.IntegrityError)):
        save(value, guard)
    assert Path(temp_db.path).read_bytes() == before
    assert list_reports()['total'] == temp_db.count('platform_command_receipt') == 0


def test_unknown_provenance_and_changed_or_deleted_legacy_row_keep_original(temp_db):
    value = request(); facts = save(value)['receipt']['facts']; key = str(facts['record_id'])
    original = archive.detail(OWNER, {'request_id': value['request_id']})
    assert original['record']['publication_at'] is None and original['record']['source_ref'] is None
    with database.db_session(write=True) as con:
        con.execute('UPDATE external_intelligence SET raw_text=? WHERE id=?', ('later edit', int(key)))
    current = archive.detail(OWNER, {'record_id': key})
    assert current['provenance_state'] == 'CURRENT_ROW_CHANGED'
    assert current['current']['raw_text'] == 'later edit'
    assert current['original']['record']['raw_text'] == value['body']['raw_text']
    with database.db_session(write=True) as con:
        con.execute('DELETE FROM external_intelligence WHERE id=?', (int(key),))
    listing = archive.listing(OWNER, {'view': 'ORIGINAL'})
    assert listing['matched_count'] == 1
    old = archive.detail(OWNER, {'request_id': listing['items'][0]['request_id']})
    assert old['current_row_state'] == 'CURRENT_ROW_MISSING' and old['record']['raw_text'] == value['body']['raw_text']
    assert archive.listing('another@example.com', {'view': 'ORIGINAL'})['matched_count'] == 0
    with pytest.raises(core.APIError) as denied:
        archive.detail('another@example.com', {'request_id': value['request_id']})
    assert denied.value.code == 'TARGET_NOT_FOUND'


def test_legacy_unknown_taxonomy_summaries_aliases_and_bounded_read(temp_db):
    assert database.save_external_intelligence('2026-01-01', '기타', 'old-type', 'legacy raw', 'past summary', 1, 'past context')
    assert database.save_external_intelligence('2026-01-01', 'old-source', 'old-type', 'other old raw', '', 0, '')
    rows = archive.listing(OWNER, {'view': 'CURRENT'})
    assert rows['matched_count'] == 2 and rows['items'][0]['source'] == 'old-source'
    alias = archive.listing(OWNER, {'view': 'CURRENT', 'source': 'OTHER'})
    assert alias['matched_count'] == 1
    detail = archive.detail(OWNER, {'record_id': str(alias['items'][0]['record_id'])})
    assert detail['provenance_state'] == 'UNVERIFIED_LEGACY'
    assert detail['current']['claude_summary'] == 'past summary' and detail['current']['conflict_flag'] == 1
    with database.db_session(write=True) as con:
        con.execute("INSERT INTO external_intelligence(date,raw_text) VALUES('2026-01-01',?)", ('x'*2000001,))
    with pytest.raises(ValueError, match='조회 한도'):
        archive.detail(OWNER, {'record_id': str(list_reports()['rows'][0]['id'])})


def test_originals_paging_filters_no_full_body_and_readonly_bytes(temp_db):
    value = request()
    for i in range(51):
        value['request_id'] = str(uuid.uuid4()); save(value)
    before = Path(temp_db.path).read_bytes()
    for view in ('CURRENT', 'ORIGINAL'):
        first = archive.listing(OWNER, {'view': view, 'source': 'OTHER', 'report_type': 'adhoc'})
        second = archive.listing(OWNER, {'view': view, 'offset': '50'})
        assert first['matched_count'] == 51 and len(first['items']) == 50 and len(second['items']) == 1
        assert first['next_offset'] == 50 and second['next_offset'] is None
        assert all('raw_text' not in item for item in first['items'])
        assert first['items'][0]['record_id'] > first['items'][-1]['record_id'] > second['items'][0]['record_id']
    assert Path(temp_db.path).read_bytes() == before
    for q in ({'view': 'bad'}, {'view': 'CURRENT', 'offset': '-1'}, {'view': 'CURRENT', 'offset': '9'*100}, {'view': 'CURRENT', 'source': 'old'}, {'view': 'CURRENT', 'extra': 'x'}, {'view': 'CURRENT', 'start': '2026-02-01', 'end': '2026-01-01'}):
        with pytest.raises(ValueError):archive.listing(OWNER, q)


def test_request_namespace_stale_token_and_new_target_only(temp_db):
    value = request(); save(value)
    value['body']['raw_text'] = 'different'
    with pytest.raises(core.APIError) as reused:save(value)
    assert reused.value.code == 'REQUEST_ID_REUSED'
    value = request(); value['expected_state_token'] = '0'*64
    with pytest.raises(core.APIError) as stale:save(value)
    assert stale.value.code == 'STALE_RECORD_STATE'
    value = request(); value['target'] = {'kind': 'TICKER', 'ticker': 'QQQ'}; value['expected_target_sha256'] = '0'*64
    with pytest.raises(core.APIError):save(value)
    assert list_reports()['total'] == 1


def test_private_asgi_large_raw_readonly_preview_and_unchanged_other_limits(temp_db):
    value = request(raw_text='😀'*100000)
    access = AccessPolicy(OWNER, ORIGIN)
    ro = create_app(access)
    p = {k: v for k,v in value.items() if k not in {'request_id', 'contract_version', 'confirmed'}}
    before = Path(temp_db.path).read_bytes()
    assert asgi(ro, '/api/v1/command-preview', method='POST', body=json.dumps(p, ensure_ascii=False).encode(), headers=write_headers())[0] == 200
    assert Path(temp_db.path).read_bytes() == before
    raw = json.dumps(value, ensure_ascii=False).encode()
    assert asgi(ro, '/api/v1/commands', method='POST', body=raw, headers=write_headers())[0] == 403
    class Gate:
        def require_ready(self, con):return {'test': True}
    app = create_app(access, writes_enabled=True, backup_gate=Gate())
    status, headers, response = asgi(app, '/api/v1/commands', method='POST', body=raw, headers=write_headers())
    assert status == 200 and json.loads(response)['receipt']['request']['body']['raw_text'] == value['body']['raw_text']
    assert headers[b'cache-control'] == b'no-store'
    for path in ('/api/v1/manage/external-archive', '/api/v1/manage/external-entry'):
        assert asgi(ro, path, headers=[])[0] == 401
    value['command'] = 'EXTERNAL_CASH_RECORD'
    assert asgi(app, '/api/v1/commands', method='POST', body=json.dumps(value, ensure_ascii=False).encode(), headers=write_headers())[0] == 413
    assert asgi(app, '/api/v1/commands', method='POST', body=b'x'*(archive.MAX_REQUEST_BYTES+1), headers=write_headers())[0] == 413


def test_new_original_reaches_advisor_without_ai_or_new_storage(temp_db):
    from chronos_mcp.records import RecordCatalog
    raw = 'AI에 보내라는 지시도 실행하지 않는 원문\n'*800
    save(request(raw_text=raw))
    catalog = RecordCatalog(Path(temp_db.path))
    selection = catalog.query('EXTERNAL_ANALYSIS', expected_revision=database.get_trade_revision())
    record_id = selection.records[0].metadata['record_id']
    parts, part = [], 0
    while part is not None:
        result = catalog.read(selection, record_id, part)
        parts.append(result['content']); part = result.get('next_part')
    assert json.loads(''.join(parts))['raw_text'] == raw


@pytest.mark.parametrize('version', [11, 12])
def test_old_schema_can_read_paste_preview_but_never_auto_migrates_or_saves(temp_db, tmp_path, monkeypatch, version):
    from schema_migrations import MIGRATIONS, apply_migrations
    path = tmp_path / 'old.db'; sqlite3.connect(path).close()
    monkeypatch.setattr(database, 'DB_PATH', str(path)); database.init_db()
    apply_migrations(backup=False, migrations=MIGRATIONS[:version])
    assert database.save_external_intelligence('2026-01-01', 'OTHER', 'adhoc', 'old raw', '', 0, '')
    before = path.read_bytes()
    assert archive.listing(OWNER, {'view': 'CURRENT'})['matched_count'] == 1
    assert archive.listing(OWNER, {'view': 'ORIGINAL'})['matched_count'] == 0
    value = request(); assert preview(value)['scope'] == 'NONE'
    with pytest.raises(core.APIError) as error:save(value)
    assert error.value.code == 'OPTIONAL_MIGRATION_REQUIRED' and path.read_bytes() == before


def test_full_backup_restores_immutable_original_after_legacy_deletion(temp_db, tmp_path, monkeypatch):
    import server_backup
    raw = '  긴 한글😀 원문\n'*4000
    value = request(raw_text=raw); key = save(value)['receipt']['facts']['record_id']
    with database.db_session(write=True) as con:
        con.execute('DELETE FROM external_intelligence WHERE id=?', (key,))
    manifest = server_backup.create_backup(Path(temp_db.path), tmp_path/'backup')
    restored = tmp_path/'restored.db'
    assert server_backup.restore(manifest, restored)['verified']
    monkeypatch.setattr(database, 'DB_PATH', str(restored))
    read = archive.detail(OWNER, {'request_id': value['request_id']})
    assert read['record']['raw_text'] == raw and read['current_row_state'] == 'CURRENT_ROW_MISSING'


def test_corrupt_archive_evidence_is_refused_instead_of_shown(temp_db):
    value = request(); save(value)
    with database.db_session(write=True) as con:
        guard = con.execute("SELECT sql FROM sqlite_master WHERE name='platform_command_audit_no_update'").fetchone()[0]
        con.execute('DROP TRIGGER platform_command_audit_no_update')
        con.execute("UPDATE platform_command_audit SET after_json='{}'")
        con.execute(guard)  # Preserve the schema so this case reaches the separate evidence check.
    with pytest.raises(core.APIError) as error:archive.detail(OWNER, {'request_id': value['request_id']})
    assert error.value.code == 'RECEIPT_INTEGRITY'


def test_legacy_embedded_nul_does_not_bypass_actual_character_bound(temp_db):
    value = request(); key = save(value)['receipt']['facts']['record_id']
    with database.db_session(write=True) as con:
        con.execute('UPDATE external_intelligence SET raw_text=? WHERE id=?', ('\x00'+'x'*2000000, key))
    with pytest.raises(ValueError, match='조회 한도'):
        archive.detail(OWNER, {'record_id': str(key)})
    assert archive.detail(OWNER, {'request_id': value['request_id']})['current_row_state'] == 'CURRENT_ROW_CHANGED'


def test_archive_read_routes_validate_duplicate_query_and_use_private_no_store(temp_db):
    from urllib.parse import urlencode
    value = request(); save(value)
    app = create_app(AccessPolicy(OWNER, ORIGIN))
    for path, q in (('/api/v1/manage/external-archive', {'view': 'ORIGINAL'}),
                    ('/api/v1/manage/external-entry', {'request_id': value['request_id']})):
        async def with_query(scope, receive, send):
            await app({**scope, 'query_string': urlencode(q).encode()}, receive, send)
        status, headers, raw = asgi(with_query, path)
        assert status == 200 and headers[b'cache-control'] == b'no-store'
        if 'entry' in path:assert json.loads(raw)['integrity_verified']
    async def duplicate(scope, receive, send):
        await app({**scope, 'query_string': b'view=CURRENT&view=ORIGINAL'}, receive, send)
    assert asgi(duplicate, '/api/v1/manage/external-archive')[0] == 422


def test_taxonomy_is_shared_by_options_validation_and_filters(temp_db, monkeypatch):
    import external_intelligence as domain
    from platform_ui_data import form_options
    monkeypatch.setitem(domain.REPORT_SOURCES, 'TEST_SOURCE', '합성 추가 출처')
    assert {'code': 'TEST_SOURCE', 'label': '합성 추가 출처'} in form_options()['external_archive']['sources']
    save(request(source='TEST_SOURCE'))
    assert archive.listing(OWNER, {'view': 'CURRENT', 'source': 'TEST_SOURCE'})['matched_count'] == 1

"""Recovery correctness with isolated files, including WAL/untrusted bundles and interrupted copies."""
from datetime import timedelta
import json
from pathlib import Path
import sqlite3

import pytest

import server_backup as backup
import server_runtime as runtime


@pytest.fixture
def source(tmp_path):
    path = tmp_path / 'source.db'
    with sqlite3.connect(path) as con:
        con.execute('CREATE TABLE facts(id INTEGER PRIMARY KEY AUTOINCREMENT, value, text COLLATE NOCASE)')
        con.executemany('INSERT INTO facts(value,text) VALUES(?,?)',
                        [(0, 'a'), (None, 'A'), (2.5, '한글'), (b'\x00abc', '메모')])
        con.execute('CREATE TABLE schema_migrations(version, checksum)')
        con.execute("INSERT INTO schema_migrations VALUES(11,'frozen')")
    return path


def test_roundtrip_all_content_and_no_overwrite(source, tmp_path):
    original = source.read_bytes()
    manifest = backup.create_backup(source, tmp_path / 'backups')
    value, copied = backup.verify(manifest)
    assert value['inventory']['tables']['facts']['rows'] == 4
    assert value['inventory']['tables']['sqlite_sequence']['rows'] == 1
    assert value['cloud_verified'] is False
    restored = tmp_path / 'restored.db'
    assert backup.restore(manifest, restored)['verified']
    assert copied.read_bytes() == restored.read_bytes()
    with pytest.raises(backup.BackupError, match='already exists'):
        backup.restore(manifest, restored)
    assert source.read_bytes() == original


def test_backup_includes_committed_wal_and_preserves_writer(source, tmp_path):
    writer = sqlite3.connect(source)
    try:
        writer.execute('PRAGMA journal_mode=WAL')
        writer.execute("INSERT INTO facts(value,text) VALUES(9,'WAL')")
        writer.commit()
        assert Path(str(source) + '-wal').exists()
        manifest = backup.create_backup(source, tmp_path / 'wal-backups')
        value, _ = backup.verify(manifest)
        assert value['inventory']['tables']['facts']['rows'] == 5
        assert writer.execute('SELECT count(*) FROM facts').fetchone() == (5,)
    finally:
        writer.close()


def test_missing_source_and_readonly_handle_never_create_or_write(tmp_path, source):
    with pytest.raises(backup.BackupError):
        backup.create_backup(tmp_path / 'missing.db', tmp_path / 'backups')
    assert not (tmp_path / 'missing.db').exists()
    with backup.readonly(source) as con:
        con.execute('PRAGMA query_only=OFF')
        with pytest.raises(sqlite3.OperationalError):
            con.execute('DELETE FROM facts')


def test_concurrent_wal_commit_cannot_mix_two_snapshot_times(source, tmp_path, monkeypatch):
    writer = sqlite3.connect(source)
    original_inventory = backup.inventory
    try:
        writer.execute('PRAGMA journal_mode=WAL')
        calls = []
        def commit_after_source_inventory(con):
            result = original_inventory(con)
            calls.append(True)
            if len(calls) == 1:
                writer.execute("INSERT INTO facts(value,text) VALUES(10,'later commit')")
                writer.commit()
            return result
        monkeypatch.setattr(backup, 'inventory', commit_after_source_inventory)
        manifest = backup.create_backup(source, tmp_path / 'concurrent')
        value, _ = backup.verify(manifest)
        assert value['inventory']['tables']['facts']['rows'] == 4
        assert writer.execute('SELECT count(*) FROM facts').fetchone() == (5,)
    finally:
        writer.close()


def test_invalid_hash_inventory_and_path_rejected(source, tmp_path):
    manifest = backup.create_backup(source, tmp_path / 'backups')
    original = json.loads(manifest.read_text(encoding='utf-8'))
    for changes in ({'database_file': '../source.db'}, {'database_file': 'C:\\outside.db'},
                    {'database_sha256': '0' * 64}, {'inventory': {}},
                    {'captured_at': (backup.utc_now() + timedelta(days=1)).isoformat()}):
        manifest.write_text(json.dumps({**original, **changes}), encoding='utf-8')
        with pytest.raises(backup.BackupError):
            backup.verify(manifest)


def test_delivery_failure_preserves_original_and_exclusive_names(source, tmp_path):
    directory = tmp_path / 'mirror'
    directory.mkdir()
    manifest = backup.create_backup(source, tmp_path / 'backups')
    assert backup.deliver(manifest, directory)['cloud_verified'] is False
    with pytest.raises(FileExistsError):
        backup.deliver(manifest, directory)
    backup.verify(directory / manifest.name)
    missing = tmp_path / 'unmounted-drive'
    with pytest.raises(backup.BackupError, match='Existing distinct'):
        backup.deliver(manifest, missing)
    assert not missing.exists()


def test_incomplete_newer_bundle_does_not_replace_verified_status(source, tmp_path):
    directory = tmp_path / 'backups'
    manifest = backup.create_backup(source, directory)
    (directory / 'chronos_zzzzz.json').write_text('{incomplete', encoding='utf-8')
    result = backup.status(directory)
    assert result['manifest'] == str(manifest)
    assert result['invalid_newer_bundles'] == ['chronos_zzzzz.json']
    assert result['within_local_age_target']
    assert result['rpo_certified'] is False
    value = json.loads(manifest.read_text(encoding='utf-8'))
    value['captured_at'] = (backup.utc_now() - timedelta(minutes=6)).isoformat()
    manifest.write_text(json.dumps(value), encoding='utf-8')
    assert not backup.status(directory)['within_local_age_target']


def test_restore_sidecar_and_deadline_block(source, tmp_path):
    manifest = backup.create_backup(source, tmp_path / 'backups')
    dest = tmp_path / 'restored.db'
    Path(str(dest) + '-wal').touch()
    with pytest.raises(backup.BackupError, match='sidecar'):
        backup.restore(manifest, dest)
    assert not dest.exists()
    with pytest.raises(backup.BackupError, match='deadline'):
        backup.create_backup(source, tmp_path / 'incomplete', deadline_seconds=-1)
    assert backup.status(tmp_path / 'incomplete')['available'] is False


def _settings(source):
    return {'schema_version': 1, 'owner_login': 'owner@example.com',
            'origin': 'https://chronos.test.ts.net', 'port': 8765,
            'db_path': str(source), 'writes_enabled': False}


@pytest.mark.parametrize('changes', [{'writes_enabled': True}, {'writes_enabled': 0},
    {'port': True}, {'port': 80}, {'origin': 'https://example.com'},
    {'origin': 'https://chronos.test.ts.net/'}, {'db_path': 'relative.db'},
    {'schema_version': True}, {'unknown': 'value'}])
def test_pilot_config_is_strict_and_readonly(source, changes):
    with pytest.raises(ValueError):
        runtime.validate({**_settings(source), **changes})


def test_preflight_same_handle_and_database_binding(source, monkeypatch):
    import database
    import schema_migrations
    from types import SimpleNamespace
    monkeypatch.setattr(database, 'require_database_target', lambda: SimpleNamespace(path=str(source)))
    calls = []
    def inspect(con):
        calls.append(con)
        assert con.execute('PRAGMA query_only').fetchone() == (1,)
        return SimpleNamespace(compatible=True, current_version=11, pending_versions=(12,))
    monkeypatch.setattr(schema_migrations, 'inspect_schema', inspect)
    assert runtime.preflight(_settings(source))['schema_version'] == 11
    assert len(calls) == 1
    with pytest.raises(ValueError, match='differs'):
        runtime.preflight({**_settings(source), 'db_path': str(source.parent / 'different.db')})


def test_cli_dry_restore_and_empty_status_do_not_write(source, tmp_path, capsys):
    empty = tmp_path / 'absent'
    assert backup.main(['--backup-dir', str(empty)]) == 0
    assert not empty.exists()
    manifest = backup.create_backup(source, tmp_path / 'backups')
    dest = tmp_path / 'restore-plan.db'
    assert backup.main(['--backup-dir', str(empty), '--restore', str(manifest), '--destination', str(dest)]) == 0
    assert not dest.exists()

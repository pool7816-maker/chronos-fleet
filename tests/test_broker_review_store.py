"""Disposable store boundaries only; no installed keys, data or broker calls."""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

import pytest

import broker_review_store as store
from tests.test_broker_review import fixtures


@pytest.fixture
def environment(tmp_path, monkeypatch):
    output, index = tmp_path / 'probes', tmp_path / 'index'
    output.mkdir()
    monkeypatch.setattr(store, 'OUTPUT_ROOT', output)
    monkeypatch.setattr(store, 'INDEX_ROOT', index)
    monkeypatch.setattr(store, '_acl', lambda *a, **k: None)
    monkeypatch.setattr(store, '_secure_new', lambda *a, **k: None)
    return output, index


def write(path, value):
    path.write_text(json.dumps(value, allow_nan=False), encoding='utf-8')


def prepared(environment, name='run_one', *, status='READS_OBSERVED'):
    output, index = environment
    folder = output / name
    attempt = store.begin_attempt(folder)
    folder.mkdir()
    meritz, toss, ledger = fixtures()
    write(folder / 'meritz_snapshot.json', meritz)
    write(folder / 'toss_t01_snapshot.json', toss[0])
    store.finish_attempt(attempt, {'status': status})
    return folder, attempt, ledger


def blocked_ledger():
    raise AssertionError('Ledger must not be read before source validation')


def test_explicit_attempt_seals_with_external_pin_and_loads_only_injected_ledger(environment):
    folder, attempt, ledger = prepared(environment)
    _, index = environment
    started = json.loads((index / (attempt['attempt_id'] + '_started.json')).read_text())
    finished = json.loads((index / (attempt['attempt_id'] + '_finished.json')).read_text())
    assert started['state'] == 'RUNNING' and started['manifest_sha256'] is None
    assert finished['state'] == 'FINISHED'
    assert finished['manifest_sha256'] == hashlib.sha256((folder / 'review_manifest.json').read_bytes()).hexdigest()
    calls = []
    def ledger_loader():
        calls.append(True)
        return ledger
    result = store.load_latest_review(ledger_loader=ledger_loader)
    assert calls == [True]
    assert result['contract'] == 'chronos.broker_review.v1'
    assert result['source_sha256'] == [finished['manifest_sha256']]
    assert not result['financial_import_allowed'] and not result['db_writes']


def test_import_has_no_file_database_or_network_work(environment, monkeypatch):
    import builtins
    import socket
    import sqlite3
    source = Path(store.__file__).read_text(encoding='utf-8')
    def denied(*args, **kwargs):
        raise AssertionError('implicit I/O')
    with monkeypatch.context() as local:
        local.setattr(builtins, 'open', denied)
        local.setattr(socket, 'create_connection', denied)
        local.setattr(sqlite3, 'connect', denied)
        exec(compile(source, '<synthetic-store-import>', 'exec'), {'__name__': 'synthetic_store'})
    assert not environment[1].exists()


def test_begin_records_running_without_creating_worker_output(environment):
    folder = environment[0] / 'not_yet_started'
    store.begin_attempt(folder)
    assert not folder.exists()
    with pytest.raises(store.ReviewStoreError, match='IN_PROGRESS'):
        store.load_latest_review(ledger_loader=blocked_ledger)


def test_equivalent_utc_text_does_not_break_ambiguous_latest_detection(environment):
    _, first, _ = prepared(environment)
    _, second, _ = prepared(environment, name='run_two')
    index = environment[1]
    equivalent = first['started_at'].replace('+00:00', 'Z')
    for suffix in ('started', 'finished'):
        path = index / (second['attempt_id'] + '_' + suffix + '.json')
        value = json.loads(path.read_text())
        value['started_at'] = equivalent
        write(path, value)
    with pytest.raises(store.ReviewStoreError, match='AMBIGUOUS'):
        store._latest()


@pytest.mark.parametrize('new_state', ['RUNNING', 'FAILED'])
def test_new_failed_or_running_attempt_never_falls_back_to_old_success(environment, new_state):
    prepared(environment)
    newer = store.begin_attempt(environment[0] / 'run_two')
    if new_state == 'FAILED':
        store.finish_attempt(newer, {'status': 'FAILED'})
    expected = 'LATEST_FAILED' if new_state == 'FAILED' else 'IN_PROGRESS'
    with pytest.raises(store.ReviewStoreError, match=expected):
        store.load_latest_review(ledger_loader=blocked_ledger)


def test_partial_attempt_is_visible_without_financial_import_authority(environment):
    _, _, ledger = prepared(environment, status='PARTIAL')
    assert store._latest()['state'] == 'PARTIAL'
    result = store.load_latest_review(ledger_loader=lambda: ledger)
    assert result['financial_import_allowed'] is False


@pytest.mark.parametrize('target', ['meritz_snapshot.json', 'review_manifest.json'])
def test_source_or_manifest_tampering_is_detected_before_ledger_read(environment, target):
    folder, _, _ = prepared(environment)
    path = folder / target
    raw = path.read_bytes()
    # Same byte count forces a digest check, rather than merely a size check.
    path.write_bytes(b' ' + raw[1:])
    with pytest.raises(store.ReviewStoreError, match='HASH_CHANGED'):
        store.load_latest_review(ledger_loader=blocked_ledger)


@pytest.mark.parametrize('payload', ['{"duplicate":1,"duplicate":2}', '{"value":NaN}', '{"value":Infinity}', '{"value":-Infinity}'])
def test_noncanonical_json_stays_unfinished_and_does_not_overwrite_evidence(environment, payload):
    folder = environment[0] / 'invalid_json'
    attempt = store.begin_attempt(folder)
    folder.mkdir()
    path = folder / 'payload.json'
    path.write_text(payload, encoding='utf-8')
    with pytest.raises(store.ReviewStoreError):
        store.finish_attempt(attempt, {'status': 'READS_OBSERVED'})
    assert path.read_text(encoding='utf-8') == payload
    assert not (folder / 'review_manifest.json').exists()
    with pytest.raises(store.ReviewStoreError, match='IN_PROGRESS'):
        store.load_latest_review(ledger_loader=blocked_ledger)


def test_output_path_cannot_escape_root_or_replace_existing_directory(environment):
    output, index = environment
    existing = output / 'existing'
    existing.mkdir()
    marker = existing / 'marker.json'
    marker.write_text('{"preserve":true}', encoding='utf-8')
    with pytest.raises(store.ReviewStoreError, match='OUTPUT_EXISTS'):
        store.begin_attempt(existing)
    assert marker.read_text(encoding='utf-8') == '{"preserve":true}'
    assert not index.exists()
    with pytest.raises(store.ReviewStoreError):
        store.begin_attempt(output / '..' / 'outside')
    assert not index.exists()


def test_manifest_path_traversal_is_rejected_even_with_a_matching_external_digest(environment):
    folder, attempt, _ = prepared(environment)
    _, index = environment
    manifest_path = folder / 'review_manifest.json'
    manifest = json.loads(manifest_path.read_text())
    manifest['files']['../outside.json'] = {'bytes': 2, 'sha256': hashlib.sha256(b'{}').hexdigest()}
    write(manifest_path, manifest)
    pin_path = index / (attempt['attempt_id'] + '_finished.json')
    pin = json.loads(pin_path.read_text())
    pin['manifest_sha256'] = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    write(pin_path, pin)
    with pytest.raises(store.ReviewStoreError):
        store.load_latest_review(ledger_loader=blocked_ledger)


def test_output_folder_pin_cannot_redirect_to_a_different_parent(environment):
    _, attempt, _ = prepared(environment)
    for suffix in ('started', 'finished'):
        path = environment[1] / (attempt['attempt_id'] + '_' + suffix + '.json')
        pin = json.loads(path.read_text())
        pin['source_folder'] = '../outside'
        write(path, pin)
    with pytest.raises(store.ReviewStoreError):
        store.load_latest_review(ledger_loader=blocked_ledger)


def test_read_and_seal_budgets_are_enforced_without_ledger_access(environment, monkeypatch):
    folder, _, _ = prepared(environment)
    with pytest.raises(store.ReviewStoreError, match='SIZE'):
        store._read(folder / 'meritz_snapshot.json', limit=8)
    monkeypatch.setattr(store, 'MAX_TOTAL', 8)
    with pytest.raises(store.ReviewStoreError, match='SIZE'):
        store.load_latest_review(ledger_loader=blocked_ledger)
    fresh = environment[0] / 'too_many'
    attempt = store.begin_attempt(fresh)
    fresh.mkdir()
    write(fresh / 'one.json', {})
    write(fresh / 'two.json', {})
    monkeypatch.setattr(store, 'MAX_FILES', 1)
    with pytest.raises(store.ReviewStoreError, match='SIZE'):
        store.finish_attempt(attempt, {'status': 'READS_OBSERVED'})
    assert (fresh / 'one.json').exists() and (fresh / 'two.json').exists()


def test_repeated_finish_preserves_original_manifest_and_final_pin(environment):
    folder, attempt, _ = prepared(environment)
    pin = environment[1] / (attempt['attempt_id'] + '_finished.json')
    original = (folder / 'review_manifest.json').read_bytes(), pin.read_bytes()
    with pytest.raises(store.ReviewStoreError):
        store.finish_attempt(attempt, {'status': 'READS_OBSERVED'})
    assert original == ((folder / 'review_manifest.json').read_bytes(), pin.read_bytes())


def test_duplicate_index_fields_and_future_index_are_rejected(environment):
    attempt = store.begin_attempt(environment[0] / 'run_one')
    path = environment[1] / (attempt['attempt_id'] + '_started.json')
    path.write_text('{"contract":1,"contract":"PRIVATE_SENTINEL"}', encoding='utf-8')
    with pytest.raises(store.ReviewStoreError) as exc:
        store._latest()
    assert 'PRIVATE_SENTINEL' not in str(exc.value)
    future = {**attempt, 'started_at': '2999-01-01T00:00:00+00:00'}
    write(path, future)
    with pytest.raises(store.ReviewStoreError):
        store._latest()


@pytest.mark.parametrize('result', [{}, {'status':'UNRECOGNIZED'}])
def test_unknown_result_cannot_be_promoted_to_finished(environment, result):
    attempt = store.begin_attempt(environment[0] / 'unknown_result')
    with pytest.raises(store.ReviewStoreError):
        store.finish_attempt(attempt, result)


def test_a_finished_record_cannot_retain_running_state(environment):
    _, attempt, _ = prepared(environment)
    path = environment[1] / (attempt['attempt_id'] + '_finished.json')
    pin = json.loads(path.read_text())
    pin['state'] = 'RUNNING'
    write(path, pin)
    with pytest.raises(store.ReviewStoreError):
        store._latest()


def test_native_acl_rejects_local_service_full_control_on_synthetic_file(tmp_path):
    security = pytest.importorskip('win32security')
    folder = tmp_path / 'native_acl_only'
    folder.mkdir()
    store._secure_new(folder, directory=True)
    child = folder / 'synthetic.json'
    child.write_text('{}', encoding='utf-8')
    store._acl(child, inherited=True)
    dacl = security.ACL()
    for sid in ('S-1-5-32-544', 'S-1-5-18', 'S-1-5-19'):
        dacl.AddAccessAllowedAceEx(security.ACL_REVISION, 0, 0x1F01FF, security.ConvertStringSidToSid(sid))
    security.SetNamedSecurityInfo(str(child), security.SE_FILE_OBJECT,
        security.DACL_SECURITY_INFORMATION | security.PROTECTED_DACL_SECURITY_INFORMATION, None, None, dacl, None)
    with pytest.raises(store.ReviewStoreError, match='PRIVATE_ACL'):
        store._acl(child, inherited=True)

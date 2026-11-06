import hashlib
import json

import pytest

import aaii_candidate as cli
import broker_review_store as store
from collectors.aaii import AAIIError, parse_candidate
from tests.test_aaii_xls import prepare, RAW, STAMP
from tests.test_broker_review import fixtures


def test_native_route_and_persisted_artifact_reparse_keep_original_binding(tmp_path, monkeypatch):
    prepare(monkeypatch)
    candidate = parse_candidate(RAW, schema='NATIVE_XLS_REPORTED_V1', scale='fraction', retrieved_at=STAMP)
    target = tmp_path / 'native_artifact'
    manifest = cli.store_candidate(RAW, candidate, target, acquisition='LOCAL_CALLER_DECLARED', acl_check=lambda _: None)
    verified = cli.verify_artifact(target, expected_manifest_sha256=manifest['manifest_sha256'])
    assert verified == candidate and (target / 'source.bin').read_bytes() == RAW
    assert verified['raw_sha256'] == hashlib.sha256(RAW).hexdigest()
    assert verified['native_quality']['manual_form_removal_allowed'] is False
    assert verified['selected']['observation_date'] is None


def test_native_scale_is_not_guessed_and_cli_uses_explicit_schema(tmp_path, monkeypatch, capsys):
    prepare(monkeypatch)
    with pytest.raises(AAIIError, match='NATIVE_FRACTION_SCHEMA_REQUIRED'):
        parse_candidate(RAW, schema='NATIVE_XLS_REPORTED_V1', scale='percent', retrieved_at=STAMP)
    source = tmp_path / 'native.xls'
    source.write_bytes(RAW)
    assert cli.main(['--source-file', str(source), '--expected-source-sha256', hashlib.sha256(RAW).hexdigest(),
        '--retrieved-at', STAMP, '--schema', 'NATIVE_XLS_REPORTED_V1', '--scale', 'fraction']) == 0
    output = json.loads(capsys.readouterr().out)
    assert output['candidate_only'] and not output['activated'] and not output['network_executed']


def test_candidate_reader_checks_sources_before_reading_any_ledger(monkeypatch):
    def invalid():
        raise store.ReviewStoreError('BROKER_REVIEW_HASH_CHANGED')
    monkeypatch.setattr(store, '_read_latest_sources', invalid)
    def ledger():
        raise AssertionError('ledger read before trusted source')
    with pytest.raises(store.ReviewStoreError, match='HASH_CHANGED'):
        store.load_latest_trade_candidates(ledger_loader=ledger)


def test_candidate_reader_passes_explicit_symbol_mapping_and_fee_scope(monkeypatch):
    import broker_trade_candidates as candidates
    meritz, _, _ = fixtures()
    for page in meritz['resources']['holdings']['raw_pages']:
        page['raw_body_utf8'] = json.dumps(page['data'])
        page['source_sha256'] = hashlib.sha256(page['raw_body_utf8'].encode()).hexdigest()
    history = {'synthetic': True}
    pin = {'manifest_sha256': 'a' * 64}
    monkeypatch.setattr(store, '_read_latest_sources', lambda: (pin, {'meritz_snapshot.json': meritz,
        'meritz_history.json': history}))
    calls = []
    ledger = {'rows': [], 'observed_at': STAMP}
    fee = {'kind': 'USER_DECLARED_FEE_FREE', 'confirmed_at': STAMP, 'from_date': '2026-11-01', 'to_date': '2026-11-06'}
    def build(source, existing, **kwargs):
        calls.append((source, existing, kwargs))
        return {'contract': candidates.CONTRACT, 'financial_import_allowed': False}
    monkeypatch.setattr(candidates, 'build_candidates', build)
    result = store.load_latest_trade_candidates(ledger_loader=lambda: ledger, fee_confirmation=fee)
    assert not result['financial_import_allowed'] and len(calls) == 1
    assert calls[0][:2] == (history, ledger)
    assert calls[0][2]['symbols'] == {'QLD.P': 'QLD'}
    assert calls[0][2]['source_manifest_sha256'] == 'a' * 64
    assert calls[0][2]['fee_confirmation'] == fee


def test_derived_symbol_mapping_must_match_original_response_before_ledger_read(monkeypatch):
    meritz, _, _ = fixtures()
    page = meritz['resources']['holdings']['raw_pages'][0]
    page['raw_body_utf8'] = json.dumps(page['data'])
    page['source_sha256'] = hashlib.sha256(page['raw_body_utf8'].encode()).hexdigest()
    page['data']['data'][0]['ovrs_stck_symb_iscd'] = 'FORGED'
    monkeypatch.setattr(store, '_read_latest_sources', lambda: ({'manifest_sha256': 'a' * 64},
        {'meritz_snapshot.json': meritz, 'meritz_history.json': {}}))
    def ledger():
        raise AssertionError('unbound mapping must not reach ledger')
    with pytest.raises(store.ReviewStoreError, match='MAPPING_UNBOUND'):
        store.load_latest_trade_candidates(ledger_loader=ledger)


def test_complete_mapping_cannot_hide_incomplete_traversal():
    meritz, _, _ = fixtures()
    page = meritz['resources']['holdings']['raw_pages'][0]
    page['data']['tr_cont'] = '1'
    page['data']['rsp_cd'] = '5762'
    page['data']['tr_cont_key'] = 'unfinished'
    page['raw_body_utf8'] = json.dumps(page['data'])
    page['source_sha256'] = hashlib.sha256(page['raw_body_utf8'].encode()).hexdigest()
    with pytest.raises(store.ReviewStoreError, match='MAPPING_UNBOUND'):
        store._bound_symbols(meritz)

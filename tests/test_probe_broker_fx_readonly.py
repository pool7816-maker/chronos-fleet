from datetime import date
import hashlib
import json

import pytest

import probe_broker_fx_readonly as probe
from broker_readonly_transport import BrokerReadError, ReadOnlySession
from probe_broker_readonly import OUTPUT_ROOT


def test_plan_and_invalid_windows_do_not_load_keys_or_write(monkeypatch, capsys):
    monkeypatch.setattr(probe, 'run_probe', lambda *args, **kwargs: pytest.fail('probe invoked'))
    args = ['--provider', 'meritz', '--from-date', '2026-01-01', '--to-date', '2026-01-31',
            '--output', str(OUTPUT_ROOT / 'fx-synthetic-plan')]
    assert probe.main(args) == 0
    assert json.loads(capsys.readouterr().out)['status'] == 'PLAN_ONLY'
    args[args.index('--from-date') + 1] = '2021-01-30'
    assert probe.main([*args, '--apply']) == 2
    assert json.loads(capsys.readouterr().out)['error_code'] == 'INVALID_REQUEST'


def test_meritz_transport_allows_only_documented_history_read():
    session = ReadOnlySession('meritz', {'client_id': 'synthetic', 'client_secret': 'synthetic'},
                              sender=lambda *args, **kwargs: pytest.fail('unexpected network'), mac='0123456789AB')
    seen = []
    session._access_token = lambda: 'synthetic-token'
    session._send = lambda method, path, **kwargs: seen.append((method, path, kwargs['params']))
    path = '/forex/v1/exchanges/history'
    params = {'iqry_sta_date': '20261101', 'iqry_fin_date': '20261106'}
    session.call(path, params)
    assert seen == [('GET', path, params)]
    with pytest.raises(BrokerReadError, match='BROKER_NON_READ_PATH_REFUSED'):
        session.call('/forex/v1/exchanges', {})
    with pytest.raises(BrokerReadError, match='BROKER_QUERY_REFUSED'):
        session.call(path, {**params, 'account': 'extra'})
    assert len(seen) == 1


def test_private_receipt_binds_empty_read_and_rejects_changed_result(tmp_path, monkeypatch):
    import broker_meritz_fx_history as meritz

    monkeypatch.setattr(probe, '_output_path', lambda path: str(path))
    monkeypatch.setattr(probe, '_verify_acl', lambda *args, **kwargs: None)
    target = tmp_path / 'evidence'

    class Writer:
        def __call__(self, directory, name, value):
            target.mkdir(exist_ok=True)
            with (target / name).open('x', encoding='utf-8') as stream:
                json.dump(value, stream)

    class Session:
        def __init__(self, *args, **kwargs):
            pass

        def close(self):
            pass

    monkeypatch.setattr(probe, '_PrivateWriter', Writer)
    monkeypatch.setattr(meritz, 'collect_fx_history', lambda *args, **kwargs: {
        'summary': {'status': 'COMPLETE', 'row_count': 0, 'page_count': 1}, 'rows': [],
    })
    result = probe.run_probe('meritz', '2026-11-01', '2026-11-06', target,
        load=lambda path: {'meritz': {}}, session_factory=Session, today=date(2026, 11, 8))
    assert result['status'] == 'COMPLETE' and result['row_count'] == 0
    pin = result['manifest_sha256']
    assert pin == hashlib.sha256((target / 'fx_manifest.json').read_bytes()).hexdigest()
    assert probe.verify_review(target, pin)['financial_import_allowed'] is False
    (target / 'fx_result.json').write_text('{}', encoding='utf-8')
    with pytest.raises(ValueError, match='FX_MANIFEST_FILES_MISMATCH'):
        probe.verify_review(target, pin)

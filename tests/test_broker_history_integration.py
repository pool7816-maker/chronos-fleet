import json
from types import SimpleNamespace

import probe_broker_readonly as probe
from tests.test_probe_broker_readonly import Harness


def test_history_is_explicit_and_shares_existing_recorder(monkeypatch):
    calls = []
    def history(call, **kwargs):
        calls.append((call, kwargs))
        resources = {name: {'row_count': 0, 'page_count': 0, 'status': 'COMPLETE', 'reason_codes': []}
                     for name in ('orders', 'transactions', 'details')}
        return {'summary': {'status': 'COMPLETE', 'resources': resources}}
    monkeypatch.setattr(probe.meritz_history, 'collect_history', history)
    h = Harness()
    h.run()
    assert calls == []
    h = Harness()
    result = h.run(include_meritz_history=True, history_to_date='2026-11-06')
    assert len(calls) == 1
    assert calls[0][1] == {'from_date': '2026-10-01', 'to_date': '2026-11-06', 'max_pages': 5, 'max_details': 5}
    assert 'meritz_history.json' in h.saved
    assert set(result['providers']['meritz']['history_counts']) == {'orders', 'transactions', 'details'}


def test_partial_history_cannot_be_reported_as_complete(monkeypatch):
    monkeypatch.setattr(probe.meritz_history, 'collect_history', lambda *a, **k: {
        'summary': {'status': 'PARTIAL', 'resources': {'orders': {'status': 'PARTIAL', 'row_count': 30,
            'page_count': 1, 'reason_codes': ['CONTINUATION_LENGTH_CONFLICT']}}}})
    result = Harness().run(include_meritz_history=True)
    assert result['providers']['meritz']['status'] == 'PARTIAL'
    assert 'CONTINUATION_LENGTH_CONFLICT' in result['providers']['meritz']['error_codes']
    assert result['status'] == 'PARTIAL'
    assert not result['historical_coverage_certified'] and not result['db_writes']


def test_parent_registers_attempt_without_credentials_in_arguments(monkeypatch, capsys):
    import broker_review_store as store
    h = Harness()
    expected = h.run()
    seen = []
    monkeypatch.setattr(store, 'begin_attempt', lambda path: seen.append(('begin', path)) or {'attempt': 'synthetic'})
    monkeypatch.setattr(store, 'finish_attempt', lambda attempt, result: seen.append(('finish', attempt, result)))
    def run(command, **kwargs):
        assert '--include-meritz-history' in command and '--history-to-date' in command
        assert '--register-review' not in command
        assert '--worker' in command
        assert kwargs['timeout'] == 240
        return SimpleNamespace(stdout=json.dumps(expected), returncode=0)
    monkeypatch.setattr(probe.subprocess, 'run', run)
    code = probe.main(['--output-dir', r'D:\chronos-data\record-rehearsals\synthetic_probe',
        '--register-review', '--include-meritz-history', '--history-to-date', '2026-11-06'])
    assert code == 0 and [row[0] for row in seen] == ['begin', 'finish']
    assert seen[-1][-1]['status'] == 'READS_OBSERVED'
    assert 'SYNTHETIC_PRIVATE' not in capsys.readouterr().out


def test_history_to_date_requires_history_flag(capsys):
    assert probe.main(['--output-dir', r'D:\chronos-data\record-rehearsals\synthetic_probe',
        '--history-to-date', '2026-11-06']) == 2
    assert 'PROBE_ARGUMENTS_INVALID' in capsys.readouterr().out

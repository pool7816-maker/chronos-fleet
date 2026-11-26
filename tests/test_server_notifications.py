"""Disposable diagnostics and injected providers only; never send real alerts."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import uuid

import pytest
import server_notifications as notify
import server_monitor as monitor

NOW = datetime(2026, 10, 21, tzinfo=timezone.utc)


@pytest.fixture
def config():
    return {'schema_version': 1, 'enabled': True, 'telegram_token': '123456:synthetic_token_that_is_not_a_credential',
            'telegram_chat_id': 12345, 'include_warnings': False, 'heartbeat_uuid': None}


def event(code='API_UNAVAILABLE', phase='OPEN', severity='critical', at=NOW):
    return dict(event_id=str(uuid.uuid4()), code=code, event=phase, severity=severity, observed_at=at.isoformat())


def observed(root, events=(), active=True, at=NOW):
    issues = {'API_UNAVAILABLE': {'code': 'API_UNAVAILABLE', 'severity': 'critical', 'label': monitor.LABELS['API_UNAVAILABLE']}} if active else {}
    value = dict(contract=monitor.CONTRACT, observed_at=at.isoformat(), issues=issues, counts={k: 2 for k in issues},
                 active=issues, pending=[], status='ACTION_REQUIRED' if issues else 'OBSERVED_OK', events=list(events))
    path = root/'logs/server_monitor/state.json'
    notify.atomic_json(path, value)
    return value


def accepted(*args):
    return {'status': 'ACCEPTED', 'message_id': 51, 'retry_seconds': None}


def state(root):
    return monitor._read(root/'logs/server_notifications/state.json', notify.MAX_BYTES)


def risk_observation(now, *, immediate=(), watching=()):
    alerts = [{'ticker': ticker, 'current_pct': current, 'limit_pct': limit}
              for ticker, current, limit in immediate]
    return {'observed_at': now.isoformat(), 'alerts': alerts,
            'breached_tickers': [alert['ticker'] for alert in alerts] + list(watching)}


def test_portfolio_risk_alerts_once_per_continuous_breach(config, tmp_path):
    calls = []

    def sender(_, alert):
        calls.append(alert)
        assert 'QLD 26.30%' in notify.render(alert) or 'RSSY 12.00%' in notify.render(alert)
        return accepted()

    def run(seconds, immediate=(), watching=()):
        return notify.run_portfolio_risk(
            config, root=tmp_path, now=NOW + timedelta(seconds=seconds), sender=sender,
            reader=lambda *, now: risk_observation(now, immediate=immediate, watching=watching),
        )

    qld, rssy = ('QLD', 26.3, 15), ('RSSY', 12, 9)
    assert run(0, [qld, rssy])['counts']['ACCEPTED'] == 1
    assert run(65, [qld, rssy])['counts']['ACCEPTED'] == 2
    run(130, [rssy], ['QLD'])
    run(195, [qld, rssy])
    assert [alert['ticker'] for alert in calls] == ['QLD', 'RSSY']
    run(260, [rssy])  # Verified QLD recovery resets its episode only.
    assert run(325, [qld, rssy])['active_count'] == 2
    assert [alert['ticker'] for alert in calls] == ['QLD', 'RSSY', 'QLD']
    assert calls[0]['event_id'] != calls[2]['event_id']


def test_portfolio_risk_message_preserves_confirmed_source_and_reason(config, tmp_path):
    observed = risk_observation(NOW, immediate=[("QLD", 26.34, 15)])
    observed["alerts"][0]["evidence"] = {
        "reason": "QQQ 추세 컷로스 적용 · 상한 초과",
        "price_as_of": "2026-10-20",
        "judgment_sha256": "a" * 64,
    }
    samples = []
    def capture(_, alert):
        samples.append(notify.render(alert))
        return accepted()
    result = notify.run_portfolio_risk(
        config, root=tmp_path, now=NOW, reader=lambda *, now: observed, sender=capture,
    )
    assert result["counts"]["ACCEPTED"] == 1
    assert "QLD 26.34% · 실효 상한 15.00%" in samples[0]
    assert "완료 QQQ 세션 2026-10-20" in samples[0]
    assert observed["alerts"][0]["evidence"]["reason"] in samples[0]
    assert "정책 회계 비중" in samples[0]


def test_portfolio_risk_pending_warning_requires_fresh_qualifying_observation(config, tmp_path):
    def unavailable(*_):
        pytest.fail('stale risk alert sent')

    qld = [('QLD', 26.3, 15)]
    notify.run_portfolio_risk(
        config, root=tmp_path, now=NOW,
        reader=lambda *, now: risk_observation(now, immediate=qld),
        sender=lambda *_: {'status': 'RETRY', 'message_id': None, 'retry_seconds': 60},
    )
    assert notify.run_portfolio_risk(
        config, root=tmp_path, now=NOW + timedelta(seconds=65), sender=unavailable,
        reader=lambda **_: None,
    )['state'] == 'OBSERVATION_UNAVAILABLE'
    result = notify.run_portfolio_risk(
        config, root=tmp_path, now=NOW + timedelta(seconds=130), sender=unavailable,
        reader=lambda *, now: risk_observation(now, watching=['QLD']),
    )
    assert result['counts']['RETRY'] == result['active_count'] == 1
    result = notify.run_portfolio_risk(
        config, root=tmp_path, now=NOW + timedelta(seconds=195), sender=unavailable,
        reader=risk_observation,
    )
    assert result['counts']['SUPERSEDED'] == 1 and result['active_count'] == 0


def test_portfolio_risk_unknown_delivery_does_not_resend(config, tmp_path):
    def reader(*, now):
        return risk_observation(now, immediate=[('QLD', 26.3, 15)])

    first = notify.run_portfolio_risk(config, root=tmp_path, now=NOW, reader=reader, sender=lambda *_: {})
    second = notify.run_portfolio_risk(
        config, root=tmp_path, now=NOW + timedelta(seconds=65), reader=reader,
        sender=lambda *_: pytest.fail('ambiguous risk alert resent'),
    )
    assert first['counts']['UNKNOWN'] == second['counts']['UNKNOWN'] == 1


def test_scheduled_worker_requires_protected_portfolio_opt_in(config, tmp_path, monkeypatch, capsys):
    credential = tmp_path / 'private-config.json'
    profile = tmp_path / notify.RISK_PROFILE_NAME
    calls = []
    monkeypatch.setattr('setup_drive_credentials.private_directory', lambda path: None)
    monkeypatch.setattr(notify, 'load_config', lambda path: config)
    monkeypatch.setattr(notify, 'run', lambda *args, **kwargs: {'state': 'OBSERVED'})
    monkeypatch.setattr(notify, 'run_portfolio_risk',
                        lambda *args, **kwargs: calls.append(1) or {'state': 'OBSERVED'})
    command = ['--apply', '--enable-network', '--config', str(credential)]
    assert notify.main(command) == 0 and calls == []
    profile.write_text(json.dumps({
        'schema_version': 1, 'enabled': True, 'base_config_sha256': notify.digest(config),
    }), encoding='utf-8')
    assert notify.main(command) == 0 and calls == [1]
    assert 'portfolio_risk_delivery' in capsys.readouterr().out
    with pytest.raises(ValueError, match='reviewed recipient'):
        notify.load_risk_profile(credential, {**config, 'telegram_chat_id': 9876})


def test_send_once_across_restart_and_only_fixed_message(config, tmp_path):
    e = event()
    observed(tmp_path, [e])
    calls = []
    def send(c, value):
        calls.append(value)
        assert state(tmp_path)['entries'][e['event_id']]['status'] == 'INFLIGHT'
        return accepted()
    result = notify.run(config, root=tmp_path, now=NOW, sender=send)
    notify.run(config, root=tmp_path, now=NOW+timedelta(seconds=61), sender=send)
    assert len(calls) == 1 and result['counts']['ACCEPTED'] == 1
    assert 'KST' in notify.render(e) and e['event_id'] in notify.render(e)
    assert config['telegram_token'] not in json.dumps(result)
    assert not result['phone_delivery_verified']


def test_fast_checks_do_not_postpone_attempt_forever(config, tmp_path):
    first, second = event(), event()
    observed(tmp_path, [first, second])
    calls = []
    def send(*a):calls.append(1);return accepted()
    for seconds in [0, 20, 40, 60]:
        notify.run(config, root=tmp_path, now=NOW+timedelta(seconds=seconds), sender=send)
    assert len(calls) == 2


@pytest.mark.parametrize('reply', [None, {}, {'status': 'ACCEPTED', 'message_id': None, 'retry_seconds': None}])
def test_unknown_never_auto_retries_and_requires_explicit_resolution(config, tmp_path, reply):
    e = event();observed(tmp_path, [e])
    notify.run(config, root=tmp_path, now=NOW, sender=lambda *a: reply)
    notify.run(config, root=tmp_path, now=NOW+timedelta(seconds=61), sender=lambda *a:pytest.fail('no auto retry'))
    assert state(tmp_path)['entries'][e['event_id']]['status'] == 'UNKNOWN'
    notify.resolve(e['event_id'], 'RETRY', root=tmp_path, now=NOW+timedelta(seconds=62))
    notify.run(config, root=tmp_path, now=NOW+timedelta(seconds=123), sender=accepted)
    assert state(tmp_path)['entries'][e['event_id']]['status'] == 'ACCEPTED'


def test_crash_after_egress_before_receipt_never_resends(config, tmp_path, monkeypatch):
    e = event();observed(tmp_path, [e])
    original = notify._save
    def save(path, value):
        if value['entries'][e['event_id']]['status'] == 'ACCEPTED': raise OSError('disk full')
        return original(path, value)
    monkeypatch.setattr(notify, '_save', save)
    with pytest.raises(OSError):notify.run(config, root=tmp_path, now=NOW, sender=accepted)
    assert state(tmp_path)['entries'][e['event_id']]['status'] == 'INFLIGHT'
    monkeypatch.setattr(notify, '_save', original)
    notify.run(config, root=tmp_path, now=NOW+timedelta(seconds=61), sender=lambda *a:pytest.fail('must not resend'))
    assert state(tmp_path)['entries'][e['event_id']]['status'] == 'UNKNOWN'


def test_failure_before_inflight_commit_has_no_network(config, tmp_path, monkeypatch):
    observed(tmp_path, [event()])
    monkeypatch.setattr(notify, '_save', lambda *a: (_ for _ in ()).throw(OSError('disk full')))
    with pytest.raises(OSError):notify.run(config, root=tmp_path, now=NOW, sender=lambda *a:pytest.fail('no egress'))


def test_throttle_backoff_and_permanent_rejection(config, tmp_path):
    e = event();observed(tmp_path, [e])
    notify.run(config, root=tmp_path, now=NOW, sender=lambda *a:dict(status='RETRY', message_id=None, retry_seconds=120))
    notify.run(config, root=tmp_path, now=NOW+timedelta(seconds=61), sender=lambda *a:pytest.fail('wait'))
    notify.run(config, root=tmp_path, now=NOW+timedelta(seconds=121), sender=lambda *a:dict(status='REJECTED', message_id=None, retry_seconds=None))
    notify.run(config, root=tmp_path, now=NOW+timedelta(seconds=122), sender=lambda *a:pytest.fail('no retry'))
    notify.resolve(e['event_id'], 'ACKNOWLEDGE', root=tmp_path, now=NOW+timedelta(seconds=123))
    assert state(tmp_path)['entries'][e['event_id']]['status'] == 'ACKNOWLEDGED'


def test_warning_filter_and_new_recipient_fail_closed(config, tmp_path):
    e = event('UNATTENDED_PENDING', severity='warning');observed(tmp_path, [e], active=False)
    result = notify.run(config, root=tmp_path, now=NOW, sender=lambda *a:pytest.fail('warning filtered'))
    assert result['counts']['FILTERED'] == 1
    previous = (tmp_path/'logs/server_notifications/state.json').read_bytes()
    with pytest.raises(ValueError):notify.run({**config, 'telegram_chat_id': 77777}, root=tmp_path, now=NOW)
    assert previous == (tmp_path/'logs/server_notifications/state.json').read_bytes()


def test_stale_monitor_alert_once_then_recovery(config, tmp_path):
    observed(tmp_path, [], active=False)
    calls = []
    def send(c, e):calls.append(e);return accepted()
    notify.run(config, root=tmp_path, now=NOW+timedelta(seconds=181), sender=send)
    notify.run(config, root=tmp_path, now=NOW+timedelta(seconds=242), sender=send)
    observed(tmp_path, [], active=False, at=NOW+timedelta(seconds=303))
    notify.run(config, root=tmp_path, now=NOW+timedelta(seconds=303), sender=send)
    assert [(e['code'], e['event']) for e in calls] == [('MONITOR_STALE', 'OPEN'), ('MONITOR_STALE', 'RECOVERED')]


def test_missing_or_corrupt_monitor_creates_fixed_diagnostic(config, tmp_path):
    notify.run(config, root=tmp_path, now=NOW, sender=accepted)
    assert state(tmp_path)['monitor_problem'] == 'MONITOR_UNAVAILABLE'
    assert list(state(tmp_path)['entries'].values())[0]['event']['code'] == 'MONITOR_UNAVAILABLE'


def test_heartbeat_withheld_when_critical_backlog_or_stale(config, tmp_path):
    config['heartbeat_uuid'] = str(uuid.uuid4())
    observed(tmp_path, [event()])
    result = notify.run(config, root=tmp_path, now=NOW, sender=accepted, pinger=lambda *a:pytest.fail('not healthy'))
    assert result['heartbeat']['status'] == 'WITHHELD'
    observed(tmp_path, [], active=False, at=NOW+timedelta(seconds=61))
    result = notify.run(config, root=tmp_path, now=NOW+timedelta(seconds=61), pinger=lambda *a:True)
    assert result['heartbeat']['status'] == 'ACCEPTED'


@pytest.mark.parametrize('raw, expected', [(b'OK', True), (b'OK (not found)', False), (b'OK (rate limited)', False), (b'', False)])
def test_external_ping_requires_exact_acceptance(config, raw, expected):
    config['heartbeat_uuid'] = str(uuid.uuid4())
    def transport(host, path):
        assert host == 'hc-ping.com' and path == '/'+config['heartbeat_uuid']
        return 200, raw
    assert notify.heartbeat(config, transport=transport) is expected


@pytest.mark.parametrize('http, value, expected', [
    (200, {'ok': True, 'result': {'message_id': 3, 'chat': {'id': 12345, 'type': 'private'}}}, 'ACCEPTED'),
    (200, {'ok': True, 'result': {'message_id': 3, 'chat': {'id': 333, 'type': 'private'}}}, 'UNKNOWN'),
    (302, {}, 'UNKNOWN'), (503, {'ok': False}, 'UNKNOWN'),
    (403, {'ok': False, 'error_code': 403, 'description': 'DO NOT LOG'}, 'REJECTED'),
    (429, {'ok': False, 'error_code': 429, 'parameters': {'retry_after': 2}}, 'RETRY'),
    (429, {'ok': False, 'error_code': 429, 'parameters': {'retry_after': True}}, 'UNKNOWN'),
])
def test_telegram_response_semantics_and_payload_privacy(config, http, value, expected):
    def transport(host, path, body):
        assert host == 'api.telegram.org' and path.endswith('/sendMessage')
        payload = json.loads(body)
        assert set(payload) == {'chat_id', 'text', 'protect_content', 'link_preview_options', 'allow_paid_broadcast'}
        assert payload['allow_paid_broadcast'] is False and payload['protect_content'] is False
        assert not any(word in payload['text'] for word in ['USD', 'db_path', '@', 'http'])
        return http, json.dumps(value).encode()
    result = notify.telegram(config, event(), transport=transport)
    assert result['status'] == expected and 'DO NOT LOG' not in json.dumps(result)


@pytest.mark.parametrize('field, value', [('schema_version', True), ('enabled', 1), ('telegram_chat_id', -100),
    ('telegram_chat_id', '@public'), ('telegram_chat_id', True), ('heartbeat_uuid', 'https://evil.example'),
    ('telegram_token', '123\nsecret'), ('include_warnings', None)])
def test_bad_configuration_is_rejected(config, field, value):
    with pytest.raises((ValueError, TypeError)):notify.validate_config({**config, field: value})


def test_changed_event_and_corrupt_state_preserve_original(config, tmp_path):
    e = event();observed(tmp_path, [e]);notify.run(config, root=tmp_path, now=NOW, sender=accepted)
    path = tmp_path/'logs/server_notifications/state.json'
    original = path.read_bytes()
    observed(tmp_path, [{**e, 'event': 'RECOVERED'}])
    with pytest.raises(ValueError):notify.run(config, root=tmp_path, now=NOW+timedelta(seconds=61), sender=accepted)
    assert path.read_bytes() == original
    path.write_text('{}')
    with pytest.raises(ValueError):notify.run(config, root=tmp_path, now=NOW)
    assert path.read_text() == '{}'


def test_readonly_status_is_sanitized_missing_stale_invalid(config, tmp_path):
    assert notify.read_status(tmp_path)['state'] == 'UNAVAILABLE' and not (tmp_path/'logs').exists()
    observed(tmp_path, [event()]);notify.run(config, root=tmp_path, now=NOW, sender=accepted)
    result = notify.read_status(tmp_path, now=NOW)
    for private in ['telegram_token', 'telegram_chat_id', 'binding', 'event_id', 'entries']:
        assert private not in json.dumps(result)
    assert notify.read_status(tmp_path, now=NOW+timedelta(seconds=181))['state'] == 'STALE'
    (tmp_path/'logs/server_notifications/state.json').write_text('{}')
    assert notify.read_status(tmp_path, now=NOW)['state'] == 'INVALID'


def test_archive_preserves_events_before_only_delivered_compaction(config, tmp_path):
    first, second = event(), event()
    original = observed(tmp_path, [first, second])
    notify.run(config, root=tmp_path, now=NOW, sender=accepted)
    result = notify.archive_delivered(root=tmp_path)
    assert result['archived_events'] == 1
    archived = list((tmp_path/'logs/server_monitor/archive').glob('*.json'))
    assert len(archived) == 1 and monitor._read(archived[0])['state'] == original
    remaining = monitor._read(tmp_path/'logs/server_monitor/state.json')['events']
    assert len(remaining) == 1 and remaining[0]['event_id'] in {first['event_id'], second['event_id']}
    assert notify.archive_delivered(root=tmp_path)['archived_events'] == 0


def test_archive_failure_does_not_remove_pending_history(config, tmp_path, monkeypatch):
    original = observed(tmp_path, [event()]);notify.run(config, root=tmp_path, now=NOW, sender=accepted)
    monkeypatch.setattr(notify, 'atomic_json', lambda *a:(_ for _ in ()).throw(OSError('full')))
    with pytest.raises(OSError):notify.archive_delivered(root=tmp_path)
    assert monitor._read(tmp_path/'logs/server_monitor/state.json') == original
    assert len(list((tmp_path/'logs/server_monitor/archive').glob('*.json'))) == 1


def test_capacity_clock_disabled_and_cli_are_fail_closed(config, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(notify, 'ROOT', tmp_path)
    monkeypatch.setattr(notify, 'read_status', lambda *a, **k:{'state': 'UNAVAILABLE'})
    assert notify.main([]) == 0 and '"network_executed": false' in capsys.readouterr().out
    assert notify.main(['--apply']) == 1
    assert notify.main(['--enable-network']) == 1
    assert notify.main(['--apply', '--resolve-event', str(uuid.uuid4()), '--resolution', 'RETRY']) == 1
    with pytest.raises(ValueError):notify.run({**config, 'enabled': False}, root=tmp_path, now=NOW)
    observed(tmp_path, [event()]);notify.run(config, root=tmp_path, now=NOW, sender=accepted)
    with pytest.raises(ValueError):notify.run(config, root=tmp_path, now=NOW-timedelta(seconds=1), sender=accepted)
    monkeypatch.setattr(notify, 'MAX_ENTRIES', 0)
    with pytest.raises(ValueError):notify.run(config, root=tmp_path, now=NOW, sender=lambda *a:pytest.fail('full'))


def test_config_checks_acl_on_directory_and_file_before_read(tmp_path, config, monkeypatch):
    path = tmp_path/'private.json';path.write_text(json.dumps(config))
    import setup_drive_credentials
    calls = []
    monkeypatch.setattr(setup_drive_credentials, 'private_directory', lambda p:calls.append(p))
    assert notify.load_config(path) == config and calls == [tmp_path, path]


BROKER = 'BROKER_REVIEW_STALE'


def broker_observed(root, codes=(), *, at=NOW):
    value = observed(root, active=False, at=at)
    value['broker'] = {'issues': [{'code': code, 'label': notify.BROKER_LABELS[code], 'severity': 'warning'}
                                  for code in codes]}
    notify.atomic_json(root/'logs/server_monitor/state.json', value)


def broker_state(root):
    return monitor._read(root/'logs/server_broker_notifications/state.json', notify.MAX_BYTES)


def write_profile(root, config, *, enabled=True):
    path = root/notify.BROKER_PROFILE_NAME
    path.write_text(json.dumps({'schema_version': 1, 'enabled': enabled, 'base_config_sha256': notify.digest(config)}))
    return path


def test_protected_broker_profile_defaults_off_and_pins_recipient(config, tmp_path, monkeypatch):
    import setup_drive_credentials
    credential_path = tmp_path/'config.json'
    calls = []
    monkeypatch.setattr(setup_drive_credentials, 'private_directory', lambda p: calls.append(p))
    assert notify.load_broker_profile(credential_path, config) is None and not calls
    path = write_profile(tmp_path, config, enabled=False)
    assert notify.load_broker_profile(credential_path, config)['enabled'] is False
    assert calls == [tmp_path, path]
    write_profile(tmp_path, config)
    with pytest.raises(ValueError, match='reviewed recipient'):
        notify.load_broker_profile(credential_path, {**config, 'telegram_chat_id': 789})
    path.write_text(path.read_text().replace('true', '1'))
    with pytest.raises(ValueError):
        notify.load_broker_profile(credential_path, config)


def test_broker_open_recovered_restart_dedup_without_touching_general_state(config, tmp_path):
    sent = []
    def sender(_, value):
        sent.append(value)
        assert broker_state(tmp_path)['entries'][value['event_id']]['status'] == 'INFLIGHT'
        return accepted()

    broker_observed(tmp_path, [BROKER])
    assert notify.run_broker(config, root=tmp_path, now=NOW, sender=sender)['counts']['ACCEPTED'] == 1
    later = NOW+timedelta(seconds=61)
    broker_observed(tmp_path, [BROKER], at=later)
    notify.run_broker(config, root=tmp_path, now=later, sender=sender)
    later += timedelta(seconds=61)
    broker_observed(tmp_path, at=later)
    notify.run_broker(config, root=tmp_path, now=later, sender=sender)
    assert [(e['code'], e['event']) for e in sent] == [(BROKER, 'OPEN'), (BROKER, 'RECOVERED')]
    assert not (tmp_path/'logs/server_notifications').exists()
    assert notify.BROKER_LABELS[BROKER] in notify.render(sent[0])
    assert notify.read_status(tmp_path, now=later, broker=True)['counts']['ACCEPTED'] == 2
    with pytest.raises(ValueError):
        notify.validate_event(sent[0])


def test_stale_or_missing_broker_monitor_cannot_create_recovery(config, tmp_path):
    broker_observed(tmp_path, [BROKER])
    notify.run_broker(config, root=tmp_path, now=NOW, sender=accepted)
    path = tmp_path/'logs/server_broker_notifications/state.json'
    before = path.read_bytes()
    later = NOW+timedelta(seconds=181)
    result = notify.run_broker(config, root=tmp_path, now=later, sender=lambda *_: pytest.fail('stale monitor'))
    assert result['state'] == 'MONITOR_UNVERIFIED' and path.read_bytes() == before
    observed(tmp_path, active=False, at=later)  # Valid general observation without broker data.
    result = notify.run_broker(config, root=tmp_path, now=later, sender=lambda *_: pytest.fail('missing broker data'))
    assert result['state'] == 'MONITOR_UNVERIFIED' and path.read_bytes() == before
    broker_observed(tmp_path, at=NOW)
    with pytest.raises(ValueError, match='clock moved backwards or changed'):
        notify.run_broker(config, root=tmp_path, now=NOW+timedelta(seconds=61), sender=accepted)
    assert path.read_bytes() == before


def test_broker_unknown_requires_resolution_and_recovers_in_order(config, tmp_path):
    broker_observed(tmp_path, [BROKER])
    notify.run_broker(config, root=tmp_path, now=NOW, sender=lambda *_: None)
    identifier, = broker_state(tmp_path)['entries']
    at = NOW+timedelta(seconds=61)
    notify.run_broker(config, root=tmp_path, now=at, sender=lambda *_: pytest.fail('unknown cannot auto-retry'))
    notify.resolve(identifier, 'RETRY', root=tmp_path, now=at, broker=True)
    notify.run_broker(config, root=tmp_path, now=at, sender=lambda *_:
                      {'status': 'RETRY', 'message_id': None, 'retry_seconds': 120})
    broker_observed(tmp_path, at=at+timedelta(seconds=61))
    notify.run_broker(config, root=tmp_path, now=at+timedelta(seconds=61), sender=lambda *_: pytest.fail('open backs off'))
    sent = []
    def sender(_, value):
        sent.append(value['event'])
        return accepted()
    notify.run_broker(config, root=tmp_path, now=at+timedelta(seconds=120), sender=sender)
    notify.run_broker(config, root=tmp_path, now=at+timedelta(seconds=180), sender=sender)
    assert sent == ['OPEN', 'RECOVERED']


def test_broker_routing_is_opt_in_and_failure_keeps_main_heartbeat(config, tmp_path, monkeypatch, capsys):
    import setup_drive_credentials
    config['heartbeat_uuid'] = str(uuid.uuid4())
    config_path = tmp_path/'config.json'
    config_path.write_text(json.dumps(config))
    broker_observed(tmp_path, [BROKER])
    monkeypatch.setattr(setup_drive_credentials, 'private_directory', lambda _: None)
    monkeypatch.setattr(notify, 'ROOT', tmp_path)
    calls = []
    main_run, broker_run = notify.run, notify.run_broker
    def ping(_):
        calls.append('general-heartbeat')
        return True
    def unknown(*_):
        calls.append('broker-attempt')
        return None
    at = NOW
    monkeypatch.setattr(notify, 'run', lambda c, *, root: main_run(c, root=root, now=at, pinger=ping,
                       sender=lambda *_: pytest.fail('broker must not enter the general queue')))
    monkeypatch.setattr(notify, 'run_broker', lambda c, *, root: broker_run(c, root=root, now=at, sender=unknown))
    args = ['--config', str(config_path), '--apply', '--enable-network']
    assert notify.main(args) == 0
    first = json.loads(capsys.readouterr().out)
    assert 'broker_delivery' not in first and calls == ['general-heartbeat']
    write_profile(tmp_path, config)
    at += timedelta(seconds=61)
    broker_observed(tmp_path, [BROKER], at=at)
    assert notify.main(args) == 0
    second = json.loads(capsys.readouterr().out)
    assert second['broker_delivery']['counts']['UNKNOWN'] == 1
    assert second['heartbeat']['status'] == 'ACCEPTED' and state(tmp_path)['entries'] == {}
    assert calls == ['general-heartbeat', 'general-heartbeat', 'broker-attempt']
    (tmp_path/notify.BROKER_PROFILE_NAME).write_text('{}')
    at += timedelta(seconds=61)
    broker_observed(tmp_path, [BROKER], at=at)
    assert notify.main(args) == 0
    third = json.loads(capsys.readouterr().out)
    assert third['broker_delivery']['state'] == 'ACTION_FAILED' and third['heartbeat']['status'] == 'ACCEPTED'

"""Bounded boot storage wait, local observation, atomic deduped outbox; no real tasks/DB/network."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from types import SimpleNamespace
import uuid

import pytest
import server_lifecycle as life
import server_monitor as monitor
import server_runtime as runtime
from platform_api import AccessPolicy, create_app
from tests.test_platform_api import OWNER, ORIGIN, asgi


NOW = datetime(2026, 10, 21, 0, 0, tzinfo=timezone.utc)


@pytest.fixture
def installation(tmp_path):
    config = {'schema_version': 1, 'owner_login': OWNER, 'origin': ORIGIN, 'port': 8765,
              'db_path': str(tmp_path/'existing.db'), 'writes_enabled': False}
    Path(config['db_path']).write_bytes(b'not opened by monitor')
    for name in life.IDENTITY_FILES:(tmp_path/name).write_text('synthetic source', encoding='utf-8')
    (tmp_path/'chronos.server.local.json').write_text(json.dumps(config), encoding='utf-8')
    return tmp_path, config


def environment():
    return {'tasks': [{'role': role, 'present': True, 'bound': True, 'state': 'Running' if role=='SERVER' else 'Ready',
                       'last_result': 267009 if role=='SERVER' else 0} for role in ['SERVER', 'BACKUP', 'COLLECTOR', 'MONITOR']],
            'legacy': [], 'vpn_service_running': True, 'vpn_service_automatic':True, 'kst_timezone':True}


def health(root, config):
    return {'service': 'chronos.platform.api.v1', 'writes_enabled': config['writes_enabled'],
            'runtime': life.expected_identity(root, config), 'write_admission': {'allowed': True}}


def observation(installation, *, payload=None, env=None, instant=NOW):
    root, config = installation
    return monitor.observe(root, api_probe=lambda _: health(root, config) if payload is None else payload,
                           environment_probe=lambda _: environment() if env is None else env, now=instant)


def test_storage_wait_is_bounded_backoff_without_database_creation(tmp_path):
    ticks, sleeps, statuses = [0], [], []
    def sleep(value):sleeps.append(value);ticks[0]+=value
    attempts = iter([False, False, True])
    result = life.wait_for_storage({'db_path': str(tmp_path/'missing.db')}, 10, probe=lambda: next(attempts), clock=lambda:ticks[0], sleep=sleep, report=statuses.append)
    assert result['storage_probe_count']==3 and sleeps==[1,2] and statuses[0]['phase']=='WAITING_STORAGE'
    assert not (tmp_path/'missing.db').exists()
    with pytest.raises(TimeoutError):
        life.wait_for_storage({'db_path': str(tmp_path/'missing.db')}, 5, clock=lambda:ticks[0], sleep=sleep)
    assert ticks[0]==8 and not (tmp_path/'missing.db').exists()


@pytest.mark.parametrize('seconds', [-1, 601, True, 1.5])
def test_invalid_wait_budget_never_probes(seconds):
    with pytest.raises(ValueError):life.wait_for_storage({}, seconds, probe=lambda:pytest.fail('no probe'))


def test_explicit_server_wait_identity_and_default_preflight_does_not_write(installation, monkeypatch):
    root, config = installation
    monkeypatch.setattr(runtime, 'ROOT', root)
    monkeypatch.setattr(runtime, 'preflight', lambda value, **k: {'ready': True})
    assert runtime.main([])==0 and not (root/'logs').exists()
    assert runtime.main(['--startup-wait-seconds', '30'])==1 and not (root/'logs').exists()
    import uvicorn
    calls=[]
    monkeypatch.setattr(uvicorn, 'run', lambda app, **kwargs:calls.append(kwargs))
    monkeypatch.setenv('CHRONOS_FORCE_READ_ONLY', '0')
    assert runtime.main(['--serve', '--startup-wait-seconds', '30'])==0
    assert calls[0]['host']=='127.0.0.1' and calls[0]['workers']==1 and calls[0]['proxy_headers'] is False
    value=json.loads((root/'logs/server_runtime_status.json').read_text())
    assert value['phase']=='STOPPED' and value['instance']['config_sha256']==life.expected_identity(root, config)['config_sha256']


def test_monitor_never_opens_database_even_for_readiness(installation, monkeypatch):
    import sqlite3
    monkeypatch.setattr(sqlite3, 'connect', lambda *a, **k:pytest.fail('monitor cannot open DB'))
    result=observation(installation)
    assert result['issues']=={} and not result['database_content_verified'] and not result['unattended_certified']
    root, config=installation
    Path(config['db_path']).unlink()
    assert 'STORAGE_UNAVAILABLE' in observation(installation)['issues']


def test_broker_issues_are_visible_without_opening_general_alert_or_gate(installation):
    root, config = installation
    env = {**environment(), 'broker_task': {'present': True, 'bound': True}}
    observed = monitor.observe(root, api_probe=lambda _: health(root, config), environment_probe=lambda _: env,
                               now=NOW, broker_probe=lambda **_: {'BROKER_REVIEW_STALE': 'warning'})
    value = monitor.persist(observed, root)
    assert value['issues'] == {} and value['events'] == [] and value['status'] == 'OBSERVED_OK'
    status = monitor.read_broker_status(root, now=NOW)
    assert status['state'] == 'ATTENTION' and [row['code'] for row in status['issues']] == ['BROKER_REVIEW_STALE']
    assert monitor.read_broker_status(root, now=NOW+timedelta(minutes=4))['state'] == 'STALE'


def test_missing_storage_and_wrong_authority_do_not_repeat_preflight(installation,monkeypatch):
    root,config=installation
    monkeypatch.setattr(runtime,'ROOT',root)
    monkeypatch.setattr(runtime,'preflight',lambda *a,**k:pytest.fail('no repeated database preflight'))
    assert runtime.main(['--serve','--enable-writes','--startup-wait-seconds','300'])==1
    Path(config['db_path']).unlink()
    assert runtime.main(['--serve'])==1 and not Path(config['db_path']).exists()
    value=json.loads((root/'logs/server_runtime_status.json').read_text())
    assert value['phase']=='FAILED' and value['reason']=='STORAGE_UNAVAILABLE'


def test_bind_failure_is_a_failed_attempt_not_a_successful_boot(installation,monkeypatch):
    root,_=installation
    monkeypatch.setattr(runtime,'ROOT',root)
    monkeypatch.setattr(runtime,'preflight',lambda *a,**k:{'ready':True})
    import uvicorn
    def fail(*a,**k):raise SystemExit(1)
    monkeypatch.setattr(uvicorn,'run',fail)
    monkeypatch.setenv('CHRONOS_FORCE_READ_ONLY','0')
    assert runtime.main(['--serve'])==1
    assert json.loads((root/'logs/server_runtime_status.json').read_text())['phase']=='FAILED'


def test_atomic_status_failure_preserves_original_and_keeps_failed_temp(tmp_path,monkeypatch):
    path=tmp_path/'state.json';life.atomic_json(path,{'old':True});original=path.read_bytes()
    def fail(*a,**k):raise OSError('injected')
    with monkeypatch.context() as patch:
        patch.setattr(life.os,'replace',fail)
        with pytest.raises(OSError):life.atomic_json(path,{'new':True})
    assert path.read_bytes()==original and list(tmp_path.glob('*.tmp'))


@pytest.mark.parametrize('changed', ['config_sha256','code_sha256','root_sha256'])
def test_wrong_runtime_is_never_healthy(installation, changed):
    root, config=installation
    response=health(root, config);response['runtime'][changed]='bad'
    assert observation(installation, payload=response)['issues']['IDENTITY_MISMATCH']['severity']=='critical'


def test_old_runtime_and_authority_backup_are_distinct(installation):
    root, config=installation
    response=health(root, config);response.pop('runtime')
    assert 'RUNTIME_UPGRADE_PENDING' in observation(installation, payload=response)['issues']
    response['writes_enabled']=True
    assert 'AUTHORITY_MISMATCH' in observation(installation, payload=response)['issues']
    config.update(schema_version=2,writes_enabled=True)
    (root/'chronos.server.local.json').write_text(json.dumps(config))
    response=health(root,config);response['write_admission']['allowed']=False
    assert 'BACKUP_NOT_READY' in observation(installation,payload=response)['issues']


@pytest.mark.parametrize('change,code', [('missing','UNATTENDED_PENDING'),('bound','TASK_MISMATCH'),('failed','TASK_FAILED'),('legacy','LEGACY_CONFLICT'),('vpn','VPN_SERVICE_UNAVAILABLE'),('vpn_start','VPN_STARTUP_UNVERIFIED')])
def test_os_evidence_conflicts_are_visible_without_actions(installation,change,code):
    env=environment()
    if change=='missing':env['tasks'].pop()
    if change=='bound':env['tasks'][0]['bound']=False
    if change=='failed':env['tasks'][1]['last_result']=1
    if change=='legacy':env['legacy']=[{'state':'Ready'}]
    if change=='vpn':env['vpn_service_running']=False
    if change=='vpn_start':env['vpn_service_automatic']=False
    assert code in observation(installation,env=env)['issues']


def test_two_observation_debounce_dedup_recovery_and_restart_persistence(installation):
    root,_=installation
    first=monitor.persist(observation(installation,payload={'probe':'API_UNAVAILABLE'}),root)
    assert first['pending']==['API_UNAVAILABLE'] and not first['events']
    second=monitor.persist(observation(installation,payload={'probe':'API_UNAVAILABLE'},instant=NOW+timedelta(minutes=1)),root)
    assert len(second['events'])==1 and second['events'][0]['event']=='OPEN'
    third=monitor.persist(observation(installation,payload={'probe':'API_UNAVAILABLE'},instant=NOW+timedelta(minutes=2)),root)
    assert len(third['events'])==1
    final=monitor.persist(observation(installation,instant=NOW+timedelta(minutes=3)),root)
    assert len(final['events'])==2 and final['events'][-1]['event']=='RECOVERED' and final['status']=='OBSERVED_OK'
    visible=monitor.read_status(root,now=NOW+timedelta(minutes=3))
    assert visible['state']=='OBSERVED_OK' and 'events' not in visible
    assert monitor.read_status(root,now=NOW+timedelta(minutes=7))['state']=='STALE'
    assert monitor.read_status(root,now=NOW)['state']=='STALE'


def test_corrupt_full_or_clock_reversed_evidence_is_preserved(installation):
    root,_=installation
    path=root/'logs/server_monitor/state.json'
    monitor.persist(observation(installation),root)
    original=path.read_bytes()
    with pytest.raises(ValueError):monitor.persist(observation(installation,instant=NOW-timedelta(seconds=1)),root)
    assert path.read_bytes()==original
    value=json.loads(original)
    value['events']=[{'event_id':str(uuid.uuid4()),'event':'OPEN','code':'API_INVALID','severity':'critical','observed_at':NOW.isoformat()} for _ in range(500)]
    path.write_text(json.dumps(value));before=path.read_bytes()
    with pytest.raises(ValueError):monitor.persist(observation(installation,payload={'probe':'API_INVALID'},instant=NOW+timedelta(seconds=1)),root)
    assert path.read_bytes()==before
    for damaged in ['{bad', '{}', '[]', json.dumps({**value, 'status':'OBSERVED_OK', 'counts':{'API_INVALID':2}})]:
        path.write_text(damaged)
        with pytest.raises((ValueError, TypeError)):monitor.persist(observation(installation),root)
        assert path.read_text()==damaged and monitor.read_status(root)['state']=='INVALID'


def test_default_monitor_plan_has_no_io_and_operations_is_passive_private(installation,monkeypatch,capsys):
    monkeypatch.setattr(monitor,'observe',lambda:pytest.fail('plan cannot probe'))
    assert monitor.main([])==0 and not json.loads(capsys.readouterr().out)['probes_executed']
    root,_=installation
    monkeypatch.setattr(monitor,'ROOT',root)
    app=create_app(AccessPolicy(OWNER,ORIGIN))
    status,headers,raw=asgi(app,'/api/v1/operations')
    assert status==200 and json.loads(raw)['state']=='UNAVAILABLE' and headers[b'cache-control']==b'no-store'
    assert asgi(app,'/api/v1/operations',headers=[])[0]==401
    assert not (root/'logs').exists()


def test_local_probe_cannot_follow_redirect_or_use_a_proxy(installation,monkeypatch):
    root,config=installation;seen=[]
    class Connection:
        def __init__(self,host,port,timeout):seen.append((host,port,timeout))
        def request(self,*args,**kwargs):seen.append(args)
        def getresponse(self):return SimpleNamespace(status=302)
        def close(self):pass
    monkeypatch.setattr(monitor.http.client,'HTTPConnection',Connection)
    assert monitor.probe_api(config)=={'probe':'API_INVALID'}
    assert seen[0]==('127.0.0.1',8765,2) and len(seen)==2

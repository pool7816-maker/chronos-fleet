"""Explicit local observer/outbox. No DB connections, restart, registration, external notifications or network egress."""
import argparse
from datetime import datetime, timezone
import http.client
import json
import os
from pathlib import Path
import subprocess
import uuid

from server_lifecycle import atomic_json, expected_identity, IDENTITY_CONTRACT

ROOT = Path(__file__).resolve().parent
CONTRACT = 'chronos.server_monitor.v1'
MAX_AGE_SECONDS = 180
MAX_EVENTS = 500
LABELS = {
    'STORAGE_UNAVAILABLE': '설정된 DB 저장소에 접근할 수 없음',
    'API_UNAVAILABLE': '조회 서버 응답 없음',
    'API_INVALID': '조회 서버 응답 형식 확인 필요',
    'AUTHORITY_MISMATCH': '서버 기록 권한이 설정과 다름',
    'IDENTITY_MISMATCH': '다른 설정·코드의 서버가 응답함',
    'RUNTIME_UPGRADE_PENDING': '실행 중 서버에 새 상태 정보 적용 대기',
    'BACKUP_NOT_READY': '새 기록용 클라우드 백업 확인 부족',
    'ENVIRONMENT_UNVERIFIED': 'Windows 예약·VPN 서비스 상태 확인 실패',
    'VPN_SERVICE_UNAVAILABLE': 'Tailscale 서비스 실행 확인 필요',
    'VPN_STARTUP_UNVERIFIED': 'Tailscale 자동 기동·예약 시간대 확인 필요',
    'UNATTENDED_PENDING': '로그아웃·재부팅 후 무인 기동 확인 대기',
    'TASK_MISMATCH': '무인 작업 경로·신원·기동 조건 확인 필요',
    'TASK_FAILED': '무인 작업 중지 또는 최근 실행 실패',
    'LEGACY_CONFLICT': '구 예약과 무인 예약이 동시에 활성화됨',
}


def _now():
    return datetime.now(timezone.utc)


def _read(path, limit=2*1024*1024):
    path = Path(path)
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError('Diagnostic links are not supported')
    with path.open('rb') as stream:
        raw = stream.read(limit+1)
    if len(raw) > limit:
        raise ValueError('Diagnostic size limit')
    def pairs(items):
        value = {}
        for key, item in items:
            if key in value: raise ValueError('Duplicate diagnostic field')
            value[key] = item
        return value
    return json.loads(raw, object_pairs_hook=pairs)


def probe_api(config):
    """One bounded localhost request. No DNS/proxy/redirect/TLS credential exchange."""
    connection = http.client.HTTPConnection('127.0.0.1', config['port'], timeout=2)
    try:
        connection.request('GET', '/api/v1/health', headers={'Host': config['origin'][8:], 'Tailscale-User-Login': config['owner_login']})
        response = connection.getresponse()
        if response.status != 200:
            return {'probe': 'API_INVALID'}
        raw = response.read(65537)
        if len(raw) > 65536:
            return {'probe': 'API_INVALID'}
        result = json.loads(raw)
        return result if isinstance(result, dict) else {'probe': 'API_INVALID'}
    except (OSError, http.client.HTTPException):
        return {'probe': 'API_UNAVAILABLE'}
    except (ValueError, UnicodeError):
        return {'probe': 'API_INVALID'}
    finally:
        connection.close()


def inspect_environment(root):
    if os.name != 'nt': return None
    environment = dict(os.environ)
    shell = Path(os.environ.get('SystemRoot', r'C:\Windows'))/'System32/WindowsPowerShell/v1.0/powershell.exe'
    # Match the 5.1 helper's built-ins; inherited/registry PowerShell 7 modules
    # can prevent Security/CIM/ScheduledTasks auto-loading in this child.
    environment['PSModulePath'] = str(shell.parent/'Modules')
    result = subprocess.run([str(shell), '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
                             '-File', str(Path(root)/'inspect_server_environment.ps1')],
        capture_output=True, timeout=15, env=environment, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if result.returncode or len(result.stdout) > 65536: return None
    value = json.loads(result.stdout.decode('utf-8-sig'))
    return value if value.get('contract') == 'chronos.server_environment.v1' else None


def _broker_observation(task, now, probe=None):
    from broker_monitor import LABELS, observe_broker, pipeline_in_flight

    checking = False
    try:
        codes = (probe or observe_broker)(task=task, now=now)
        if probe is None:
            from broker_backup_monitor import observe as observe_backup
            codes.update(observe_backup(now=now))
            checking = bool(pipeline_in_flight(task=task, now=now))
        if (not isinstance(codes, dict) or any(code not in LABELS or level not in ('warning', 'critical')
                                               for code, level in codes.items())):
            raise ValueError('Invalid broker monitor diagnostics')
    except (OSError, ValueError, TypeError, KeyError):
        codes = {'BROKER_COLLECTION_UNVERIFIED': 'warning'}
        checking = False
    result = {'issues': [{'code': code, 'severity': level, 'label': LABELS[code]}
                         for code, level in sorted(codes.items())]}
    if checking:
        result['pipeline_checking'] = True
    return result


def observe(root=ROOT, *, api_probe=probe_api, environment_probe=inspect_environment, now=None, broker_probe=None):
    import server_runtime
    root = Path(root)
    config = server_runtime.load(root/'chronos.server.local.json')
    expected = expected_identity(root, config)
    issues = {}
    def add(code, severity='warning'):
        issues[code] = {'code': code, 'severity': severity, 'label': LABELS[code]}
    if not Path(config['db_path']).is_file(): add('STORAGE_UNAVAILABLE', 'critical')
    health = api_probe(config)
    if not isinstance(health, dict): health = {'probe': 'API_INVALID'}
    if health.get('probe') in {'API_UNAVAILABLE', 'API_INVALID'}:
        add(health['probe'], 'critical')
    elif health.get('service') != 'chronos.platform.api.v1' or type(health.get('writes_enabled')) is not bool:
        add('API_INVALID', 'critical')
    elif health['writes_enabled'] is not config['writes_enabled']:
        add('AUTHORITY_MISMATCH', 'critical')
    else:
        identity = health.get('runtime')
        if identity is None:
            add('RUNTIME_UPGRADE_PENDING')
        elif (not isinstance(identity, dict) or identity.get('contract') != IDENTITY_CONTRACT
              or any(identity.get(key) != value for key, value in expected.items())):
            add('IDENTITY_MISMATCH', 'critical')
        if config['writes_enabled'] and health.get('write_admission', {}).get('allowed') is not True:
            add('BACKUP_NOT_READY', 'critical')
    try:
        environment = environment_probe(root)
    except (OSError, ValueError, subprocess.SubprocessError):
        environment = None
    mode = 'UNVERIFIED'
    if environment is None:
        add('ENVIRONMENT_UNVERIFIED')
    else:
        if environment.get('vpn_service_running') is not True: add('VPN_SERVICE_UNAVAILABLE', 'critical')
        if environment.get('vpn_service_automatic') is not True or environment.get('kst_timezone') is not True:
            add('VPN_STARTUP_UNVERIFIED', 'critical')
        tasks = environment.get('tasks', [])
        installed = [task for task in tasks if task.get('present') is True]
        complete = len(tasks) == 4 and {task.get('role') for task in tasks} == {'SERVER', 'COLLECTOR', 'BACKUP', 'MONITOR'}
        if not installed or not complete or any(not task.get('present') for task in tasks):
            add('UNATTENDED_PENDING')
            mode = 'LOGIN_DEPENDENT_OR_INCOMPLETE'
        else:
            mode = 'SCHEDULED_NOT_CERTIFIED'
        if any(task.get('bound') is not True for task in installed): add('TASK_MISMATCH', 'critical')
        if any(task.get('state') == 'Disabled' or (task.get('role') == 'SERVER' and task.get('state') != 'Running')
               or (task.get('state') != 'Running' and task.get('last_result') not in (0, 267011)) for task in installed):
            add('TASK_FAILED', 'critical')  # 267011 is "has not yet run"; it is not success certification.
        if installed and any(task.get('state') != 'Disabled' for task in environment.get('legacy', [])):
            add('LEGACY_CONFLICT', 'critical')
    stamp = now or _now()
    result = {'contract': CONTRACT, 'observed_at': stamp.isoformat(), 'issues': issues, 'startup_mode': mode,
            'database_content_verified': False, 'vpn_network_verified': False, 'unattended_certified': False,
            'rpo_certified': False, 'notifications_sent': False}
    if environment is not None and isinstance(environment.get('broker_task'), dict):
        result['broker'] = _broker_observation(environment['broker_task'], stamp, broker_probe)
    return result


def advance(previous, observation):
    """One atomic state contains the durable event outbox. Stable problems do not repeat events."""
    if previous is None:
        previous = {'contract': CONTRACT, 'active': {}, 'counts': {}, 'events': []}
    else:
        validate_state(previous)
    if 'observed_at' in previous and datetime.fromisoformat(observation['observed_at']) < datetime.fromisoformat(previous['observed_at']):
        raise ValueError('Observer clock moved backwards; previous evidence preserved')
    codes, old = observation['issues'], previous['active']
    counts = {code: min(previous['counts'].get(code, 0)+1, 10000) for code in codes}
    active = {code: info for code, info in codes.items() if counts[code] >= (2 if code == 'API_UNAVAILABLE' else 1)}
    events = list(previous['events'])
    for code in sorted(set(active) | set(old)):
        if active.get(code) == old.get(code): continue
        info = active.get(code) or old[code]
        events.append({'event_id': str(uuid.uuid4()), 'code': code, 'severity': info['severity'],
                       'event': 'OPEN' if code in active else 'RECOVERED', 'observed_at': observation['observed_at']})
    if len(events) > MAX_EVENTS:
        raise ValueError('Local notification outbox full; preserve old evidence, do not discard events')
    return {**observation, 'active': active, 'counts': counts, 'events': events,
            'pending': [code for code in codes if code not in active],
            'status': 'ACTION_REQUIRED' if any(i['severity'] == 'critical' for i in active.values()) else 'ATTENTION' if active or codes else 'OBSERVED_OK'}


def validate_state(value):
    if (not isinstance(value, dict) or value.get('contract') != CONTRACT
            or not isinstance(value.get('active'), dict) or not isinstance(value.get('counts'), dict)
            or not isinstance(value.get('events'), list) or len(value['events']) > MAX_EVENTS
            or any(code not in LABELS or type(count) is not int or not 0 <= count <= 10000 for code, count in value['counts'].items())
            or any(code not in LABELS or not isinstance(info, dict) or info != {'code': code, 'severity': info.get('severity'), 'label': LABELS[code]}
                   or info.get('severity') not in ('warning', 'critical') for code, info in value['active'].items())):
        raise ValueError('Invalid monitor state; original evidence preserved')
    if (value.get('status') not in ('ACTION_REQUIRED', 'ATTENTION', 'OBSERVED_OK')
            or not isinstance(value.get('observed_at'), str)
            or datetime.fromisoformat(value['observed_at']).utcoffset() is None
            or not isinstance(value.get('pending'), list)
            or any(code not in value['counts'] or code in value['active'] for code in value['pending'])
            or not set(value['active']) <= set(value['counts'])):
        raise ValueError('Incomplete monitor state')
    expected = 'ACTION_REQUIRED' if any(info['severity'] == 'critical' for info in value['active'].values()) else 'ATTENTION' if value['counts'] else 'OBSERVED_OK'
    if value['status'] != expected:
        raise ValueError('Conflicting monitor summary')
    event_ids = set()
    for event in value['events']:
        if (not isinstance(event, dict) or set(event) != {'event_id', 'code', 'severity', 'event', 'observed_at'}
                or event.get('code') not in LABELS or event.get('severity') not in ('warning', 'critical')
                or event.get('event') not in ('OPEN', 'RECOVERED')
                or str(uuid.UUID(event['event_id'])) != event['event_id']
                or datetime.fromisoformat(event['observed_at']).utcoffset() is None):
            raise ValueError('Invalid observer event')
        if event['event_id'] in event_ids: raise ValueError('Duplicate observer event')
        event_ids.add(event['event_id'])


def persist(observation, root=ROOT):
    from collect_runtime import _file_lock
    directory = Path(root)/'logs/server_monitor'
    if not directory.resolve().is_relative_to((Path(root)/'logs').resolve()):
        raise ValueError('Monitor directory escaped local logs')
    path = directory/'state.json'
    with _file_lock(directory/'observer.lock', wait=False):
        previous = _read(path) if path.exists() else None
        value = advance(previous, observation)
        if len(json.dumps(value, ensure_ascii=False, allow_nan=False).encode('utf-8')) > 2*1024*1024:
            raise ValueError('Monitor state size limit; previous evidence preserved')
        atomic_json(path, value)
    return value


def read_status(root=None, *, now=None):
    root = Path(root or ROOT)
    try:
        value = _read(Path(root)/'logs/server_monitor/state.json')
        validate_state(value)
        age = ((now or _now())-datetime.fromisoformat(value['observed_at'])).total_seconds()
        if not 0 <= age <= MAX_AGE_SECONDS:
            return {'state': 'STALE', 'message': '감시 결과가 오래됐거나 시각 확인이 필요합니다.', 'age_seconds': round(age, 1)}
        # Never return raw command lines, owner/config, paths or the notification outbox to the UI.
        return {'state': value['status'], 'observed_at': value['observed_at'], 'age_seconds': round(age, 1),
                'startup_mode': value['startup_mode'], 'issues': list(value['active'].values()), 'pending_count': len(value['pending']),
                'unattended_certified': False, 'rpo_certified': False, 'notifications_sent': False}
    except FileNotFoundError:
        return {'state': 'UNAVAILABLE', 'message': '정기 감시가 아직 연결되지 않았습니다.'}
    except (OSError, ValueError, TypeError, KeyError):
        return {'state': 'INVALID', 'message': '감시 기록의 형식·권한 확인이 필요합니다.'}


def read_broker_status(root=None, *, now=None):
    """Read broker diagnostics without mixing them into general notifications or ACK health."""
    from broker_monitor import LABELS

    try:
        value = _read(Path(root or ROOT)/'logs/server_monitor/state.json')
        validate_state(value)
        observed = datetime.fromisoformat(value['observed_at'])
        age = ((now or _now())-observed).total_seconds()
        if not 0 <= age <= MAX_AGE_SECONDS:
            return {'state': 'STALE', 'issues': []}
        broker = value.get('broker')
        if broker is None:
            return {'state': 'UNAVAILABLE', 'issues': []}
        issues = broker['issues']
        checking = broker.get('pipeline_checking', False)
        if (type(issues) is not list or len(issues) > len(LABELS)
                or type(checking) is not bool
                or any(info != {'code': info['code'], 'label': LABELS[info['code']], 'severity': info['severity']}
                       or info['severity'] not in ('warning', 'critical') for info in issues)):
            raise ValueError('Invalid broker monitor state')
        result = {'state': 'ATTENTION' if issues else 'OBSERVED_OK', 'issues': issues,
                  'observed_at': observed.isoformat()}
        if checking:
            result['pipeline_checking'] = True
        return result
    except FileNotFoundError:
        return {'state': 'UNAVAILABLE', 'issues': []}
    except (OSError, ValueError, TypeError, KeyError):
        return {'state': 'INVALID', 'issues': []}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--check', action='store_true')
    modes.add_argument('--apply', action='store_true')
    args = parser.parse_args(argv)
    try:
        if not args.check and not args.apply:
            value = {'plan': 'localhost/storage/Windows-task observation + local state/outbox', 'writes': False, 'probes_executed': False, 'tasks_changed': False, 'notifications_sent': False}
        else:
            observation = observe()
            value = persist(observation) if args.apply else observation
        print(json.dumps(value, ensure_ascii=False))
        return 0
    except Exception:
        print(json.dumps({'ok': False, 'reason': 'MONITOR_FAILED', 'notifications_sent': False}))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())

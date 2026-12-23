"""Explicit phone delivery worker; default is offline plan. No DB or task mutation.

Provider acceptance is not phone receipt. Uncertain delivery never auto-retries.
The opted-in portfolio route also sends bounded ticker weight alerts.
"""
from datetime import datetime, timedelta, timezone
import argparse
import hashlib
import http.client
import json
import math
import os
from pathlib import Path
import re
import stat
import uuid

from broker_monitor import LABELS as BROKER_LABELS
from collect_runtime import _file_lock
from server_lifecycle import atomic_json
import server_monitor as monitor

ROOT = Path(__file__).resolve().parent
CONTRACT = 'chronos.notifications.v1'
BROKER_CONTRACT = 'chronos.broker_notifications.v1'
RISK_CONTRACT = 'chronos.portfolio_risk_notifications.v1'
BROKER_GROUP_KIND = 'BROKER_GROUP'
BROKER_PROFILE_NAME = 'broker-notifications.json'
RISK_PROFILE_NAME = 'portfolio-risk-notifications.json'
RISK_EVENT = 'PORTFOLIO_TRIM_REVIEW'
MAX_ENTRIES = 10000
MAX_BYTES = 8 * 1024 * 1024
STATUSES = {'WAITING', 'INFLIGHT', 'ACCEPTED', 'RETRY', 'REJECTED', 'UNKNOWN', 'ACKNOWLEDGED', 'FILTERED'}
LABELS = {**monitor.LABELS, 'MONITOR_UNAVAILABLE': '정기 감시 기록이 없거나 읽을 수 없음',
          'MONITOR_STALE': '정기 감시 기록 갱신이 중단됨'}
_BROKER_GROUP_LABELS = {
    'broker_pipeline': '증권사 수집·원장',
    'broker_backup': '증권사 외부 백업',
}
_UNVERIFIED_LEDGER_REVIEW_BLOCKERS = frozenset((
    'BROKER_LEDGER_PENDING', 'BROKER_PIPELINE_UNVERIFIED',
    'BROKER_COLLECTION_UNVERIFIED', 'BROKER_REVIEW_UNVERIFIED', 'BROKER_REVIEW_STALE',
))
_UNVERIFIED_LEDGER_PENDING_BLOCKERS = frozenset((
    'BROKER_PIPELINE_UNVERIFIED', 'BROKER_COLLECTION_UNVERIFIED', 'BROKER_REVIEW_UNVERIFIED',
))
_UNVERIFIED_COLLECTION_BLOCKERS = frozenset((
    'BROKER_COLLECTION_UNVERIFIED', 'BROKER_TASK_NOT_READY',
))
_UNVERIFIED_PIPELINE_BLOCKERS = frozenset((
    'BROKER_PIPELINE_UNVERIFIED', 'BROKER_COLLECTION_UNVERIFIED',
))
_PIPELINE_STATUS_CODES = frozenset((
    'BROKER_LEDGER_PENDING', 'BROKER_LEDGER_REVIEW_REQUIRED',
    'BROKER_INTRADAY_INCOMPLETE', 'BROKER_UNCLASSIFIED_ACTIVITY',
    'BROKER_PIPELINE_UNVERIFIED', 'BROKER_REVIEW_STALE',
))
_COLLECTION_SYMPTOM_CODES = frozenset((
    'BROKER_MERITZ_COLLECTION_INCOMPLETE', 'BROKER_TOSS_COLLECTION_INCOMPLETE',
    'BROKER_MERITZ_HISTORY_GAP', 'BROKER_TOSS_HISTORY_GAP', 'BROKER_INTRADAY_INCOMPLETE',
))


def _broker_group(code):
    return 'broker_backup' if code.startswith('BROKER_BACKUP_') else 'broker_pipeline'


def _broker_clear_unverified(code, active_codes, *, pipeline_checking=False):
    if pipeline_checking and code in _PIPELINE_STATUS_CODES:
        return True
    if code == 'BROKER_LEDGER_REVIEW_REQUIRED':
        return bool(_UNVERIFIED_LEDGER_REVIEW_BLOCKERS & active_codes)
    if code == 'BROKER_LEDGER_PENDING':
        return bool(_UNVERIFIED_LEDGER_PENDING_BLOCKERS & active_codes)
    if code in {'BROKER_INTRADAY_INCOMPLETE', 'BROKER_UNCLASSIFIED_ACTIVITY'}:
        return bool((_UNVERIFIED_PIPELINE_BLOCKERS | _UNVERIFIED_COLLECTION_BLOCKERS) & active_codes)
    if code in _COLLECTION_SYMPTOM_CODES:
        return bool(_UNVERIFIED_COLLECTION_BLOCKERS & active_codes)
    return False


def _severity_rank(severity):
    return 0 if severity == 'critical' else 1


def _severity_tag(severity):
    return '[긴급]' if severity == 'critical' else '[주의]'


def instant(value):
    result = datetime.fromisoformat(value)
    if result.utcoffset() is None:
        raise ValueError('Aware time required')
    return result.astimezone(timezone.utc)


def now_utc():
    return datetime.now(timezone.utc)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                    separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def validate_config(value):
    fields = {'schema_version', 'enabled', 'telegram_token', 'telegram_chat_id', 'include_warnings', 'heartbeat_uuid'}
    if (not isinstance(value, dict) or set(value) != fields or type(value['schema_version']) is not int
            or value['schema_version'] != 1 or type(value['enabled']) is not bool
            or type(value['include_warnings']) is not bool
            or not isinstance(value['telegram_token'], str)
            or not re.fullmatch(r'[0-9]{5,20}:[A-Za-z0-9_-]{20,100}', value['telegram_token'])
            or type(value['telegram_chat_id']) is not int or not 0 < value['telegram_chat_id'] < 2**52):
        raise ValueError('Private bot and positive private-chat ID required')
    identifier = value['heartbeat_uuid']
    if identifier is not None and (not isinstance(identifier, str) or str(uuid.UUID(identifier)) != identifier):
        raise ValueError('Canonical external heartbeat UUID required')
    return value


def load_config(path):
    path = Path(path)
    if not path.is_absolute() or any(p.is_symlink() or p.is_junction() for p in (path, *path.parents)):
        raise ValueError('Existing absolute private file required')
    # Check both directory and file. A protected parent alone does not prove
    # that a pre-existing child's DACL was not widened independently.
    from setup_drive_credentials import private_directory
    private_directory(path.parent)
    private_directory(path)
    return validate_config(monitor._read(path, 16384))


def _load_route_profile(config_path, config, profile_name):
    """A separate protected approval for the exact existing private recipient."""
    path = Path(config_path).with_name(profile_name)
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if (not path.is_absolute() or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or any(p.is_symlink() or p.is_junction() for p in (path, *path.parents))):
        raise ValueError('Protected notification route profile required')
    from setup_drive_credentials import private_directory
    private_directory(path.parent)
    private_directory(path)
    value = monitor._read(path, 4096)
    after = path.lstat()
    if (any(getattr(info, name) != getattr(after, name)
            for name in ('st_dev', 'st_ino', 'st_mode', 'st_nlink', 'st_size', 'st_mtime_ns'))
            or not isinstance(value, dict)
            or set(value) != {'schema_version', 'enabled', 'base_config_sha256'}
            or type(value['schema_version']) is not int or value['schema_version'] != 1
            or type(value['enabled']) is not bool or value['base_config_sha256'] != digest(config)):
        raise ValueError('Notification route profile differs from reviewed recipient')
    return value


def load_broker_profile(config_path, config):
    return _load_route_profile(config_path, config, BROKER_PROFILE_NAME)


def load_risk_profile(config_path, config):
    return _load_route_profile(config_path, config, RISK_PROFILE_NAME)


def validate_broker_group(payload):
    fields = {'kind', 'group', 'event_id', 'code', 'severity', 'event', 'observed_at',
              'events', 'active', 'unverified_cleared'}
    if (not isinstance(payload, dict) or set(payload) != fields
            or payload['kind'] != BROKER_GROUP_KIND
            or payload['group'] not in _BROKER_GROUP_LABELS
            or payload['code'] not in BROKER_LABELS
            or payload['severity'] not in {'warning', 'critical'}
            or payload['event'] not in {'OPEN', 'RECOVERED', 'PARTIAL_RECOVERED', 'STATE_CHANGED'}
            or str(uuid.UUID(payload['event_id'])) != payload['event_id']
            or not isinstance(payload['events'], list) or not 1 <= len(payload['events']) <= len(BROKER_LABELS)
            or not isinstance(payload['active'], list) or len(payload['active']) > len(BROKER_LABELS)
            or not isinstance(payload['unverified_cleared'], list)):
        raise ValueError('Invalid broker group notification')
    instant(payload['observed_at'])
    seen_ids, seen_active = set(), set()
    for item in payload['events']:
        validate_event(item, broker=True)
        if (item['event_id'] in seen_ids or item['observed_at'] != payload['observed_at']
                or _broker_group(item['code']) != payload['group']):
            raise ValueError('Conflicting broker group event')
        seen_ids.add(item['event_id'])
    if payload['event_id'] not in seen_ids:
        raise ValueError('Missing primary broker group event')
    for item in payload['active']:
        if (not isinstance(item, dict) or set(item) != {'code', 'severity'}
                or item['code'] not in BROKER_LABELS or item['code'] in seen_active
                or _broker_group(item['code']) != payload['group']
                or item['severity'] not in {'warning', 'critical'}):
            raise ValueError('Invalid broker group active state')
        seen_active.add(item['code'])
    cleared_codes = {item['code'] for item in payload['events'] if item['event'] == 'RECOVERED'}
    if (len(set(payload['unverified_cleared'])) != len(payload['unverified_cleared'])
            or not set(payload['unverified_cleared']) <= cleared_codes):
        raise ValueError('Invalid unverified cleared list')


def render_broker_group(payload, *, sent_at=None):
    validate_broker_group(payload)
    stamp = instant(payload['observed_at']).astimezone(timezone(timedelta(hours=9))).strftime('%Y-%m-%d %H:%M:%S KST')
    delayed = ''
    if sent_at is not None and (instant(sent_at) - instant(payload['observed_at'])).total_seconds() > 600:
        delivered = instant(sent_at).astimezone(timezone(timedelta(hours=9))).strftime('%Y-%m-%d %H:%M:%S KST')
        delayed = f'\n지연 전달 · 전송 {delivered}'
    unverified_set = set(payload['unverified_cleared'])
    opened = sorted((item for item in payload['events'] if item['event'] == 'OPEN'),
                    key=lambda item: (_severity_rank(item['severity']), item['code']))
    resolved = sorted((item for item in payload['events']
                       if item['event'] == 'RECOVERED' and item['code'] not in unverified_set),
                      key=lambda item: (_severity_rank(item['severity']), item['code']))
    unverified = sorted((item for item in payload['events']
                         if item['event'] == 'RECOVERED' and item['code'] in unverified_set),
                        key=lambda item: (_severity_rank(item['severity']), item['code']))
    active = sorted(payload['active'], key=lambda item: (_severity_rank(item['severity']), item['code']))
    opened_codes = {item['code'] for item in opened}
    still_active = [item for item in active if item['code'] not in opened_codes]
    domain = _BROKER_GROUP_LABELS[payload['group']]
    if opened:
        prefix = '긴급 장애·확인 필요' if any(item['severity'] == 'critical' for item in opened) else '장애·확인 필요'
        header = f'크로노스 {domain} {prefix}'
    elif resolved and active:
        header = f'크로노스 {domain} 부분 복구 (남은 문제 있음)'
    elif resolved and not unverified:
        header = f'크로노스 {domain} 전체 복구'
    else:
        header = f'크로노스 {domain} 확인 중 (복구 미확인)'
    lines = [header]
    if opened:
        lines.append(f'[발생·악화 {len(opened)}건]')
        for item in opened:
            lines.append(f"- {_severity_tag(item['severity'])} {BROKER_LABELS[item['code']]}")
    if resolved:
        lines.append(f'[복구 확인 {len(resolved)}건]')
        for item in resolved:
            lines.append(f"- {BROKER_LABELS[item['code']]}")
    if unverified:
        if not active:
            lines.append(f'[확인 중 · 복구 아님 {len(unverified)}건]')
            for item in unverified:
                lines.append(f"- {BROKER_LABELS[item['code']]} (수집·원장 확인서 갱신 확인 중)")
        else:
            lines.append(f'[미확인 전환 · 복구 아님 {len(unverified)}건]')
            for item in unverified:
                lines.append(f"- {BROKER_LABELS[item['code']]} (해소 증거 없음)")
    if opened and still_active:
        lines.append(f'[진행 중 문제 {len(still_active)}건]')
        for item in still_active:
            lines.append(f"- {_severity_tag(item['severity'])} {BROKER_LABELS[item['code']]}")
    elif not opened and active:
        lines.append(f'[남은 문제 · 미해소 {len(active)}건]')
        for item in active:
            lines.append(f"- {_severity_tag(item['severity'])} {BROKER_LABELS[item['code']]}")
    extra_count = len(payload['events']) - 1
    suffix = f' 외 {extra_count}건' if extra_count else ''
    lines.append(f'발생 {stamp}{delayed}')
    lines.append(f"사건 {payload['event_id']}{suffix}")
    return '\n'.join(lines)


def render(event,*,sent_at=None):
    if isinstance(event, dict) and event.get('kind') == BROKER_GROUP_KIND:
        return render_broker_group(event, sent_at=sent_at)
    broker = isinstance(event, dict) and event.get('code') in BROKER_LABELS
    risk = isinstance(event, dict) and event.get('code') == RISK_EVENT
    validate_event(event, broker=broker, risk=risk)
    labels = BROKER_LABELS if broker else LABELS
    phase = '장애·확인 필요' if event['event'] == 'OPEN' else '복구'
    stamp = instant(event['observed_at']).astimezone(timezone(timedelta(hours=9))).strftime('%Y-%m-%d %H:%M:%S KST')
    delayed=''
    if sent_at is not None and (instant(sent_at)-instant(event['observed_at'])).total_seconds()>600:
        delivered=instant(sent_at).astimezone(timezone(timedelta(hours=9))).strftime('%Y-%m-%d %H:%M:%S KST')
        delayed=f'\n지연 전달 · 전송 {delivered}'
    if risk:
        from analyzers.portfolio_trim import BASIS_LABEL

        evidence = event.get("evidence")
        detail = (
            f"\n{BASIS_LABEL}\n{evidence['reason']}\n완료 QQQ 세션 {evidence['price_as_of']}"
            if evidence else ""
        )
        return (
            f"크로노스 비중 축소 검토\n{event['ticker']} {event['current_pct']:.2f}% · "
            f"실효 상한 {event['limit_pct']:.2f}%{detail}\n기준 {stamp}{delayed}\n"
            f"사건 {event['event_id']}"
        )
    return f"크로노스 {phase}\n{labels[event['code']]}\n발생 {stamp}{delayed}\n사건 {event['event_id']}"


def _valid_trim_ticker(ticker):
    return isinstance(ticker, str) and re.fullmatch(r'[A-Z0-9][A-Z0-9.\-]{0,19}', ticker) is not None


def _valid_trim_alert(alert):
    fields = {'ticker', 'current_pct', 'limit_pct'}
    if (not isinstance(alert, dict) or set(alert) not in (fields, fields | {'evidence'})
            or not _valid_trim_ticker(alert['ticker'])):
        return False
    if 'evidence' in alert:
        evidence = alert['evidence']
        if (not isinstance(evidence, dict) or set(evidence) != {'reason', 'price_as_of', 'judgment_sha256'}
                or not isinstance(evidence['reason'], str) or not 0 < len(evidence['reason']) <= 200
                or not isinstance(evidence['price_as_of'], str)
                or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', evidence['price_as_of'])
                or not isinstance(evidence['judgment_sha256'], str)
                or not re.fullmatch(r'[0-9a-f]{64}', evidence['judgment_sha256'])):
            return False
    current, limit = alert['current_pct'], alert['limit_pct']
    return (type(current) in (int, float) and type(limit) in (int, float)
            and 0 <= limit < current <= 100 and math.isfinite(current) and math.isfinite(limit))


def validate_event(event, *, broker=False, risk=False):
    labels = BROKER_LABELS if broker else LABELS
    common_fields = {'event_id', 'code', 'severity', 'event', 'observed_at'}
    risk_fields = {'ticker', 'current_pct', 'limit_pct'}
    required = common_fields | risk_fields if risk else common_fields
    optional = {'evidence'} if risk else set()
    if (not isinstance(event, dict) or not required <= set(event) <= required | optional
            or event['code'] not in ({RISK_EVENT} if risk else labels)
            or event['event'] not in ({'OPEN'} if risk else {'OPEN', 'RECOVERED'})
            or event['severity'] not in {'warning', 'critical'}
            or str(uuid.UUID(event['event_id'])) != event['event_id']):
        raise ValueError('Invalid diagnostic event')
    if risk and (event['severity'] != 'warning'
                 or not _valid_trim_alert({k: event[k] for k in (risk_fields | optional) & event.keys()})):
        raise ValueError('Invalid portfolio risk event')
    instant(event['observed_at'])


def request(host, path, body=None):
    """Pinned hosts, ordinary TLS verification, no proxy/redirect/retry/log body."""
    if host not in {'api.telegram.org', 'hc-ping.com'}:
        raise ValueError('Unsupported notification host')
    connection = http.client.HTTPSConnection(host, timeout=5)
    try:
        connection.request('POST' if body is not None else 'GET', path, body=body,
                           headers={'Content-Type': 'application/json'} if body is not None else {})
        response = connection.getresponse()
        raw = response.read(65537)
        if len(raw) > 65536:
            return 0, b''
        return response.status, raw
    finally:
        connection.close()


def telegram(config, event, *, transport=request):
    body = json.dumps({'chat_id': config['telegram_chat_id'], 'text': render(event,sent_at=now_utc().isoformat()),
                       'protect_content': False, 'link_preview_options': {'is_disabled': True},
                       'allow_paid_broadcast': False}, ensure_ascii=False).encode()
    try:
        status, raw = transport('api.telegram.org', '/bot'+config['telegram_token']+'/sendMessage', body)
        value = json.loads(raw)
        result = value.get('result', {})
        if (status == 200 and value.get('ok') is True and isinstance(result, dict)
                and type(result.get('message_id')) is int and result['message_id'] > 0
                and type(result.get('chat', {}).get('id')) is int
                and result.get('chat', {}).get('id') == config['telegram_chat_id']
                and result.get('chat', {}).get('type') == 'private'):
            return {'status': 'ACCEPTED', 'message_id': result['message_id'], 'retry_seconds': None}
        if status == 429 and value.get('ok') is False and value.get('error_code') == 429:
            delay = value.get('parameters', {}).get('retry_after')
            if type(delay) is int and 1 <= delay <= 86400:
                return {'status': 'RETRY', 'message_id': None, 'retry_seconds': max(60, delay)}
        if status in {400, 401, 403, 404} and value.get('ok') is False and value.get('error_code') == status:
            return {'status': 'REJECTED', 'message_id': None, 'retry_seconds': None}
    except Exception:
        pass  # Exception/provider descriptions may contain token or message data.
    return {'status': 'UNKNOWN', 'message_id': None, 'retry_seconds': None}


def heartbeat(config, *, transport=request):
    try:
        status, raw = transport('hc-ping.com', '/'+config['heartbeat_uuid'])
        # Healthchecks also returns HTTP 200 for unknown/rate-limited UUIDs.
        return status == 200 and raw == b'OK'
    except Exception:
        return False


def _paths(root, *, broker=False, risk=False):
    root = Path(root).resolve()
    name = 'server_portfolio_risk_notifications' if risk else (
        'server_broker_notifications' if broker else 'server_notifications')
    directory = root/'logs'/name
    if any(p.is_symlink() or p.is_junction() for p in (directory, directory.parent)):
        raise ValueError('Linked notification diagnostics')
    return directory, directory/'state.json'


def validate_state(value, *, broker=False, risk=False):
    fields = {'contract', 'binding', 'updated_at', 'entries', 'last_attempt_at'}
    if risk:
        fields |= {'observed_at', 'observation_sha256', 'active'}
    else:
        fields |= {'observed_at'} if broker else {'monitor_problem', 'heartbeat'}
    contract = RISK_CONTRACT if risk else BROKER_CONTRACT if broker else CONTRACT
    statuses = STATUSES | {'SUPERSEDED'} if risk else STATUSES
    if (not isinstance(value, dict) or set(value) != fields
            or value['contract'] != contract
            or not re.fullmatch('[0-9a-f]{64}', value['binding'])
            or not isinstance(value['entries'], dict) or len(value['entries']) > MAX_ENTRIES):
        raise ValueError('Invalid notification evidence')
    checked = instant(value['updated_at'])
    if value['last_attempt_at'] is not None and instant(value['last_attempt_at']) > checked:
        raise ValueError('Future network attempt')
    sequences = set()
    for identifier, entry in value['entries'].items():
        if (not isinstance(entry, dict) or set(entry) != {'event', 'status', 'attempts', 'next_at', 'message_id', 'resolved_at', 'sequence'}
                or entry['status'] not in statuses or type(entry['attempts']) is not int or not 0 <= entry['attempts'] <= 10000):
            raise ValueError('Invalid delivery evidence')
        if type(entry['sequence']) is not int or not 0 <= entry['sequence'] < len(value['entries']) or entry['sequence'] in sequences:
            raise ValueError('Invalid delivery sequence')
        sequences.add(entry['sequence'])
        if entry['status'] in {'INFLIGHT', 'ACCEPTED', 'RETRY', 'REJECTED', 'UNKNOWN'} and entry['attempts'] == 0:
            raise ValueError('Missing delivery attempt')
        if entry['status'] == 'FILTERED' and entry['attempts'] != 0:
            raise ValueError('Conflicting filter evidence')
        validate_event(entry['event'], broker=broker, risk=risk)
        if identifier != entry['event']['event_id'] or instant(entry['event']['observed_at']) > checked:
            raise ValueError('Conflicting delivery event')
        if entry['status'] == 'ACCEPTED' and (type(entry['message_id']) is not int or entry['message_id'] <= 0):
            raise ValueError('Missing provider acceptance')
        if entry['status'] != 'ACCEPTED' and entry['message_id'] is not None:
            raise ValueError('Conflicting provider acceptance')
        if (entry['status'] == 'RETRY') != (entry['next_at'] is not None):
            raise ValueError('Conflicting retry evidence')
        if entry['next_at'] is not None: instant(entry['next_at'])
        if (entry['status'] == 'ACKNOWLEDGED') != (entry['resolved_at'] is not None):
            raise ValueError('Missing operator acknowledgement')
        if entry['resolved_at'] is not None and instant(entry['resolved_at']) > checked:
            raise ValueError('Future operator acknowledgement')
    if risk or broker:
        observed = instant(value['observed_at'])
        if observed > checked or any(instant(e['event']['observed_at']) > observed for e in value['entries'].values()):
            raise ValueError('Future notification observation')
        if risk:
            active = value['active']
            if (not re.fullmatch('[0-9a-f]{64}', value['observation_sha256'])
                    or not isinstance(active, dict) or len(active) > MAX_ENTRIES
                    or any(not isinstance(identifier, str) or identifier not in value['entries']
                           or value['entries'][identifier]['event']['ticker'] != ticker
                           or value['entries'][identifier]['status'] == 'SUPERSEDED'
                           for ticker, identifier in active.items())
                    or any(entry['status'] in {'WAITING', 'RETRY', 'INFLIGHT'} and active.get(
                        entry['event']['ticker']) != identifier for identifier, entry in value['entries'].items())):
                raise ValueError('Conflicting portfolio risk episodes')
        return
    if value['monitor_problem'] not in {None, 'MONITOR_UNAVAILABLE', 'MONITOR_STALE'}:
        raise ValueError('Invalid notification evidence')
    hb = value['heartbeat']
    if (not isinstance(hb, dict) or set(hb) != {'status', 'checked_at'}
            or hb['status'] not in {'NOT_CONFIGURED', 'WITHHELD', 'ACCEPTED', 'FAILED'}):
        raise ValueError('Invalid heartbeat evidence')
    if hb['checked_at'] is not None and instant(hb['checked_at']) > checked:
        raise ValueError('Future heartbeat')


def _save(path, state):
    contract = state.get('contract')
    validate_state(state, broker=contract == BROKER_CONTRACT, risk=contract == RISK_CONTRACT)
    if len(json.dumps(state, ensure_ascii=False).encode()) > MAX_BYTES:
        raise ValueError('Notification evidence full; preserve original')
    atomic_json(path, state)


def _entry(event, sequence, status='WAITING'):
    return {'event': event, 'sequence': sequence, 'status': status, 'attempts': 0, 'next_at': None, 'message_id': None, 'resolved_at': None}


def ingest(state, observation, problem, config, now):
    for event in observation.get('events', []):
        validate_event(event)
        if instant(event['observed_at']) > now: raise ValueError('Future monitor event')
        identifier = event['event_id']
        if identifier in state['entries']:
            if state['entries'][identifier]['event'] != event: raise ValueError('Event ID changed')
        else:
            filtered = event['severity'] == 'warning' and not config['include_warnings']
            state['entries'][identifier] = _entry(event, len(state['entries']), 'FILTERED' if filtered else 'WAITING')
    if problem != state['monitor_problem']:
        for code, phase in ((state['monitor_problem'], 'RECOVERED'), (problem, 'OPEN')):
            if code:
                event = {'event_id': str(uuid.uuid4()), 'code': code, 'severity': 'critical', 'event': phase,
                         'observed_at': now.isoformat()}
                state['entries'][event['event_id']] = _entry(event, len(state['entries']))
        state['monitor_problem'] = problem


def observation(root, now):
    try:
        value = monitor._read(Path(root)/'logs/server_monitor/state.json')
        monitor.validate_state(value)
        age = (now-instant(value['observed_at'])).total_seconds()
        return value, None if 0 <= age <= monitor.MAX_AGE_SECONDS else 'MONITOR_STALE'
    except (OSError, ValueError, TypeError, KeyError):
        return {}, 'MONITOR_UNAVAILABLE'


def _delivery_state(previous, config, now, *, broker=False, risk=False):
    if previous is not None:
        validate_state(previous, broker=broker, risk=risk)
        if previous['binding'] != digest(config): raise ValueError('Reviewed recipient/config changed')
        if now < instant(previous['updated_at']): raise ValueError('Notification clock moved backwards')
        for entry in previous['entries'].values():
            # A crash while INFLIGHT could have happened after egress.
            if entry['status'] == 'INFLIGHT':
                entry['status'] = 'UNKNOWN'
        return previous
    contract = RISK_CONTRACT if risk else BROKER_CONTRACT if broker else CONTRACT
    state = {'contract': contract, 'binding': digest(config),
             'updated_at': now.isoformat(), 'entries': {}, 'last_attempt_at': None}
    if risk:
        state['active'] = {}
    elif not broker:
        state.update(monitor_problem=None, heartbeat={'status': 'NOT_CONFIGURED', 'checked_at': None})
    return state


def _dispatch(config, path, state, now, sender, *, preserve_order=False, eligible_tickers=None):
    eligible = sorted((entry for entry in state['entries'].values()
                       if (eligible_tickers is None or entry['event']['ticker'] in eligible_tickers)
                       and (entry['status'] == 'WAITING' or (entry['status'] == 'RETRY'
                           and (preserve_order or instant(entry['next_at']) <= now)))), key=lambda e: e['sequence'])
    recent = state['last_attempt_at'] is not None and (now-instant(state['last_attempt_at'])).total_seconds() < 60
    if not eligible or recent:
        return recent
    entry = eligible[0]
    # A broker recovery must not overtake a rate-limited opening event.
    if entry['status'] == 'RETRY' and instant(entry['next_at']) > now:
        return recent
    if entry['attempts'] >= 10000: raise ValueError('Delivery attempt limit')
    entry.update(status='INFLIGHT', attempts=entry['attempts']+1, next_at=None)
    state['last_attempt_at'] = now.isoformat()
    _save(path, state)  # Must succeed before any egress.
    try:
        result = sender(config, entry['event'])
        if (not isinstance(result, dict) or set(result) != {'status', 'message_id', 'retry_seconds'}
                or result['status'] not in {'ACCEPTED', 'RETRY', 'REJECTED', 'UNKNOWN'}):
            raise ValueError('Invalid sender result')
        if result['status'] == 'ACCEPTED' and (type(result['message_id']) is not int or result['message_id'] <= 0):
            raise ValueError('Invalid provider ID')
        delay = result['retry_seconds']
        if result['status'] == 'RETRY' and (type(delay) is not int or not 60 <= delay <= 86400):
            raise ValueError('Invalid retry delay')
        entry.update(status=result['status'], message_id=result['message_id'],
                     next_at=(now+timedelta(seconds=delay)).isoformat() if result['status'] == 'RETRY' else None)
    except Exception:
        entry.update(status='UNKNOWN', message_id=None, next_at=None)
    _save(path, state)
    return recent


def run(config, *, root=ROOT, now=None, sender=telegram, pinger=heartbeat):
    validate_config(config)
    if config['enabled'] is not True:
        raise ValueError('Notification delivery disabled')
    now = now or now_utc()
    directory, path = _paths(root)
    with _file_lock(directory/'delivery.lock', wait=False):
        previous = monitor._read(path, MAX_BYTES) if path.exists() else None
        state = _delivery_state(previous, config, now)
        value, problem = observation(root, now)
        ingest(state, value, problem, config, now)
        state['updated_at'] = now.isoformat()
        # Max one message per invocation and 60s between attempts, even after restart.
        recent = _dispatch(config, path, state, now, sender)
        # No success ping for stale/missing monitor, critical issues or delivery backlog.
        blocked = any(e['status'] not in {'ACCEPTED', 'ACKNOWLEDGED', 'FILTERED'} for e in state['entries'].values())
        ready = not problem and not value.get('pending') and not any(i['severity'] == 'critical' for i in value.get('active', {}).values()) and not blocked
        state['heartbeat'] = {'status': 'NOT_CONFIGURED' if config['heartbeat_uuid'] is None else 'WITHHELD', 'checked_at': None}
        if config['heartbeat_uuid'] is not None and ready and not recent:
            # Bound the service independently; never send a diagnostic body.
            state['last_attempt_at'] = now.isoformat()
            _save(path, state)
            try:
                accepted = pinger(config) is True
            except Exception:
                accepted = False
            state['heartbeat'] = {'status': 'ACCEPTED' if accepted else 'FAILED', 'checked_at': now.isoformat()}
        _save(path, state)
    return summary(state, now)


def _broker_transitions(state, current, observed, *, pipeline_checking=False):
    active = {}
    for entry in sorted(state['entries'].values(), key=lambda e: e['sequence']):
        event = entry['event']
        code = event['code']
        if event['event'] == 'OPEN' and code not in active:
            active[code] = event['severity']
        elif event['event'] == 'RECOVERED' and active.get(code) == event['severity']:
            active.pop(code)
        else:
            raise ValueError('Conflicting broker incident history')
    effective = dict(current)
    if pipeline_checking:
        # While collection is running and pipeline-status.json is STALE/NOT_REPORTED,
        # do not fabricate a RECOVERED transition for already-open pipeline alerts.
        for code in _PIPELINE_STATUS_CODES:
            if code in active and code not in effective:
                effective[code] = active[code]
    if 'observed_at' in state:
        previous = instant(state['observed_at'])
        if observed < previous or (observed == previous and active.keys() != effective.keys()):
            raise ValueError('Broker observation clock moved backwards or changed')
    for code in sorted(active.keys() ^ effective.keys()):
        phase = 'OPEN' if code in effective else 'RECOVERED'
        event = {'event_id': str(uuid.uuid4()), 'code': code, 'severity': effective.get(code) or active[code],
                 'event': phase, 'observed_at': observed.isoformat()}
        state['entries'][event['event_id']] = _entry(event, len(state['entries']))
    state['observed_at'] = observed.isoformat()


def _broker_active_at(state, observed_at):
    cutoff = instant(observed_at)
    active = {}
    for entry in sorted(state['entries'].values(), key=lambda e: e['sequence']):
        event = entry['event']
        if instant(event['observed_at']) > cutoff:
            break
        code = event['code']
        if event['event'] == 'OPEN':
            active[code] = event['severity']
        else:
            active.pop(code, None)
    return active


def _build_broker_payload(state, batch, group, *, pipeline_checking=False):
    active_all = _broker_active_at(state, batch[0]['event']['observed_at'])
    group_active = {code: sev for code, sev in active_all.items() if _broker_group(code) == group}
    ordered = sorted(
        batch,
        key=lambda e: (
            0 if e['event']['event'] == 'OPEN' else 1,
            _severity_rank(e['event']['severity']),
            e['sequence'],
        ),
    )
    events = [entry['event'] for entry in ordered]
    opened_codes = {item['code'] for item in events if item['event'] == 'OPEN'}
    still_active = {code: sev for code, sev in group_active.items() if code not in opened_codes}
    unverified_cleared = [
        item['code'] for item in events
        if item['event'] == 'RECOVERED' and _broker_clear_unverified(
            item['code'], set(group_active), pipeline_checking=pipeline_checking)
    ]
    resolved_codes = [
        item['code'] for item in events
        if item['event'] == 'RECOVERED' and item['code'] not in unverified_cleared
    ]
    if len(ordered) == 1 and not unverified_cleared:
        single = events[0]
        if (single['event'] == 'OPEN' and not still_active) or (single['event'] == 'RECOVERED' and not group_active):
            return single
    primary = events[0]
    severity = ('critical' if any(item['severity'] == 'critical' for item in events)
                or any(sev == 'critical' for sev in group_active.values()) else 'warning')
    if opened_codes:
        phase = 'OPEN'
    elif resolved_codes and group_active:
        phase = 'PARTIAL_RECOVERED'
    elif resolved_codes and not unverified_cleared:
        phase = 'RECOVERED'
    else:
        phase = 'STATE_CHANGED'
    return {
        'kind': BROKER_GROUP_KIND,
        'group': group,
        'event_id': primary['event_id'],
        'code': primary['code'],
        'severity': severity,
        'event': phase,
        'observed_at': primary['observed_at'],
        'events': events,
        'active': [{'code': code, 'severity': sev}
                   for code, sev in sorted(group_active.items(), key=lambda pair: (_severity_rank(pair[1]), pair[0]))],
        'unverified_cleared': unverified_cleared,
    }


def _dispatch_broker(config, path, state, now, sender, *, pipeline_checking=False):
    eligible = sorted(
        (entry for entry in state['entries'].values()
         if entry['status'] in {'WAITING', 'RETRY'}),
        key=lambda e: e['sequence'],
    )
    recent = state['last_attempt_at'] is not None and (now - instant(state['last_attempt_at'])).total_seconds() < 60
    if not eligible or recent:
        return recent
    # Group by correlation domain; preserve chronological order inside each domain
    # so a recovery never overtakes a rate-limited opening event, while letting an
    # independent critical domain go before a warning-only domain.
    by_group = {}
    for entry in eligible:
        by_group.setdefault(_broker_group(entry['event']['code']), []).append(entry)
    ready_batches = []
    for group, items in by_group.items():
        head = items[0]
        if head['status'] == 'RETRY' and instant(head['next_at']) > now:
            continue
        batch = [
            item for item in items
            if item['event']['observed_at'] == head['event']['observed_at']
            and item['status'] == head['status']
            and (item['status'] == 'WAITING' or instant(item['next_at']) <= now)
        ]
        has_critical = any(item['event']['severity'] == 'critical' for item in batch)
        ready_batches.append((0 if has_critical else 1, head['sequence'], group, batch))
    if not ready_batches:
        return recent
    ready_batches.sort(key=lambda row: (row[0], row[1]))
    _, _, group, batch = ready_batches[0]
    if any(entry['attempts'] >= 10000 for entry in batch):
        raise ValueError('Delivery attempt limit')
    batch_checking = pipeline_checking and batch[0]['event']['observed_at'] == state['observed_at']
    payload = _build_broker_payload(state, batch, group, pipeline_checking=batch_checking)
    for entry in batch:
        entry.update(status='INFLIGHT', attempts=entry['attempts'] + 1, next_at=None)
    state['last_attempt_at'] = now.isoformat()
    _save(path, state)  # Must succeed before any egress.
    try:
        result = sender(config, payload)
        if (not isinstance(result, dict) or set(result) != {'status', 'message_id', 'retry_seconds'}
                or result['status'] not in {'ACCEPTED', 'RETRY', 'REJECTED', 'UNKNOWN'}):
            raise ValueError('Invalid sender result')
        if result['status'] == 'ACCEPTED' and (type(result['message_id']) is not int or result['message_id'] <= 0):
            raise ValueError('Invalid provider ID')
        delay = result['retry_seconds']
        if result['status'] == 'RETRY' and (type(delay) is not int or not 60 <= delay <= 86400):
            raise ValueError('Invalid retry delay')
        next_at = (now + timedelta(seconds=delay)).isoformat() if result['status'] == 'RETRY' else None
        for entry in batch:
            entry.update(status=result['status'], message_id=result['message_id'], next_at=next_at)
    except Exception:
        for entry in batch:
            entry.update(status='UNKNOWN', message_id=None, next_at=None)
    _save(path, state)
    return recent


def run_broker(config, *, root=ROOT, now=None, sender=telegram):
    """Deliver broker transitions independently of the general heartbeat."""
    validate_config(config)
    if config['enabled'] is not True:
        raise ValueError('Notification delivery disabled')
    now = now or now_utc()
    status = monitor.read_broker_status(root, now=now)
    if status['state'] not in {'OBSERVED_OK', 'ATTENTION'}:
        return {'state': 'MONITOR_UNVERIFIED', 'phone_delivery_verified': False}
    observed = instant(status['observed_at'])
    current = {issue['code']: issue['severity'] for issue in status['issues']}
    pipeline_checking = status.get('pipeline_checking', False)
    if (not 0 <= (now-observed).total_seconds() <= monitor.MAX_AGE_SECONDS
            or len(current) != len(status['issues']) or bool(current) != (status['state'] == 'ATTENTION')
            or type(pipeline_checking) is not bool
            or any(code not in BROKER_LABELS or severity not in ('warning', 'critical')
                   for code, severity in current.items())):
        raise ValueError('Invalid broker monitor observation')
    directory, path = _paths(root, broker=True)
    with _file_lock(directory/'delivery.lock', wait=False):
        previous = monitor._read(path, MAX_BYTES) if path.exists() else None
        state = _delivery_state(previous, config, now, broker=True)
        _broker_transitions(state, current, observed, pipeline_checking=pipeline_checking)
        state['updated_at'] = now.isoformat()
        _dispatch_broker(config, path, state, now, sender, pipeline_checking=pipeline_checking)
        _save(path, state)
    return summary(state, now)


def _risk_transitions(state, value, now):
    if (not isinstance(value, dict) or set(value) != {'observed_at', 'breached_tickers', 'alerts'}
            or not isinstance(value['breached_tickers'], list) or len(value['breached_tickers']) > MAX_ENTRIES
            or not isinstance(value['alerts'], list) or len(value['alerts']) > MAX_ENTRIES
            or not all(_valid_trim_ticker(ticker) for ticker in value['breached_tickers'])
            or not all(_valid_trim_alert(alert) for alert in value['alerts'])):
        raise ValueError('Invalid portfolio risk observation')
    observed = instant(value['observed_at'])
    breached = set(value['breached_tickers'])
    immediate = {alert['ticker']: alert for alert in value['alerts']}
    if (observed > now or len(breached) != len(value['breached_tickers'])
            or len(immediate) != len(value['alerts']) or not immediate.keys() <= breached):
        raise ValueError('Conflicting portfolio risk observation')
    observation_hash = digest([sorted(breached), sorted(immediate.values(), key=lambda row: row['ticker'])])
    if 'observed_at' in state:
        previous = instant(state['observed_at'])
        if observed < previous or (observed == previous and observation_hash != state['observation_sha256']):
            raise ValueError('Portfolio risk observation clock moved backwards or changed')
    active = state['active']
    for ticker in sorted(active.keys() - breached):
        entry = state['entries'][active.pop(ticker)]
        if entry['status'] in {'WAITING', 'RETRY'}:
            entry.update(status='SUPERSEDED', next_at=None)
    for ticker in immediate:
        if ticker in active:
            continue
        identifier = str(uuid.uuid4())
        event = {'event_id': identifier, 'code': RISK_EVENT, 'severity': 'warning', 'event': 'OPEN',
                 'observed_at': observed.isoformat(), **immediate[ticker]}
        state['entries'][identifier] = _entry(event, len(state['entries']))
        active[ticker] = identifier
    state.update(observed_at=observed.isoformat(), observation_sha256=observation_hash)
    return immediate.keys()


def run_portfolio_risk(config, *, root=ROOT, now=None, sender=telegram, reader=None):
    """Read confirmed production observations and deliver one opted-in incident."""
    validate_config(config)
    if config['enabled'] is not True:
        raise ValueError('Notification delivery disabled')
    if reader is None:
        from analyzers.portfolio_trim_alerts import read_portfolio_trim_observation
        reader = read_portfolio_trim_observation
    now = now or now_utc()
    directory, path = _paths(root, risk=True)
    with _file_lock(directory/'delivery.lock', wait=False):
        observation = reader(now=now)
        if observation is None:
            return {'state': 'OBSERVATION_UNAVAILABLE', 'phone_delivery_verified': False}
        previous = monitor._read(path, MAX_BYTES) if path.exists() else None
        state = _delivery_state(previous, config, now, risk=True)
        eligible = _risk_transitions(state, observation, now)
        state['updated_at'] = now.isoformat()
        _dispatch(config, path, state, now, sender, preserve_order=True, eligible_tickers=eligible)
        _save(path, state)
    return summary(state, now)


def summary(state, now):
    statuses = STATUSES | {'SUPERSEDED'} if state['contract'] == RISK_CONTRACT else STATUSES
    counts = {status: sum(e['status'] == status for e in state['entries'].values()) for status in sorted(statuses)}
    result = {'state': 'OBSERVED', 'updated_at': state['updated_at'], 'age_seconds': round((now-instant(state['updated_at'])).total_seconds(), 1),
              'counts': counts, 'phone_delivery_verified': False}
    if 'heartbeat' in state:
        result['heartbeat'] = state['heartbeat']
    if state['contract'] == RISK_CONTRACT:
        result.update(active_count=len(state['active']), observed_at=state['observed_at'])
    return result


def read_status(root=ROOT, *, now=None, broker=False, risk=False):
    try:
        _, path = _paths(root, broker=broker, risk=risk)
        state = monitor._read(path, MAX_BYTES)
        validate_state(state, broker=broker, risk=risk)
        result = summary(state, now or now_utc())
        if not 0 <= result['age_seconds'] <= 180: result['state'] = 'STALE'
        return result
    except FileNotFoundError:
        return {'state': 'UNAVAILABLE', 'phone_delivery_verified': False}
    except (OSError, ValueError, TypeError, KeyError):
        return {'state': 'INVALID', 'phone_delivery_verified': False}


def resolve(identifier, resolution, *, root=ROOT, now=None, broker=False, risk=False):
    """Offline explicit acknowledgement/retry decision; never sends a message."""
    if str(uuid.UUID(identifier)) != identifier or resolution not in {'ACKNOWLEDGE', 'RETRY'}:
        raise ValueError('Explicit event and resolution required')
    now = now or now_utc()
    directory, path = _paths(root, broker=broker, risk=risk)
    with _file_lock(directory/'delivery.lock', wait=False):
        state = monitor._read(path, MAX_BYTES)
        validate_state(state, broker=broker, risk=risk)
        if now < instant(state['updated_at']): raise ValueError('Clock moved backwards')
        entry = state['entries'][identifier]
        if entry['status'] not in {'UNKNOWN', 'REJECTED'}: raise ValueError('Event is not awaiting an operator decision')
        if risk and resolution == 'RETRY' and state['active'].get(entry['event']['ticker']) != identifier:
            raise ValueError('An expired portfolio risk episode may only be acknowledged')
        entry.update(status='ACKNOWLEDGED' if resolution == 'ACKNOWLEDGE' else 'WAITING',
                     message_id=None, next_at=None, resolved_at=now.isoformat() if resolution == 'ACKNOWLEDGE' else None)
        state['updated_at'] = now.isoformat()
        _save(path, state)
    return {'resolved': True, 'network_executed': False}


def archive_delivered(*, root=ROOT):
    """Preserve immutable full observer snapshot before compacting only acknowledged events."""
    directory, delivery_path = _paths(root)
    observer_dir = Path(root)/'logs/server_monitor'
    with _file_lock(observer_dir/'observer.lock', wait=False), _file_lock(directory/'delivery.lock', wait=False):
        state = monitor._read(delivery_path, MAX_BYTES)
        validate_state(state)
        path = observer_dir/'state.json'
        value = monitor._read(path)
        monitor.validate_state(value)
        remaining = []
        for event in value['events']:
            entry = state['entries'].get(event['event_id'])
            if entry is not None and entry['event'] != event: raise ValueError('Event identity conflict')
            if entry is None or entry['status'] not in {'ACCEPTED', 'ACKNOWLEDGED', 'FILTERED'}:
                remaining.append(event)
        if len(remaining) == len(value['events']): return {'archived_events': 0}
        archive = observer_dir/'archive'/('events_'+uuid.uuid4().hex+'.json')
        # Exclusive create, fsync and readback before replacement. Never unlink history.
        archive.parent.mkdir(parents=True, exist_ok=True)
        if archive.parent.is_symlink() or archive.parent.is_junction(): raise ValueError('Linked event archive')
        record = {'contract': 'chronos.monitor_archive.v1', 'state': value, 'state_sha256': digest(value)}
        with archive.open('x', encoding='utf-8') as stream:
            json.dump(record, stream, ensure_ascii=False); stream.flush(); os.fsync(stream.fileno())
        if monitor._read(archive) != record: raise ValueError('Event archive verification failed')
        atomic_json(path, {**value, 'events': remaining})
    return {'archived_events': len(value['events'])-len(remaining), 'archive_sha256': digest(record)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--enable-network', action='store_true')
    parser.add_argument('--resolve-event')
    parser.add_argument('--resolution', choices=['ACKNOWLEDGE', 'RETRY'])
    parser.add_argument('--accept-duplicate-risk', action='store_true')
    parser.add_argument('--archive-delivered', action='store_true')
    routes = parser.add_mutually_exclusive_group()
    routes.add_argument('--broker', action='store_true', help='Offline broker route inspection or event resolution')
    routes.add_argument('--portfolio-risk', action='store_true',
                        help='Offline portfolio risk route inspection or event resolution')
    args = parser.parse_args(argv)
    try:
        if args.enable_network and (not args.apply or args.resolve_event or args.archive_delivered):
            raise ValueError('Network is only for explicit delivery')
        if (args.broker or args.portfolio_risk) and (args.enable_network or args.archive_delivered):
            raise ValueError('Route inspection and resolution are offline')
        if args.resolve_event and args.archive_delivered: raise ValueError('Choose one operation')
        if args.apply and args.resolve_event:
            if args.resolution == 'RETRY' and not args.accept_duplicate_risk: raise ValueError('Duplicate-risk confirmation required')
            result = resolve(args.resolve_event, args.resolution, root=ROOT, broker=args.broker,
                             risk=args.portfolio_risk)
        elif args.apply and args.archive_delivered:
            result = archive_delivered()
        elif args.apply:
            if not args.enable_network or args.config is None: raise ValueError('Reviewed config and network gate required')
            config = load_config(args.config)
            result = run(config, root=ROOT)
            try:
                profile = load_broker_profile(args.config, config)
                if profile is not None and profile['enabled']:
                    result['broker_delivery'] = run_broker(config, root=ROOT)
            except Exception:
                result['broker_delivery'] = {'state': 'ACTION_FAILED', 'phone_delivery_verified': False}
            try:
                profile = load_risk_profile(args.config, config)
                if profile is not None and profile['enabled']:
                    result['portfolio_risk_delivery'] = run_portfolio_risk(config, root=ROOT)
            except Exception:
                result['portfolio_risk_delivery'] = {'state': 'ACTION_FAILED', 'phone_delivery_verified': False}
        elif args.broker:
            result = {'plan': 'opt-in fixed broker Telegram diagnostics', 'network_executed': False,
                      'writes': False, 'delivery': read_status(ROOT, broker=True), 'phone_delivery_verified': False}
            if args.config is not None:
                config = load_config(args.config)
                profile = load_broker_profile(args.config, config)
                result.update(base_config_sha256=digest(config),
                              broker_enabled=bool(profile is not None and profile['enabled']))
        elif args.portfolio_risk:
            result = {'plan': 'opt-in portfolio weight Telegram alerts', 'network_executed': False,
                      'writes': False, 'delivery': read_status(ROOT, risk=True), 'phone_delivery_verified': False}
            if args.config is not None:
                config = load_config(args.config)
                profile = load_risk_profile(args.config, config)
                result.update(base_config_sha256=digest(config),
                              portfolio_risk_enabled=bool(profile is not None and profile['enabled']))
        else:
            if args.config is not None: load_config(args.config)
            result = {'plan': 'fixed diagnostic Telegram + optional external heartbeat', 'network_executed': False,
                      'writes': False, 'delivery': read_status(), 'phone_delivery_verified': False}
        print(json.dumps(result, ensure_ascii=False))
        if args.apply and args.enable_network and (result.get('counts', {}).get('UNKNOWN', 0)
                or result.get('counts', {}).get('REJECTED', 0) or result.get('heartbeat', {}).get('status') == 'FAILED'):
            return 2
        return 0
    except Exception:
        print(json.dumps({'ok': False, 'reason': 'NOTIFICATION_ACTION_FAILED', 'phone_delivery_verified': False}))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())

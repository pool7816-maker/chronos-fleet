"""Run one protected broker collection cycle from a pinned seed and current state."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import time
import uuid

import broker_credentials
from broker_collection_execution import execute_plan
from broker_collection_plan import build_plan
from broker_collection_sources import fetch_window
from broker_collection_state import STATE_ROOT, collection_lock, commit_state, load_state
from broker_readonly_transport import ReadOnlySession
from broker_review_store import OUTPUT_ROOT, _read
from broker_service_storage import EVIDENCE_ROOT as SERVICE_EVIDENCE_ROOT, ServiceEvidenceWriter, read_private
from broker_toss_readonly import discover_accounts
from probe_broker_readonly import _Parser, _PrivateWriter, _Recorder, _no_links, _verify_acl
from research_observations import digest


KST = timezone(timedelta(hours=9))
MANIFEST = 'chronos.broker_collection_manifest.v1'


def account_scope_pin(provider, credential_pin, *, account_seq=None):
    return digest({'provider': provider, 'credential_envelope_sha256': credential_pin,
                   'account_seq': None if account_seq is None else str(account_seq)})


def source_scope_pin(resource):
    return digest({'contract': 'chronos.broker_collection_source_policy.v1', 'resource': resource})


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _manifest_files(folder, *, service=False):
    files, total = {}, 0
    for path in sorted(folder.iterdir()):
        _no_links(path)
        if not service:
            _verify_acl(path)
        info = path.stat()
        total += info.st_size
        if not path.is_file() or info.st_nlink != 1 or len(files) >= 96 or total > 48_000_000:
            raise ValueError('BROKER_COLLECTION_EVIDENCE_LIMIT')
        raw = read_private(path, limit=16_000_000) if service else path.read_bytes()
        files[path.name] = {'bytes': len(raw), 'sha256': _sha(raw)}
    return files


def run_once(state, lock, *, now, max_window_days=7, evidence_root=OUTPUT_ROOT):
    plan = build_plan(state.requests, now=now, max_window_days=max_window_days)
    if not plan['windows']:
        return {'status': 'NO_READY_WINDOWS', 'window_count': 0, 'financial_import_allowed': False}
    if any(w['scope']['source_sha256'] != source_scope_pin(w['scope']['resource']) for w in plan['windows']):
        raise ValueError('BROKER_COLLECTION_SOURCE_POLICY_CHANGED')
    credential_file = broker_credentials.credential_path()
    _no_links(credential_file)
    if not credential_file.is_file() or not 0 < credential_file.stat().st_size <= 32768:
        raise ValueError('BROKER_COLLECTION_CREDENTIAL_BINDING_CHANGED')
    credential_pin = _sha(credential_file.read_bytes())
    if credential_pin != state.credential_envelope_sha256:
        raise ValueError('BROKER_COLLECTION_CREDENTIAL_BINDING_CHANGED')
    credentials = broker_credentials.load(credential_file)
    if _sha(credential_file.read_bytes()) != credential_pin:
        credentials.clear()
        raise ValueError('BROKER_COLLECTION_CREDENTIAL_BINDING_CHANGED')
    evidence_root = Path(evidence_root)
    service = evidence_root == SERVICE_EVIDENCE_ROOT
    folder = evidence_root / ('broker-collection-' + now.astimezone(KST).strftime('%Y%m%d') + '-' + uuid.uuid4().hex[:12])
    writer = ServiceEvidenceWriter() if service else _PrivateWriter()
    sessions, recorders, accounts, blocked = {}, {}, {}, set()
    window_number = 0

    def read_back(path, limit):
        return read_private(path, limit=limit) if service else _read(path, limit=limit, inherited=True)

    def read(provider, path, params, *, headers=None):
        recorder = recorders[provider]
        if recorder.count:
            time.sleep(1.05)
        return recorder(path, params, headers=headers)

    def fetch(window):
        resource = window['scope']['resource']
        provider = resource.split('.')[0]
        if provider in blocked:
            return {'window': window, 'status': 'FAILED', 'result': {'reason_code': 'PROVIDER_DEFERRED'}}
        if provider not in sessions:
            sessions[provider] = ReadOnlySession(provider, credentials[provider], max_seconds=150,
                                                max_calls=45, max_total_bytes=8_000_000)
            recorders[provider] = _Recorder(sessions[provider], provider, str(folder), writer)
        def bound_read(path, params, *, headers=None):
            return read(provider, path, params, headers=headers)

        try:
            if provider == 'toss' and provider not in accounts:
                discovered = discover_accounts(bound_read, max_seconds=25)['accounts']
                brokerage = [row for row in discovered if row['accountType'] == 'BROKERAGE']
                if len(brokerage) != 1:
                    raise ValueError('ACCOUNT_SCOPE_CHANGED')
                accounts[provider] = brokerage[0]['accountSeq']
            account = accounts.get(provider)
            if window['scope']['account_scope_sha256'] != account_scope_pin(provider, credential_pin, account_seq=account):
                raise ValueError('ACCOUNT_SCOPE_CHANGED')
            reply = fetch_window(window, call=bound_read, account_seq=account)
        except Exception:
            blocked.add(provider)
            return {'window': window, 'status': 'FAILED', 'result': {'reason_code': 'PROVIDER_SCOPE_OR_READ_FAILED'}}
        if recorders[provider].errors:
            blocked.add(provider)
        return {key: reply[key] for key in ('window', 'status', 'result')}

    def store(window, reply):
        nonlocal window_number
        window_number += 1
        name = f'window_{window_number:02d}.json'
        payload = {'scope_window': window, 'source_reply': reply,
                   'recorded_at': datetime.now(timezone.utc).isoformat(), 'run_id': folder.name}
        writer(str(folder), name, payload)
        raw = read_back(folder / name, 16_000_000)
        if json.loads(raw) != payload:
            raise ValueError('BROKER_COLLECTION_WINDOW_READBACK')
        return _sha(raw)

    try:
        writer(str(folder), 'collection_started.json', {'seed_sha256': state.seed_sha256,
               'prior_pointer_sha256': state.pointer_sha256, 'planned_at': now.isoformat(),
               'plan_sha256': digest(plan), 'financial_import_allowed': False})
        if state.pointer_raw is not None:
            if service:
                writer.write_bytes(str(folder), 'previous_pointer.json', state.pointer_raw)
            else:
                path = folder / 'previous_pointer.json'
                with path.open('xb') as stream:
                    stream.write(state.pointer_raw)
                _verify_acl(path)
        result = execute_plan(state.requests, now=now, fetch=fetch, store=store, max_window_days=max_window_days)
        writer(str(folder), 'collection_result.json', {**result, 'seed_sha256': state.seed_sha256,
               'prior_pointer_sha256': state.pointer_sha256, 'finished_at': datetime.now(timezone.utc).isoformat()})
        writer(str(folder), 'collection_manifest.json', {'contract': MANIFEST, 'seed_sha256': state.seed_sha256,
               'files': _manifest_files(folder, service=service), 'financial_import_allowed': False})
        pin = _sha(read_back(folder / 'collection_manifest.json', 65536))
        commit_state(state, folder, pin, lock=lock, evidence_root=evidence_root)
    finally:
        for session in sessions.values():
            session.close()
        credentials.clear()
    window_count = len(result['outcomes'])
    complete_count = sum(row['status'] == 'COMPLETE' for row in result['outcomes'])
    status = 'COMPLETE' if complete_count == window_count else 'PARTIAL' if complete_count else 'FAILED'
    return {'status': status, 'window_count': window_count, 'run_folder': folder.name,
            'complete_windows': complete_count,
            'advanced_checkpoints': sum(row['checkpoint_advanced'] for row in result['outcomes']),
            'manifest_sha256': pin, 'financial_import_allowed': False}


def _require_service_principal():
    import win32api
    import win32con
    import win32security
    token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_QUERY)
    sid, _ = win32security.GetTokenInformation(token, win32security.TokenUser)
    if win32security.ConvertSidToStringSid(sid) != 'S-1-5-19':
        raise ValueError('BROKER_COLLECTION_SERVICE_PRINCIPAL')


def main(argv=None):
    parser = _Parser(description=__doc__)
    parser.add_argument('--seed', type=Path, required=True)
    parser.add_argument('--expected-seed-sha256', required=True)
    parser.add_argument('--max-window-days', type=int, default=7)
    parser.add_argument('--service', action='store_true')
    parser.add_argument('--run', action='store_true')
    try:
        args = parser.parse_args(argv)
        now = datetime.now(KST)
        evidence_root = SERVICE_EVIDENCE_ROOT if args.service else OUTPUT_ROOT
        if args.run:
            if args.service:
                _require_service_principal()
            with collection_lock(state_root=STATE_ROOT) as lock:
                state = load_state(args.seed, args.expected_seed_sha256, evidence_root=evidence_root)
                result = run_once(state, lock, now=now, max_window_days=args.max_window_days, evidence_root=evidence_root)
        else:
            state = load_state(args.seed, args.expected_seed_sha256, evidence_root=evidence_root)
            plan = build_plan(state.requests, now=now, max_window_days=args.max_window_days)
            result = {'status': 'PLAN_ONLY', 'window_count': len(plan['windows']),
                      'blocked_count': len(plan['blocked']), 'financial_import_allowed': False}
    except Exception:
        print(json.dumps({'status': 'FAILED', 'reason_code': 'BROKER_COLLECTION_NOT_COMMITTED'}))
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0 if result['status'] in ('COMPLETE', 'PLAN_ONLY', 'NO_READY_WINDOWS') else 1


if __name__ == '__main__':
    raise SystemExit(main())

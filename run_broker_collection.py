"""Run bounded protected broker collection from a pinned seed and current state."""
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import time
import uuid

import broker_credentials
from broker_collection_execution import execute_plan
from broker_collection_plan import HISTORY_DATE_BASIS, build_plan
from broker_collection_sources import fetch_partitioned, fetch_window
from broker_collection_state import STATE_ROOT, collection_lock, commit_state, load_state
from broker_readonly_transport import ReadOnlySession
from broker_review_store import OUTPUT_ROOT, _read
from broker_service_storage import EVIDENCE_ROOT as SERVICE_EVIDENCE_ROOT, ServiceEvidenceWriter, read_private
from broker_toss_readonly import discover_accounts
from probe_broker_readonly import _Parser, _PrivateWriter, _Recorder, _no_links, _verify_acl
from research_observations import digest


KST = timezone(timedelta(hours=9))
MANIFEST = 'chronos.broker_collection_manifest.v1'
MAX_ROUNDS = 3
RUN_SECONDS = 480
MIN_FOLLOWUP_SECONDS = 30
_IMMEDIATE_BLOCK_ERRORS = frozenset((
    "BROKER_AUTH_RESPONSE_INVALID", "BROKER_BUDGET_EXHAUSTED", "PROBE_STORAGE_FAILED",
))
_IMMEDIATE_BLOCK_SUFFIXES = (
    "_EGW00103", "_EGW00133", "_EGW00200", "_IGW50024",
    "_invalid_client", "_unauthorized_client", "_invalid_scope",
    "_ip-not-allowed", "_IP_NOT_ALLOWED", "_UNAUTHORIZED", "_FORBIDDEN", "_TOO_MANY_REQUESTS",
)


def _is_blocking_error(code):
    return (
        code in _IMMEDIATE_BLOCK_ERRORS
        or code.startswith(("BROKER_HTTP_401", "BROKER_HTTP_403", "BROKER_HTTP_429"))
        or any(code.endswith(suffix) for suffix in _IMMEDIATE_BLOCK_SUFFIXES)
    )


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


@contextmanager
def _launch(state):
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
    sessions = {}
    try:
        yield credential_pin, credentials, sessions, {}, set(), {}
    finally:
        for session in sessions.values():
            session.close()
        credentials.clear()


def run_once(state, lock, *, now, max_window_days=7, evidence_root=OUTPUT_ROOT,
             catchup_scopes=None, deadline=None, launch=None, include_current_day=False):
    if deadline is None:
        deadline = time.monotonic() + RUN_SECONDS
    plan = build_plan(state.requests, now=now, max_window_days=max_window_days,
                      catchup_scopes=catchup_scopes)
    if not plan['windows']:
        return {'status': 'NO_READY_WINDOWS', 'window_count': 0, 'financial_import_allowed': False}
    if any(w['scope']['source_sha256'] != source_scope_pin(w['scope']['resource']) for w in plan['windows']):
        raise ValueError('BROKER_COLLECTION_SOURCE_POLICY_CHANGED')
    if launch is None:
        with _launch(state) as owned:
            return run_once(state, lock, now=now, max_window_days=max_window_days, evidence_root=evidence_root,
                            catchup_scopes=catchup_scopes, deadline=deadline, launch=owned,
                            include_current_day=include_current_day)

    credential_pin, credentials, sessions, accounts, blocked, last_read = launch
    evidence_root = Path(evidence_root)
    service = evidence_root == SERVICE_EVIDENCE_ROOT
    include_settlement_details = False
    if service:
        from broker_ledger_worker import settlement_collection_enabled
        include_settlement_details = any(request['scope']['resource'] == 'meritz.overseas_orders'
            and settlement_collection_enabled(request['scope']['account_scope_sha256']) for request in state.requests)
    folder = evidence_root / ('broker-collection-' + now.astimezone(KST).strftime('%Y%m%d') + '-' + uuid.uuid4().hex[:12])
    writer = ServiceEvidenceWriter() if service else _PrivateWriter()
    recorders = {}
    consecutive_errors = {}
    window_number = 0
    intraday_attempts = []

    def read_back(path, limit):
        return read_private(path, limit=limit) if service else _read(path, limit=limit, inherited=True)

    def read(provider, path, params, *, headers=None):
        recorder = recorders[provider]
        session = sessions.get(provider)
        if session is not None and session.auth_error is not None:
            return recorder(path, params, headers=headers)
        current = time.monotonic()
        wait = max(0, last_read.get(provider, current - 1.05) + 1.05 - current)
        if current + wait >= deadline:
            raise ValueError('COLLECTION_TIME_BUDGET')
        if wait:
            time.sleep(wait)
        last_read[provider] = time.monotonic()
        return recorder(path, params, headers=headers)

    def fetch(window):
        resource = window['scope']['resource']
        provider = resource.split('.')[0]
        remaining = deadline - time.monotonic()
        if remaining < 2:
            return {'window': window, 'status': 'FAILED', 'result': {'reason_code': 'COLLECTION_TIME_BUDGET'}}
        if provider in blocked:
            return {'window': window, 'status': 'FAILED', 'result': {'reason_code': 'PROVIDER_DEFERRED'}}
        if provider not in sessions:
            sessions[provider] = ReadOnlySession(provider, credentials[provider], max_seconds=min(150, remaining),
                                                max_calls=45, max_total_bytes=8_000_000, retry_connect=True)
        if provider not in recorders:
            recorders[provider] = _Recorder(sessions[provider], provider, str(folder), writer)
        errors_before = len(recorders[provider].errors)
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
            extra = {'include_settlement_details': True} if include_settlement_details else {}
            reply = fetch_partitioned(window, lambda part: fetch_window(part, call=bound_read, account_seq=account, **extra))
            history_errors = recorders[provider].errors[errors_before:]
            intraday_errors = []
            if include_current_day and resource in HISTORY_DATE_BASIS:
                from broker_intraday import attach
                errors_before_intraday = len(recorders[provider].errors)
                reply = attach(reply, window, now=now, fetch=lambda selected: fetch_partitioned(
                    selected, lambda part: fetch_window(part, call=bound_read, account_seq=account, **extra)))
                intraday_errors = recorders[provider].errors[errors_before_intraday:]
                intra_reply = reply['result']['intraday']['reply']
                if intraday_errors and intra_reply.get('status') != 'COMPLETE' and isinstance(intra_reply.get('result'), dict):
                    intra_reply['result'] = {**intra_reply['result'], 'transport_error_codes': list(intraday_errors)}
                intraday_attempts.append(intra_reply['status'])
                if resource == 'toss.transactions':
                    from broker_toss_orders import collect as collect_orders
                    try:
                        orders = collect_orders(bound_read, account)
                    except Exception:
                        orders = {'summary': {'status': 'FAILED'}}
                    reply['result']['intraday']['orders'] = orders
                    intraday_attempts.append(orders['summary']['status'])
        except Exception:
            blocked.add(provider)
            new_errors = recorders[provider].errors[errors_before:]
            failure = {'reason_code': 'PROVIDER_SCOPE_OR_READ_FAILED'}
            if new_errors:
                failure['transport_error_codes'] = list(new_errors)
            return {'window': window, 'status': 'FAILED', 'result': failure}
        new_errors = recorders[provider].errors[errors_before:]
        if new_errors:
            consecutive_errors[provider] = consecutive_errors.get(provider, 0) + 1
            if (sessions[provider].auth_error is not None
                    or any(_is_blocking_error(code) for code in new_errors)
                    or consecutive_errors[provider] >= 2):
                blocked.add(provider)
            if history_errors and isinstance(reply.get('result'), dict) and reply.get('status') != 'COMPLETE':
                reply['result'] = {**reply['result'], 'transport_error_codes': list(history_errors)}
        else:
            consecutive_errors[provider] = 0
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
    result = execute_plan(state.requests, now=now, fetch=fetch, store=store,
                          max_window_days=max_window_days, catchup_scopes=catchup_scopes)
    writer(str(folder), 'collection_result.json', {**result, 'seed_sha256': state.seed_sha256,
           'prior_pointer_sha256': state.pointer_sha256, 'finished_at': datetime.now(timezone.utc).isoformat()})
    writer(str(folder), 'collection_manifest.json', {'contract': MANIFEST, 'seed_sha256': state.seed_sha256,
           'files': _manifest_files(folder, service=service), 'financial_import_allowed': False})
    pin = _sha(read_back(folder / 'collection_manifest.json', 65536))
    commit_state(state, folder, pin, lock=lock, evidence_root=evidence_root)
    window_count = len(result['outcomes'])
    complete_count = sum(row['status'] == 'COMPLETE' for row in result['outcomes'])
    status = 'COMPLETE' if complete_count == window_count else 'PARTIAL' if complete_count else 'FAILED'
    return {'status': status, 'window_count': window_count, 'run_folder': folder.name,
            'complete_windows': complete_count,
            'advanced_checkpoints': sum(row['checkpoint_advanced'] for row in result['outcomes']),
            'manifest_sha256': pin, 'financial_import_allowed': False,
            'intraday_attempted': len(intraday_attempts),
            'intraday_failed': sum(value != 'COMPLETE' for value in intraday_attempts)}


def _history_lag(state, latest):
    lags = {}
    for request in state.requests:
        checkpoint = request['checkpoint']
        if checkpoint is not None:
            last = checkpoint['last_covered_day']
            days = ((latest - date.fromisoformat(last)).days if last else
                    (latest - date.fromisoformat(checkpoint['coverage_start'])).days + 1)
            lags[digest(request['scope'])] = max(0, days)
    return lags


def run_bounded(state, lock, *, now, max_window_days=7, evidence_root=OUTPUT_ROOT, include_current_day=False):
    """Run the normal collection, then continue only history that made progress."""
    if not build_plan(state.requests, now=now, max_window_days=max_window_days)['windows']:
        return {'status': 'NO_READY_WINDOWS', 'window_count': 0, 'financial_import_allowed': False}
    with _launch(state) as launch:
        return _run_rounds(state, lock, now, max_window_days, evidence_root, launch, include_current_day=include_current_day)


def _run_rounds(state, lock, now, max_window_days, evidence_root, launch, *, include_current_day=False):
    deadline = time.monotonic() + RUN_SECONDS
    latest = now.astimezone(KST).date() - timedelta(days=1)
    lags = _history_lag(state, latest)
    scopes, rounds = None, []
    for _ in range(MAX_ROUNDS):
        extra = {"include_current_day": True} if include_current_day else {}
        result = run_once(state, lock, now=now, max_window_days=max_window_days,
                          evidence_root=evidence_root, catchup_scopes=scopes, deadline=deadline, launch=launch, **extra)
        if not result['window_count']:
            return result
        rounds.append(result)
        state = load_state(state.seed_path, state.seed_sha256, state_root=state.seed_path.parent,
                           evidence_root=evidence_root)
        new_lags = _history_lag(state, latest)
        scopes = frozenset(key for key, days in new_lags.items() if 0 < days < lags[key])
        lags = new_lags
        if not scopes or deadline - time.monotonic() < MIN_FOLLOWUP_SECONDS:
            break

    windows = sum(round_['window_count'] for round_ in rounds)
    complete = sum(round_['complete_windows'] for round_ in rounds)
    return {**rounds[-1], 'status': 'COMPLETE' if complete == windows else 'PARTIAL' if complete else 'FAILED',
            'window_count': windows, 'complete_windows': complete,
            'advanced_checkpoints': sum(round_['advanced_checkpoints'] for round_ in rounds),
            'intraday_attempted': sum(round_.get('intraday_attempted', 0) for round_ in rounds),
            'intraday_failed': sum(round_.get('intraday_failed', 0) for round_ in rounds),
            'committed_rounds': len(rounds), 'remaining_history_days': max(lags.values(), default=0)}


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
    parser.add_argument('--include-current-day', action='store_true')
    try:
        args = parser.parse_args(argv)
        if args.include_current_day and not (args.service and args.run):
            raise ValueError('CURRENT_DAY_REQUIRES_EXPLICIT_SERVICE_RUN')
        now = datetime.now(KST)
        evidence_root = SERVICE_EVIDENCE_ROOT if args.service else OUTPUT_ROOT
        if args.run:
            if args.service:
                _require_service_principal()
            with collection_lock(state_root=STATE_ROOT) as lock:
                state = load_state(args.seed, args.expected_seed_sha256, evidence_root=evidence_root)
                result = run_bounded(state, lock, now=now, max_window_days=args.max_window_days,
                                     evidence_root=evidence_root, **({'include_current_day': True} if args.include_current_day else {}))
                if args.service:
                    from broker_rollforward_store import publish_rollforward
                    try:
                        result['rollforward'] = publish_rollforward(lock, seed_sha256=args.expected_seed_sha256)
                    except (OSError, ValueError, KeyError, TypeError, OverflowError):
                        result['rollforward'] = {'status': 'FAILED', 'reason_code': 'ROLLFORWARD_NOT_PUBLISHED'}
                    if result['rollforward'].get('status') != 'FAILED':
                        from broker_ledger_worker import post_all_verified_initials
                        ledger = post_all_verified_initials()
                        if ledger is not None:
                            result['ledger'] = ledger
                    from broker_pipeline_status import write as write_pipeline_status
                    if args.include_current_day:
                        try:
                            from broker_intraday import load as read_intraday
                            from broker_rollforward_store import load_published
                            _, generation, current = load_published()
                            if generation is None or not current:
                                raise ValueError('CURRENT_DAY_PUBLICATION_REQUIRED')
                            checked = read_intraday(symbols=generation['meritz_symbols'])
                            result['unknown_rows'] = sum(r.get('kind') == 'UNKNOWN' for r in checked['rows'])
                            if not checked['current'] and not result.get('intraday_failed'):
                                result['intraday_failed'] = 1
                        except Exception:
                            result['intraday_failed'] = max(1, result.get('intraday_failed', 0))
                    write_pipeline_status(lock, result)
        else:
            state = load_state(args.seed, args.expected_seed_sha256, evidence_root=evidence_root)
            plan = build_plan(state.requests, now=now, max_window_days=args.max_window_days)
            result = {'status': 'PLAN_ONLY', 'window_count': len(plan['windows']),
                      'blocked_count': len(plan['blocked']), 'financial_import_allowed': False}
    except Exception:
        print(json.dumps({'status': 'FAILED', 'reason_code': 'BROKER_COLLECTION_NOT_COMMITTED'}))
        return 1
    print(json.dumps(result, sort_keys=True))
    return completion_exit_code(result)


def completion_exit_code(result):
    """Keep committed progress, but let existing bounded retries finish long gaps."""
    return 0 if (result['status'] in ('COMPLETE', 'PLAN_ONLY', 'NO_READY_WINDOWS')
                 and result.get('rollforward', {}).get('status') != 'FAILED'
                 and not result.get('intraday_failed', 0)
                 and result.get('remaining_history_days', 0)==0
                 and result.get('ledger', {}).get('status') != 'ADMISSION_PENDING') else 1


if __name__ == '__main__':
    raise SystemExit(main())

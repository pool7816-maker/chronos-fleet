"""Explicit, bounded FX-history evidence. Uses the existing protected broker keys."""
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

import broker_credentials
from broker_readonly_transport import ReadOnlySession
from probe_broker_readonly import (_Parser, _PrivateWriter, _Recorder, _code, _exception_code,
    _no_links, _output_path, _range, _verify_acl)


CONTRACT = 'chronos.broker_fx_probe.v1'
PROVIDERS = ('meritz', 'toss')
MAX_YEARS = 5
MAX_PAGES = 20
SUMMARY_CODES = {'INVALID_REQUEST', 'ACCOUNT_SELECTION_REQUIRED', 'PARTIAL_READ',
                 'SOURCE_READ_FAILED', 'WORKER_FAILED', 'WORKER_TIMEOUT', 'STORAGE_FAILED'}


def _request(provider, start, end, output, *, today):
    if provider not in PROVIDERS:
        raise ValueError('INVALID_REQUEST')
    _range(start, end)
    lower, upper = date.fromisoformat(start), date.fromisoformat(end)
    first_year = upper.year - MAX_YEARS
    if first_year < 1:
        raise ValueError('INVALID_REQUEST')
    earliest = upper.replace(year=first_year, day=28) if upper.month == 2 and upper.day == 29 else upper.replace(year=first_year)
    if upper > today or lower < earliest:
        raise ValueError('INVALID_REQUEST')
    return _output_path(output)


def _summary(provider, start, end):
    return {'contract': CONTRACT, 'provider': provider, 'from_date': start, 'to_date': end,
            'status': 'FAILED', 'row_count': 0, 'page_count': 0, 'request_count': 0,
            'error_code': None, 'source_error_code': None, 'manifest_sha256': None,
            'read_only': True, 'db_writes': False, 'financial_import_allowed': False}


def _public(value, provider, start, end):
    """Rebuild the subprocess output from fixed public fields only."""
    result = _summary(provider, start, end)
    if not isinstance(value, dict):
        result['error_code'] = 'WORKER_FAILED'
        return result
    for name, limit in (('row_count', 5000), ('page_count', MAX_PAGES), ('request_count', MAX_PAGES + 1)):
        count = value.get(name)
        if type(count) is int and 0 <= count <= limit:
            result[name] = count
    if value.get('status') in ('COMPLETE', 'PARTIAL', 'FAILED'):
        result['status'] = value['status']
    error = value.get('error_code')
    if isinstance(error, str) and error in SUMMARY_CODES:
        result['error_code'] = error
    if value.get('source_error_code') is not None:
        result['source_error_code'] = _code(value['source_error_code'])
    pin = value.get('manifest_sha256')
    if isinstance(pin, str) and len(pin) == 64 and all(ch in '0123456789abcdef' for ch in pin):
        result['manifest_sha256'] = pin
    if result['status'] == 'COMPLETE' and result['manifest_sha256'] is None:
        result.update(status='FAILED', error_code='WORKER_FAILED')
    return result


def _evidence_files(folder, *, include_manifest=False):
    _no_links(folder)
    _verify_acl(folder, protected=True)
    files = {}
    total = 0
    for path in sorted(folder.iterdir()):
        if path.name == 'fx_manifest.json' and not include_manifest:
            continue
        if not re.fullmatch(r'[a-z0-9_]+\.json', path.name):
            raise ValueError('STORAGE_FAILED')
        _no_links(path)
        _verify_acl(path)
        info = path.stat()
        if not path.is_file() or info.st_nlink != 1 or not 0 < info.st_size <= 12_000_000:
            raise ValueError('STORAGE_FAILED')
        total += info.st_size
        if total > 24_000_000 or len(files) >= MAX_PAGES + 5:
            raise ValueError('STORAGE_FAILED')
        raw = path.read_bytes()
        files[path.name] = {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}
    return files


def verify_review(directory, expected_manifest_sha256, *, include_history=False):
    """Bind a private evidence folder to its caller-held manifest digest."""
    folder = Path(_output_path(directory))
    files = _evidence_files(folder, include_manifest=True)
    pin = files.pop('fx_manifest.json', {}).get('sha256')
    if pin is None or pin != expected_manifest_sha256:
        raise ValueError('FX_MANIFEST_PIN_MISMATCH')
    def read_bound(name, expected):
        raw = (folder / name).read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError('FX_EVIDENCE_CHANGED')
        return json.loads(raw)

    manifest = read_bound('fx_manifest.json', pin)
    if (manifest.get('contract') != 'chronos.private_fx_probe_manifest.v1'
            or manifest.get('files') != files or manifest.get('financial_import_allowed') is not False):
        raise ValueError('FX_MANIFEST_FILES_MISMATCH')
    summary = read_bound('fx_result.json', files['fx_result.json']['sha256'])
    if (summary.get('contract') != CONTRACT or summary.get('read_only') is not True
            or summary.get('db_writes') is not False or summary.get('financial_import_allowed') is not False
            or any(summary.get(name) != manifest.get(name) for name in ('provider', 'from_date', 'to_date'))):
        raise ValueError('FX_RESULT_SCOPE_MISMATCH')
    if include_history:
        history_file = files.get('fx_history.json')
        history = read_bound('fx_history.json', history_file['sha256']) if history_file else None
        if history is not None:
            source = history.get('summary')
            if not isinstance(source, dict) or any(summary.get(name) != source.get(name)
                    for name in ('status', 'row_count', 'page_count')):
                raise ValueError('FX_HISTORY_SUMMARY_MISMATCH')
        elif summary['status'] != 'FAILED':
            raise ValueError('FX_HISTORY_MISSING')
        summary['history'] = history
    return {**summary, 'manifest_sha256': pin}


def run_probe(provider, start, end, output, *, load=None, session_factory=None, today=None):
    """Worker entry. Private raw responses precede normalized evidence and manifest."""
    from broker_meritz_fx_history import collect_fx_history as meritz_history
    from broker_toss_fx_history import collect_fx_history as toss_history
    from broker_toss_readonly import discover_accounts

    today = today or datetime.now(timezone(timedelta(hours=9))).date()
    result = _summary(provider, start, end)
    writer = _PrivateWriter()
    try:
        directory = _request(provider, start, end, output, today=today)
    except (ValueError, TypeError):
        result['error_code'] = 'INVALID_REQUEST'
        return result
    credentials = session = recorder = None
    started = datetime.now(timezone.utc).isoformat()
    try:
        writer(directory, 'fx_started.json', {**result, 'status': 'RUNNING', 'started_at': started})
    except Exception:
        result['error_code'] = 'STORAGE_FAILED'
        return result
    try:
        credentials = (load or broker_credentials.load)(broker_credentials.credential_path())
        session = (session_factory or ReadOnlySession)(provider, credentials[provider],
            max_seconds=120, max_calls=MAX_PAGES + 2, max_total_bytes=4_000_000)
        recorder = _Recorder(session, provider, directory, writer)
        def read(path, params, *, headers=None):
            if recorder.count:
                time.sleep(1.05)
            return recorder(path, params, headers=headers)

        if provider == 'meritz':
            history = meritz_history(read, from_date=start, to_date=end, max_pages=MAX_PAGES)
        else:
            accounts = discover_accounts(read, max_seconds=25)['accounts']
            brokerage = [row for row in accounts if row['accountType'] == 'BROKERAGE']
            if len(brokerage) != 1:
                result['error_code'] = 'ACCOUNT_SELECTION_REQUIRED'
                history = None
            else:
                history = toss_history(read, account_seq=brokerage[0]['accountSeq'],
                    from_date=start, to_date=end, max_pages=MAX_PAGES)
        if history is not None:
            writer(directory, 'fx_history.json', history)
            source = history['summary']
            result.update(status=source['status'], row_count=source['row_count'], page_count=source['page_count'])
            if source['status'] != 'COMPLETE':
                result['error_code'] = 'PARTIAL_READ' if source['status'] == 'PARTIAL' else 'SOURCE_READ_FAILED'
    except Exception as exc:
        result.update(status='FAILED', error_code='SOURCE_READ_FAILED', source_error_code=_exception_code(exc))
    finally:
        if recorder is not None:
            result['request_count'] = recorder.count
            if recorder.errors and result['source_error_code'] is None:
                result['source_error_code'] = recorder.errors[0]
            if recorder.storage_failed:
                result.update(status='FAILED', error_code='STORAGE_FAILED')
        if session is not None:
            try:
                session.close()
            except Exception:
                result.update(status='FAILED', error_code='SOURCE_READ_FAILED')
        if isinstance(credentials, dict):
            credentials.clear()
    try:
        writer(directory, 'fx_result.json', {**result, 'finished_at': datetime.now(timezone.utc).isoformat()})
        folder = Path(directory)
        files = _evidence_files(folder)
        writer(directory, 'fx_manifest.json', {'contract': 'chronos.private_fx_probe_manifest.v1',
            'files': files, 'provider': provider, 'from_date': start, 'to_date': end,
            'financial_import_allowed': False})
        pin = hashlib.sha256((folder / 'fx_manifest.json').read_bytes()).hexdigest()
        result = verify_review(directory, pin)
    except Exception:
        result.update(status='FAILED', error_code='STORAGE_FAILED', manifest_sha256=None)
    return _public(result, provider, start, end)


def main(argv=None):
    parser = _Parser(description=__doc__)
    parser.add_argument('--provider', choices=PROVIDERS, required=True)
    parser.add_argument('--from-date', required=True)
    parser.add_argument('--to-date', required=True)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--worker', action='store_true', help='internal bounded worker')
    try:
        args = parser.parse_args(argv)
        provider, start, end = args.provider, args.from_date, args.to_date
        today = datetime.now(timezone(timedelta(hours=9))).date()
        directory = _request(provider, start, end, args.output, today=today)
    except (ValueError, TypeError):
        print(json.dumps({'status': 'FAILED', 'error_code': 'INVALID_REQUEST'}))
        return 2
    if not args.apply:
        print(json.dumps({**_summary(provider, start, end), 'status': 'PLAN_ONLY'}))
        return 0
    if args.worker:
        result = run_probe(provider, start, end, directory, today=today)
    else:
        command = [sys.executable, '-B', '-X', 'utf8', str(Path(__file__).resolve()),
                   '--provider', provider, '--from-date', start, '--to-date', end,
                   '--output', directory, '--apply', '--worker']
        try:
            child = subprocess.run(command, capture_output=True, timeout=150,
                                   creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0) if os.name == 'nt' else 0)
            result = _public(json.loads(child.stdout), provider, start, end)
        except subprocess.TimeoutExpired:
            result = {**_summary(provider, start, end), 'error_code': 'WORKER_TIMEOUT'}
        except (OSError, ValueError, UnicodeError):
            result = {**_summary(provider, start, end), 'error_code': 'WORKER_FAILED'}
    print(json.dumps(result, sort_keys=True))
    return 0 if result['status'] == 'COMPLETE' else 1


if __name__ == '__main__':
    raise SystemExit(main())

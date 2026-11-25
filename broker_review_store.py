"""Explicit private review reads and append-only attempt pins. No import-time IO."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import uuid

from installation_paths import DATA_ROOT

OUTPUT_ROOT = DATA_ROOT / 'record-rehearsals'
INDEX_ROOT = DATA_ROOT / 'broker-review-index'
INDEX_CONTRACT = 'chronos.broker_review_attempt.v1'
MANIFEST_CONTRACT = 'chronos.broker_review_manifest.v1'
MAX_FILES, MAX_TOTAL, MAX_FILE = 100, 40_000_000, 12_000_000


class ReviewStoreError(ValueError):
    pass


def _fail(code='BROKER_REVIEW_STORE_INVALID'):
    raise ReviewStoreError(code)


def _time(value):
    try:
        at = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if at.utcoffset() is None or at.utcoffset().total_seconds() != 0:
            raise ValueError()
        return at
    except (ValueError, TypeError, AttributeError):
        _fail()


def _no_links(path):
    for part in (path, *path.parents):
        info = part.lstat()
        if part.is_symlink() or getattr(info, 'st_file_attributes', 0) & 0x400:
            _fail()


def _folder(value):
    path = Path(value)
    if (not path.is_absolute() or '..' in path.parts or path.parent != OUTPUT_ROOT
            or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,119}', path.name)):
        _fail()
    _no_links(path.parent)
    return path


def _acl(path, *, inherited=False):
    try:
        import win32security as security
        from broker_credentials import _validate_acl
        descriptor = security.GetFileSecurity(str(path), security.OWNER_SECURITY_INFORMATION | security.DACL_SECURITY_INFORMATION)
        dacl = descriptor.GetSecurityDescriptorDacl()
        if dacl is None:
            raise ValueError()
        aces = []
        for i in range(dacl.GetAceCount()):
            header, mask, sid = dacl.GetAce(i)
            flags = header[1]
            if inherited:
                if flags not in (0, 16):
                    raise ValueError()
                flags = 0
            aces.append((security.ConvertSidToStringSid(sid), header[0], flags, mask))
        _validate_acl(owner=security.ConvertSidToStringSid(descriptor.GetSecurityDescriptorOwner()),
            protected=True if inherited else bool(descriptor.GetSecurityDescriptorControl()[0] & 0x1000),
            aces=aces, directory=path.is_dir())
    except Exception:
        _fail('BROKER_REVIEW_PRIVATE_ACL')


def _secure_new(path, *, directory):
    import win32security as security
    dacl = security.ACL()
    for sid, mask in (('S-1-5-32-544', 0x1F01FF), ('S-1-5-18', 0x1F01FF), ('S-1-5-19', 0x1200A9)):
        dacl.AddAccessAllowedAceEx(security.ACL_REVISION, 3 if directory else 0, mask, security.ConvertStringSidToSid(sid))
    security.SetNamedSecurityInfo(str(path), security.SE_FILE_OBJECT,
        security.OWNER_SECURITY_INFORMATION | security.DACL_SECURITY_INFORMATION | security.PROTECTED_DACL_SECURITY_INFORMATION,
        security.ConvertStringSidToSid('S-1-5-32-544'), None, dacl, None)
    _acl(path)


def _index_ready():
    _no_links(INDEX_ROOT.parent)
    if not INDEX_ROOT.exists():
        INDEX_ROOT.mkdir()
        _secure_new(INDEX_ROOT, directory=True)
    _no_links(INDEX_ROOT)
    _acl(INDEX_ROOT)


def _write(path, value, *, protect=False):
    with path.open('x', encoding='utf-8', newline='\n') as stream:
        if protect:
            _secure_new(path, directory=False)
        json.dump(value, stream, sort_keys=True, allow_nan=False)
        stream.flush()
        os.fsync(stream.fileno())


def _pairs(pairs):
    result = {}
    for name, value in pairs:
        if name in result:
            _fail()
        result[name] = value
    return result


def _parse(raw):
    return json.loads(raw, object_pairs_hook=_pairs,
        parse_constant=lambda _: _fail())


def _read(path, *, limit=MAX_FILE, inherited=False):
    _no_links(path)
    _acl(path, inherited=inherited)
    with path.open('rb') as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        _fail('BROKER_REVIEW_SIZE')
    return raw


def begin_attempt(output_dir):
    """Parent only, before worker launch; no credentials or broker calls."""
    try:
        folder = _folder(output_dir)
        if folder.exists():
            _fail('BROKER_REVIEW_OUTPUT_EXISTS')
        _index_ready()
        item = {'contract': INDEX_CONTRACT, 'attempt_id': uuid.uuid4().hex,
            'started_at': datetime.now(timezone.utc).isoformat(), 'state': 'RUNNING',
            'source_folder': folder.name, 'manifest_sha256': None}
        _write(INDEX_ROOT / (item['attempt_id'] + '_started.json'), item, protect=True)
        return item
    except ReviewStoreError:
        raise
    except Exception:
        _fail()


def finish_attempt(attempt, result):
    """Preserve latest failure too. Never replace a prior index or manifest."""
    try:
        _index_ready()
        saved = _parse(_read(INDEX_ROOT / (attempt['attempt_id'] + '_started.json'), limit=8192))
        if saved != attempt:
            _fail()
        if not isinstance(result, dict) or result.get('status') not in ('FAILED', 'PARTIAL', 'READS_OBSERVED'):
            _fail()
        folder = _folder(OUTPUT_ROOT / attempt['source_folder'])
        state = 'FAILED' if result.get('status') == 'FAILED' else 'PARTIAL' if result.get('status') == 'PARTIAL' else 'FINISHED'
        manifest_sha = None
        if folder.exists():
            _no_links(folder)
            _acl(folder)
            paths = sorted(folder.iterdir())
            if len(paths) > MAX_FILES:
                _fail('BROKER_REVIEW_SIZE')
            files, total = {}, 0
            for path in paths:
                if not path.is_file() or not re.fullmatch(r'[a-z0-9_]+\.json', path.name) or path.name == 'review_manifest.json':
                    _fail()
                raw = _read(path, inherited=True)
                total += len(raw)
                if total > MAX_TOTAL:
                    _fail('BROKER_REVIEW_SIZE')
                _parse(raw)
                files[path.name] = {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}
            manifest = {'contract': MANIFEST_CONTRACT, 'attempt_id': attempt['attempt_id'], 'files': files}
            target = folder / 'review_manifest.json'
            _write(target, manifest)
            manifest_sha = hashlib.sha256(target.read_bytes()).hexdigest()
        final = {**attempt, 'state': state, 'manifest_sha256': manifest_sha,
            'finished_at': datetime.now(timezone.utc).isoformat()}
        _write(INDEX_ROOT / (attempt['attempt_id'] + '_finished.json'), final, protect=True)
    except ReviewStoreError:
        raise
    except Exception:
        _fail()


def _latest():
    _no_links(INDEX_ROOT)
    _acl(INDEX_ROOT)
    paths = list(INDEX_ROOT.iterdir())
    if not paths or len(paths) > 256:
        _fail('BROKER_REVIEW_NO_INDEX' if not paths else 'BROKER_REVIEW_SIZE')
    attempts = {}
    for path in paths:
        match = re.fullmatch(r'([0-9a-f]{32})_(started|finished)\.json', path.name)
        if not match:
            _fail()
        item = _parse(_read(path, limit=8192))
        expected = {'contract', 'attempt_id', 'started_at', 'state', 'source_folder', 'manifest_sha256'}
        if match[2] == 'finished':
            expected.add('finished_at')
        if (not isinstance(item, dict) or set(item) != expected or item['contract'] != INDEX_CONTRACT
                or item['attempt_id'] != match[1] or item['state'] not in ('RUNNING', 'FINISHED', 'PARTIAL', 'FAILED')):
            _fail()
        if match[2] == 'started' and (item['state'] != 'RUNNING' or item['manifest_sha256'] is not None):
            _fail()
        if match[2] == 'finished' and (item['state'] == 'RUNNING' or
                item['state'] != 'FAILED' and not isinstance(item['manifest_sha256'], str) or
                item['manifest_sha256'] is not None and not re.fullmatch(r'[0-9a-f]{64}', str(item['manifest_sha256']))):
            _fail()
        _time(item['started_at'])
        attempts.setdefault(match[1], {})[match[2]] = item
    for versions in attempts.values():
        if 'started' not in versions or versions['started']['state'] != 'RUNNING':
            _fail()
        if 'finished' in versions:
            start, finish = versions['started'], versions['finished']
            if (any(start[k] != finish[k] for k in ('attempt_id', 'started_at', 'source_folder'))
                    or _time(finish['finished_at']) < _time(start['started_at'])):
                _fail()
    newest = sorted(attempts.values(), key=lambda a: _time(a['started']['started_at']), reverse=True)
    if len(newest) > 1 and _time(newest[0]['started']['started_at']) == _time(newest[1]['started']['started_at']):
        _fail('BROKER_REVIEW_AMBIGUOUS')
    if _time(newest[0]['started']['started_at']) > datetime.now(timezone.utc):
        _fail()
    if 'finished' not in newest[0]:
        _fail('BROKER_REVIEW_IN_PROGRESS')
    final = newest[0]['finished']
    if final['state'] == 'FAILED':
        _fail('BROKER_REVIEW_LATEST_FAILED')
    return final


def _ledger():
    from platform_api_core import readonly_snapshot, record_state
    from analyzers.portfolio_state import _get_trades_aggregated
    at = datetime.now(timezone.utc)
    with readonly_snapshot() as scope:
        held, errors = _get_trades_aggregated(scope.connection, as_of_date=at.astimezone(timezone(timedelta(hours=9))).date().isoformat())
        state = record_state(scope.connection)
        if scope.connection.execute('SELECT total_changes()').fetchone()[0] != 0:
            _fail()
    return {'positions': [{'ticker': t, 'quantity': str(q)} for t, q, _ in held],
        'error_count': len(errors), 'observed_at': at.isoformat(), 'state_token': state['state_token']}


def _read_latest_sources():
    pin = _latest()
    folder = _folder(OUTPUT_ROOT / pin['source_folder'])
    _no_links(folder)
    _acl(folder)
    raw = _read(folder / 'review_manifest.json', inherited=True)
    if hashlib.sha256(raw).hexdigest() != pin['manifest_sha256']:
        _fail('BROKER_REVIEW_HASH_CHANGED')
    manifest = _parse(raw)
    if (set(manifest) != {'contract', 'attempt_id', 'files'} or manifest['contract'] != MANIFEST_CONTRACT
            or manifest['attempt_id'] != pin['attempt_id'] or not isinstance(manifest['files'], dict)
            or not 1 <= len(manifest['files']) <= MAX_FILES):
        _fail()
    data, total = {}, 0
    for name, info in manifest['files'].items():
        if not re.fullmatch(r'[a-z0-9_]+\.json', name) or name == 'review_manifest.json':
            _fail()
        raw = _read(folder / name, inherited=True)
        total += len(raw)
        if total > MAX_TOTAL:
            _fail('BROKER_REVIEW_SIZE')
        if len(raw) != info['bytes'] or hashlib.sha256(raw).hexdigest() != info['sha256']:
            _fail('BROKER_REVIEW_HASH_CHANGED')
        data[name] = _parse(raw)
    return pin, data


def load_latest_review(*, ledger_loader=None):
    """Only an explicit UI click calls this. No credential reads or network."""
    try:
        pin, data = _read_latest_sources()
        from broker_review import build_review
        return build_review(data['meritz_snapshot.json'],
            [value for name, value in sorted(data.items()) if re.fullmatch(r'toss_t[0-9]{2}_snapshot\.json', name)],
            (ledger_loader or _ledger)(), observed_at=datetime.now(timezone.utc).isoformat(),
            history=data.get('meritz_history.json'), source_refs={'manifest_sha256': pin['manifest_sha256']})
    except ReviewStoreError:
        raise
    except Exception:
        _fail()


def _trade_ledger():
    from platform_api_core import readonly_snapshot, record_state
    at = datetime.now(timezone.utc)
    with readonly_snapshot() as scope:
        rows = scope.connection.execute(
            "SELECT id,date,ticker,action,quantity,price FROM trades WHERE ticker<>'CASH' "
            "AND action IN ('BUY','SELL') AND date<=? ORDER BY id LIMIT 10001",
            (at.astimezone(timezone(timedelta(hours=9))).date().isoformat(),)).fetchall()
        if len(rows) > 10000:
            _fail('BROKER_REVIEW_SIZE')
        state = record_state(scope.connection)
        if scope.connection.execute('SELECT total_changes()').fetchone()[0] != 0:
            _fail()
    return {'rows': [dict(zip(('id', 'date', 'ticker', 'action', 'quantity', 'price'), row)) for row in rows],
        'observed_at': at.isoformat(), 'state_token': state['state_token']}


def _bound_symbols(snapshot):
    from broker_meritz_readonly import summarize_snapshot, validate_response, _identity
    resource = snapshot['resources']['holdings']
    if summarize_snapshot(snapshot)['resources']['holdings']['status'] != 'COMPLETE':
        _fail('BROKER_REVIEW_INCOMPLETE_HOLDINGS')
    pages = resource.get('raw_pages')
    if not isinstance(pages, list) or not pages or len(pages) != resource['page_count']:
        _fail('BROKER_REVIEW_MAPPING_UNBOUND')
    symbols, seen, row_count = {}, set(), 0
    for index, page in enumerate(pages):
        raw = page.get('raw_body_utf8')
        if (not isinstance(raw, str) or hashlib.sha256(raw.encode('utf-8')).hexdigest() != page.get('source_sha256')
                or _parse(raw.encode('utf-8')) != page.get('data')):
            _fail('BROKER_REVIEW_MAPPING_UNBOUND')
        status = validate_response('holdings', page)
        last = index == len(pages) - 1
        if (not status['valid'] or status['reason_codes'] or (last and not status['complete'])
                or (not last and not status['has_more'])):
            _fail('BROKER_REVIEW_MAPPING_UNBOUND')
        for row in page['data']['data']:
            identity = _identity('holdings', row)
            if identity in seen or row['iscd'] in symbols and symbols[row['iscd']] != row['ovrs_stck_symb_iscd']:
                _fail('BROKER_REVIEW_MAPPING_UNBOUND')
            seen.add(identity)
            symbols[row['iscd']] = row['ovrs_stck_symb_iscd']
        row_count += status['row_count']
    if row_count != resource['row_count']:
        _fail('BROKER_REVIEW_MAPPING_UNBOUND')
    return symbols


def load_latest_trade_candidates(*, ledger_loader=None, fee_confirmation=None):
    """Read the pinned source and one ledger snapshot only after explicit click."""
    try:
        pin, data = _read_latest_sources()
        symbols = _bound_symbols(data['meritz_snapshot.json'])
        from broker_trade_candidates import build_candidates
        return build_candidates(data['meritz_history.json'], (ledger_loader or _trade_ledger)(),
            reviewed_at=datetime.now(timezone.utc).isoformat(), source_manifest_sha256=pin['manifest_sha256'],
            fee_confirmation=fee_confirmation, symbols=symbols)
    except ReviewStoreError:
        raise
    except Exception:
        _fail()

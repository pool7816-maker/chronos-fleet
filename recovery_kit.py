"""Private full-asset recovery preparation. Plan by default, NEW local outputs only.

An existing verified DB backup is required; never copy a live SQLite main file.
No remote upload, deletion, configuration installation, migration or activation.
"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path, PurePosixPath
import re
import time

from server_backup import verify as verify_database, readonly, sha256, _copy_new, _new_json
from server_notifications import digest
from server_monitor import _read

CONTRACT = 'chronos.private_recovery_kit.v1'
CONTRACT_V2 = 'chronos.private_recovery_kit.v2'
REVIEW_V2 = 'chronos.private_recovery_review.v2'
ROLES = {'RESEARCH', 'ORIGINAL_TEXT', 'RUNTIME_ARCHIVE', 'PRICE_CACHE', 'CONFIG', 'CREDENTIALS', 'ADVISOR'}
MAX_FILES = 100000


def _database_roles(roles, database, path):
    """Only the declared original-text table is covered by the immutable DB bundle.

    This is storage coverage, not certification of all external originals or of
    source authenticity. Do not substitute a directory for missing source data.
    """
    if (not isinstance(roles, list) or any(type(role) is not str for role in roles)
            or len(roles) != len(set(roles)) or not set(roles) <= {'ORIGINAL_TEXT'}):
        raise ValueError('Supported explicit database recovery role required')
    if not roles: return {}
    with readonly(path) as con:
        kind = con.execute("SELECT type FROM sqlite_master WHERE name='external_intelligence'").fetchone()
        columns = {row[1] for row in con.execute('PRAGMA table_info(external_intelligence)')}
        if kind != ('table',) or 'raw_text' not in columns:
            raise ValueError('Original text table/column missing from verified DB backup')
    table = database['inventory']['tables'].get('external_intelligence')
    if table is None: raise ValueError('Original text table not covered by DB inventory')
    return {'ORIGINAL_TEXT': {'storage': 'VERIFIED_DATABASE_BACKUP', 'table': 'external_intelligence',
                             'columns': ['raw_text'], 'table_inventory': table}}


def absolute(path):
    path = Path(path)
    if not path.is_absolute() or str(path).startswith('\\\\') or any(p.is_symlink() or p.is_junction() for p in (path, *path.parents)):
        raise ValueError('Absolute paths without links required')
    return path.resolve()


def inventory(path):
    path = absolute(path)
    if not path.exists(): raise ValueError('Required private asset missing')
    entries = [path]
    if path.is_dir():
        def failed(_): raise ValueError('Private directory enumeration failed')
        for directory, directories, files in os.walk(path, followlinks=False, onerror=failed):
            directories.sort();files.sort()
            for name in directories+files:
                entry = Path(directory)/name
                absolute(entry)  # Refuse junctions before walking into them.
                entries.append(entry)
                if len(entries) > MAX_FILES: raise ValueError('Private asset count limit')
    result = {}
    for entry in entries:
        resolved = absolute(entry)
        if entry.is_file():
            if entry.stat().st_nlink != 1: raise ValueError('Hard-linked private assets require separate review')
            info = {'kind': 'file', 'size': entry.stat().st_size, 'sha256': sha256(entry)}
        elif entry.is_dir(): info = {'kind': 'directory'}
        else: raise ValueError('Unsupported private asset type')
        if resolved != path and not resolved.is_relative_to(path): raise ValueError('Asset escaped selected root')
        result['.' if entry == path else entry.relative_to(path).as_posix()] = info
    return result


def inspect(config):
    if (not isinstance(config, dict) or type(config.get('schema_version')) is not int
            or config['schema_version'] not in (1, 2)):
        raise ValueError('Explicit private recovery inventory required')
    version = config['schema_version']
    fields = {'schema_version', 'database_manifest', 'assets'} | ({'database_roles'} if version == 2 else set())
    if (set(config) != fields or not isinstance(config['assets'], list)
            or not (7 if version == 1 else 1) <= len(config['assets']) <= 100):
        raise ValueError('Explicit private recovery inventory required')
    manifest = absolute(config['database_manifest'])
    manifest_hash = sha256(manifest)
    database, database_path = verify_database(manifest)
    database_roles = _database_roles(config.get('database_roles', []), database, database_path)
    if sha256(manifest) != manifest_hash or sha256(database_path) != database['database_sha256']:
        raise ValueError('DB bundle changed during review')
    roots = [manifest, database_path]
    assets = []
    for entry in config['assets']:
        if not isinstance(entry, dict) or set(entry) != {'role', 'path'} or entry['role'] not in ROLES:
            raise ValueError('Canonical private asset role required')
        root = absolute(entry['path'])
        if any(root == other or root.is_relative_to(other) or other.is_relative_to(root) for other in roots):
            raise ValueError('Overlapping private roots or DB source selected as asset')
        roots.append(root)
        files = inventory(root)
        if any(info['kind'] == 'file' and re.search(r'\.(db|sqlite|sqlite3)(-wal|-shm|-journal)?$',
                  root.name if name == '.' else name, re.IGNORECASE) for name, info in files.items()):
            raise ValueError('SQLite private assets require their own consistent backup contract')
        assets.append({'role': entry['role'], 'source': root, 'inventory': files})
    if {entry['role'] for entry in assets} | set(database_roles) != ROLES:
        raise ValueError('Every private recovery role must be represented')
    if sum(len(entry['inventory']) for entry in assets) > MAX_FILES: raise ValueError('Kit asset count limit')
    review = None
    if version == 2:
        review = {'contract': REVIEW_V2, 'config_sha256': digest(config),
                  'database_manifest_sha256': manifest_hash, 'database_sha256': database['database_sha256'],
                  'database_roles': database_roles,
                  'assets': [{'role': asset['role'], 'source_sha256': digest(str(asset['source'])),
                              'inventory': asset['inventory']} for asset in assets]}
    return {'database': database, 'database_path': database_path, 'manifest': manifest, 'assets': assets,
            'plan_sha256': digest(review) if review is not None else digest(config), 'roots': roots,
            'review': review, 'database_roles': database_roles}


def _new_target(target, roots, acl_check):
    target = absolute(target)
    if target.exists() or not target.parent.is_dir(): raise ValueError('Absent target in provisioned private parent required')
    if any(target == root or target.is_relative_to(root) or root.is_relative_to(target) for root in roots):
        raise ValueError('Target overlaps an original private asset')
    acl_check(target.parent)
    target.mkdir(exist_ok=False)
    return target


def _default_acl(path):
    if os.name != 'nt': raise ValueError('Windows fixed private storage required')
    import ctypes
    if ctypes.windll.kernel32.GetDriveTypeW(str(Path(path).anchor)) != 3:
        raise ValueError('Local fixed private storage required')
    from setup_drive_credentials import private_directory
    private_directory(path)


def _copy_inventory(source, destination, expected):
    for relative, info in expected.items():
        origin = source if relative == '.' else source/relative
        output = destination if relative == '.' else destination/relative
        if info['kind'] == 'directory': output.mkdir(parents=True, exist_ok=False)
        else:
            output.parent.mkdir(parents=True, exist_ok=True)
            if inventory(origin)['.'] != info: raise ValueError('Private source changed after review')
            _copy_new(origin, output)
            if inventory(output)['.'] != info: raise ValueError('Private copy verification failed')


def pack(config, target, *, expected_plan_sha256, acl_check=_default_acl):
    plan = inspect(config)
    if plan['plan_sha256'] != expected_plan_sha256: raise ValueError('Reviewed private plan differs')
    started = time.monotonic()
    target = _new_target(target, plan['roots'], acl_check)
    db_directory = target/'database';db_directory.mkdir()
    manifest, database_path = plan['manifest'], plan['database_path']
    original_manifest_hash = sha256(manifest)
    for source in (manifest, database_path):_copy_new(source, db_directory/source.name)
    verify_database(db_directory/manifest.name)
    if sha256(manifest) != original_manifest_hash: raise ValueError('DB backup manifest changed during copy')
    for index, asset in enumerate(plan['assets']):
        _copy_inventory(asset['source'], target/'assets'/str(index), asset['inventory'])
    for asset in plan['assets']:
        if inventory(asset['source']) != asset['inventory']: raise ValueError('Private original changed during preparation')
    current = inspect(config)
    if (current['database'] != plan['database'] or sha256(manifest) != original_manifest_hash
            or current['plan_sha256'] != expected_plan_sha256):
        raise ValueError('Original bundle changed; incomplete output preserved')
    files = inventory(target)
    payload = {'contract': CONTRACT_V2 if plan['review'] is not None else CONTRACT,
               'captured_at': datetime.now(timezone.utc).isoformat(),
               'plan_sha256': expected_plan_sha256, 'database_manifest': 'database/'+manifest.name,
               'roles': {str(index): asset['role'] for index, asset in enumerate(plan['assets'])},
               'inventory': files, 'activated': False, 'cloud_verified': False, 'full_restore_certified': False}
    if plan['review'] is not None: payload['review'] = plan['review']
    _new_json(target/'kit.json', payload)
    result = verify(target, expected_manifest_sha256=sha256(target/'kit.json'))
    return {**result, 'elapsed_seconds': round(time.monotonic()-started, 3)}


def _relative(name):
    if not isinstance(name, str) or '\\' in name or ':' in name or '\x00' in name:
        raise ValueError('Invalid relative kit path')
    path = PurePosixPath(name)
    if name != '.' and (path.is_absolute() or any(part in {'..', '.'} for part in path.parts)
                        or path.as_posix() != name or not path.parts):
        raise ValueError('Invalid relative kit path')
    return name


def _verify_review(value, directory, database, database_path):
    review = value['review']
    if (not isinstance(review, dict) or set(review) != {'contract', 'config_sha256',
            'database_manifest_sha256', 'database_sha256', 'database_roles', 'assets'}
            or review['contract'] != REVIEW_V2 or digest(review) != value['plan_sha256']
            or not isinstance(review['database_roles'], dict) or not isinstance(review['assets'], list)
            or not 1 <= len(review['assets']) <= 100):
        raise ValueError('Invalid private content review')
    for key in ('config_sha256', 'database_manifest_sha256', 'database_sha256'):
        if not isinstance(review[key], str) or not re.fullmatch('[0-9a-f]{64}', review[key]):
            raise ValueError('Invalid private review hash')
    if (review['database_manifest_sha256'] != sha256(directory/value['database_manifest'])
            or review['database_sha256'] != database['database_sha256']
            or _database_roles(list(review['database_roles']), database, database_path) != review['database_roles']):
        raise ValueError('Database storage coverage differs from verified backup')
    roles, files = value['roles'], value['inventory']
    indices = {str(i) for i in range(len(review['assets']))}
    if set(roles) != indices or {name.split('/')[1] for name in files if name.startswith('assets/')} != indices:
        raise ValueError('Every reviewed asset must have its own stored root')
    for index, asset in enumerate(review['assets']):
        if (not isinstance(asset, dict) or set(asset) != {'role','source_sha256','inventory'}
                or asset['role'] != roles[str(index)] or not isinstance(asset['source_sha256'], str)
                or not re.fullmatch('[0-9a-f]{64}', asset['source_sha256'])):
            raise ValueError('Invalid reviewed asset mapping')
        prefix = 'assets/'+str(index)
        stored = {'.' if name == prefix else name[len(prefix)+1:]: info
                  for name, info in files.items() if name == prefix or name.startswith(prefix+'/')}
        if not stored or stored != asset['inventory']:
            raise ValueError('Stored private asset differs from reviewed content')


def verify(directory, *, expected_manifest_sha256):
    directory = absolute(directory)
    path = directory/'kit.json'
    if not isinstance(expected_manifest_sha256, str) or not re.fullmatch('[0-9a-f]{64}', expected_manifest_sha256):
        raise ValueError('Independent selected kit SHA required')
    if sha256(path) != expected_manifest_sha256: raise ValueError('Kit manifest SHA mismatch')
    value = _read(path, 64*1024*1024)
    fields = {'contract', 'captured_at', 'plan_sha256', 'database_manifest', 'roles', 'inventory', 'activated', 'cloud_verified', 'full_restore_certified'}
    if isinstance(value, dict) and value.get('contract') == CONTRACT_V2: fields |= {'review'}
    if (not isinstance(value, dict) or set(value) != fields or value['contract'] not in (CONTRACT,CONTRACT_V2)
            or any(value[key] is not False for key in ('activated','cloud_verified','full_restore_certified'))
            or not isinstance(value['roles'], dict) or any(role not in ROLES for role in value['roles'].values())
            or not isinstance(value['inventory'], dict) or len(value['inventory']) > MAX_FILES+300):
        raise ValueError('Invalid private kit manifest')
    database_roles = value['review'].get('database_roles', {}) if value['contract'] == CONTRACT_V2 and isinstance(value['review'], dict) else {}
    if not isinstance(database_roles, dict) or set(value['roles'].values()) | set(database_roles) != ROLES:
        raise ValueError('Every private recovery role must be covered')
    captured = datetime.fromisoformat(value['captured_at'])
    if captured.utcoffset() is None or captured > datetime.now(timezone.utc): raise ValueError('Invalid private capture time')
    expected = value['inventory']
    for name in expected:_relative(name)
    _relative(value['database_manifest'])
    if not value['database_manifest'].startswith('database/') or not value['database_manifest'].endswith('.json'):
        raise ValueError('Invalid DB bundle location')
    actual = inventory(directory)
    actual.pop('kit.json', None)
    if actual != expected: raise ValueError('Private kit inventory differs')
    database, database_path = verify_database(directory/value['database_manifest'])
    if value['contract'] == CONTRACT_V2: _verify_review(value, directory, database, database_path)
    if sha256(path) != expected_manifest_sha256: raise ValueError('Private manifest changed during inspection')
    return {'manifest_sha256': expected_manifest_sha256, 'file_count': sum(i['kind']=='file' for i in expected.values()),
            'bytes': sum(i.get('size',0) for i in expected.values()), 'database_captured_at': database['captured_at'],
            'content_bound': value['contract'] == CONTRACT_V2, 'database_roles': sorted(database_roles),
            'local_assets_verified': True, 'activated': False, 'cloud_verified': False, 'full_restore_certified': False}


def restore(directory, target, *, expected_manifest_sha256, acl_check=_default_acl):
    directory = absolute(directory)
    proof = verify(directory, expected_manifest_sha256=expected_manifest_sha256)
    before = inventory(directory)
    started = time.monotonic()
    target = _new_target(target, [directory], acl_check)
    # Existing settings/tokens are restored as opaque files, never installed.
    _copy_inventory(directory, target, {key: val for key,val in before.items() if key != '.'})
    if inventory(directory) != before: raise ValueError('Private kit changed during restore')
    verify(target, expected_manifest_sha256=expected_manifest_sha256)
    result = {**proof, 'restored_to_new_directory': True, 'elapsed_seconds': round(time.monotonic()-started,3)}
    # Receipt lives outside the immutable kit inventory, in its provisioned parent.
    _new_json(target.parent/(target.name+'.recovery-proof.json'), result)
    return result


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path)
    parser.add_argument('--kit', type=Path)
    parser.add_argument('--target', type=Path)
    parser.add_argument('--expected-sha256')
    parser.add_argument('--apply', action='store_true')
    args=parser.parse_args(argv)
    try:
        if args.config:
            if args.kit: raise ValueError('Choose pack or verify/restore')
            config=_read(absolute(args.config), 1024*1024)
            plan=inspect(config)
            result=(pack(config,args.target,expected_plan_sha256=args.expected_sha256) if args.apply else
                    {'plan_sha256':plan['plan_sha256'],'roles':sorted(ROLES),
                     'database_roles':sorted(plan['database_roles']), 'content_bound':plan['review'] is not None,
                     'network_executed':False,'writes':False,
                     'activated':False,'full_restore_certified':False})
        elif args.kit:
            result=(restore(args.kit,args.target,expected_manifest_sha256=args.expected_sha256) if args.apply else
                    verify(args.kit,expected_manifest_sha256=args.expected_sha256))
        else:
            if args.apply: raise ValueError('Explicit private inventory required')
            result={'plan':'verified DB backup + all selected private asset roles, NEW local restore only',
                    'network_executed':False,'writes':False,'activated':False,'full_restore_certified':False}
        print(json.dumps(result,ensure_ascii=False))
        return 0
    except Exception:
        print(json.dumps({'ok':False,'reason':'PRIVATE_RECOVERY_FAILED','activated':False}))
        return 1


if __name__=='__main__':
    raise SystemExit(main())

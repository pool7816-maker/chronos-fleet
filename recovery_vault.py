"""Explicit age-encrypted recovery kits. NEW outputs, no activation or deletion.

Only ciphertext and a minimal envelope can be delivered. Private keys are never
accepted by seal/upload and must be kept outside the selected kit/cloud folder.
"""
import argparse
from datetime import datetime, timezone
import json
import hashlib
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import tempfile
import uuid
import zipfile

import recovery_kit as kit
from server_backup import sha256, _new_json

CONTRACT = 'chronos.encrypted_recovery.v1'
MAX_BYTES = 64 * 1024**3
INDEX = '__chronos_vault_inventory__.json'


def load_tool(path):
    value = json.loads(kit.absolute(path).read_text(encoding='utf-8'))
    if (not isinstance(value, dict) or set(value) != {'schema_version', 'version', 'age_exe', 'age_sha256',
                                                     'keygen_exe', 'keygen_sha256'}
            or type(value['schema_version']) is not int or value['schema_version'] != 1
            or value['version'] != 'v1.3.2'):
        raise ValueError('Reviewed age v1.3.2 tool manifest required')
    for name in ('age', 'keygen'):
        path = kit.absolute(value[name+'_exe'])
        if (not path.is_file() or path.stat().st_nlink != 1
                or not re.fullmatch('[0-9a-f]{64}', value[name+'_sha256'])
                or sha256(path) != value[name+'_sha256']):
            raise ValueError('Reviewed age helper changed')
    return value


def _run(tool, arguments, *, source=None, destination=None):
    if sha256(tool['age_exe']) != tool['age_sha256']:
        raise ValueError('Age helper changed')
    try:
        result = subprocess.run([tool['age_exe'], *arguments], stdin=source or subprocess.DEVNULL,
                                stdout=destination or subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                timeout=1200, check=False,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except (OSError, subprocess.TimeoutExpired):
        raise ValueError('Age helper unavailable; preserve input and incomplete output') from None
    if result.returncode or sha256(tool['age_exe']) != tool['age_sha256']:
        raise ValueError('Age operation failed; no successful recovery proof')


def _recipient(path):
    path = kit.absolute(path)
    raw = path.read_bytes()
    if path.stat().st_nlink != 1 or len(raw) > 256:
        raise ValueError('One public recipient file required')
    text = raw.decode('ascii').strip()
    if not re.fullmatch('age1[023456789acdefghjklmnpqrstuvwxyz]{58}', text):
        raise ValueError('Only one native age public recipient is supported')
    return path, sha256(path)


def review(directory, recipient_file, tool, *, expected_manifest_sha256):
    directory = kit.absolute(directory)
    proof = kit.verify(directory, expected_manifest_sha256=expected_manifest_sha256)
    recipient, recipient_sha = _recipient(recipient_file)
    if recipient.is_relative_to(directory):
        raise ValueError('Public recipient must be separate from the immutable kit')
    inventory = kit.inventory(directory)
    size = sum(item.get('size', 0) for item in inventory.values())
    if size > MAX_BYTES:
        raise ValueError('Reviewed private kit size limit')
    body = {'contract': CONTRACT, 'kit_manifest_sha256': proof['manifest_sha256'],
            'kit_inventory_sha256': kit.digest(inventory), 'recipient_sha256': recipient_sha,
            'age_sha256': tool['age_sha256'], 'bytes': size, 'retention': 'KEEP_ALL'}
    return body, inventory, kit.digest(body)


def seal(directory, recipient_file, tool, target, *, expected_manifest_sha256,
         expected_plan_sha256, acl_check=kit._default_acl, runner=_run):
    directory = kit.absolute(directory)
    body, inventory, plan_sha = review(directory, recipient_file, tool,
                                     expected_manifest_sha256=expected_manifest_sha256)
    if plan_sha != expected_plan_sha256:
        raise ValueError('Reviewed encryption plan differs')
    target = kit._new_target(target, [directory, kit.absolute(recipient_file)], acl_check)
    name = 'chronos_private_'+uuid.uuid4().hex+'.zip.age'
    cipher = target/name
    # Temporary plaintext is confined to the protected destination and removed
    # on close. No unencrypted archive is published, uploaded or retained.
    with tempfile.TemporaryFile(dir=target) as temporary:
        with zipfile.ZipFile(temporary, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=1) as archive:
            archive.writestr(INDEX, json.dumps(inventory, ensure_ascii=False))
            for relative, info in inventory.items():
                if relative == '.': continue
                source = directory/relative
                if info['kind'] == 'directory': archive.writestr(relative+'/', b'')
                else:
                    checksum=hashlib.sha256(); copied=0
                    with source.open('rb') as input_file, archive.open(relative,'w',force_zip64=True) as output_file:
                        while block:=input_file.read(1024**2):
                            checksum.update(block);copied+=len(block);output_file.write(block)
                    if copied!=info['size'] or checksum.hexdigest()!=info['sha256']:
                        raise ValueError('Private file changed during archive streaming')
        if kit.inventory(directory) != inventory or _recipient(recipient_file)[1] != body['recipient_sha256']:
            raise ValueError('Private kit or recipient changed during encryption preparation')
        temporary.seek(0)
        with cipher.open('xb') as output:
            runner(tool, ['--encrypt', '--recipients-file', str(kit.absolute(recipient_file))],
                   source=temporary, destination=output)
            output.flush(); os.fsync(output.fileno())
    if not cipher.is_file() or cipher.stat().st_size == 0:
        raise ValueError('Missing ciphertext')
    if kit.inventory(directory) != inventory or _recipient(recipient_file)[1] != body['recipient_sha256']:
        raise ValueError('Private kit or recipient changed during encryption')
    envelope = {**body, 'created_at': datetime.now(timezone.utc).isoformat(), 'plan_sha256': plan_sha,
                'cipher_file': name, 'cipher_sha256': sha256(cipher), 'cipher_bytes': cipher.stat().st_size,
                'activated': False, 'full_restore_certified': False}
    _new_json(target/'vault.json', envelope)
    return {'envelope_sha256': sha256(target/'vault.json'), 'cipher_sha256': envelope['cipher_sha256'],
            'encrypted': True, 'retention': 'KEEP_ALL', 'activated': False}


def inspect_envelope(path, expected_sha256):
    path = kit.absolute(path)
    if sha256(path) != expected_sha256:
        raise ValueError('Independent encrypted envelope SHA required')
    value = json.loads(path.read_text(encoding='utf-8'))
    fields = {'contract', 'kit_manifest_sha256', 'kit_inventory_sha256', 'recipient_sha256', 'age_sha256',
              'bytes', 'retention', 'created_at', 'plan_sha256', 'cipher_file', 'cipher_sha256', 'cipher_bytes',
              'activated', 'full_restore_certified'}
    if (not isinstance(value, dict) or set(value) != fields or value['contract'] != CONTRACT
            or value['activated'] is not False or value['full_restore_certified'] is not False
            or value['retention'] != 'KEEP_ALL'
            or not re.fullmatch(r'chronos_private_[0-9a-f]{32}\.zip\.age', value['cipher_file'])
            or any(not isinstance(value[key], str) or not re.fullmatch('[0-9a-f]{64}', value[key]) for key in
                   ('kit_manifest_sha256', 'kit_inventory_sha256', 'recipient_sha256', 'age_sha256', 'plan_sha256', 'cipher_sha256'))
            or any(type(value[key]) is not int or not 0 < value[key] <= MAX_BYTES+1024**3 for key in ('bytes', 'cipher_bytes'))):
        raise ValueError('Invalid encrypted envelope')
    cipher = kit.absolute(path.parent/value['cipher_file'])
    if (cipher.stat().st_nlink != 1 or cipher.stat().st_size != value['cipher_bytes']
            or sha256(cipher) != value['cipher_sha256']):
        raise ValueError('Ciphertext differs from reviewed envelope')
    return value, cipher


def _safe_name(name):
    path = PurePosixPath(name.rstrip('/'))
    if (not name or '\\' in name or path.is_absolute() or not path.parts
            or any(part in ('.', '..') or ':' in part or part.endswith(('.', ' '))
                   or part.split('.')[0].upper() in {'CON','PRN','AUX','NUL',*[f'COM{i}' for i in range(10)],
                                                   *[f'LPT{i}' for i in range(10)]} for part in path.parts)
            or path.as_posix() != name.rstrip('/')):
        raise ValueError('Unsafe encrypted archive member')
    return path.as_posix()


def restore(envelope_path, identity_file, tool, target, *, expected_envelope_sha256,
            acl_check=kit._default_acl, identity_check=kit.absolute, runner=_run):
    envelope, cipher = inspect_envelope(envelope_path, expected_envelope_sha256)
    identity = identity_check(identity_file)
    identity = kit.absolute(identity)
    if not identity.is_file() or identity.stat().st_nlink not in (0, 1):
        raise ValueError('Separate private identity file required')
    if identity.is_relative_to(kit.absolute(envelope_path).parent):
        raise ValueError('Private identity must not be stored in the encrypted bundle directory')
    target = kit._new_target(target, [cipher.parent, identity], acl_check)
    with tempfile.TemporaryFile(dir=target) as temporary, cipher.open('rb') as source:
        runner(tool, ['--decrypt', '--identity', str(identity)], source=source, destination=temporary)
        # age must authenticate the entire stream BEFORE any archive member is extracted.
        if temporary.tell() > MAX_BYTES+1024**3:
            raise ValueError('Decrypted archive exceeds size limit')
        temporary.seek(0)
        with zipfile.ZipFile(temporary) as archive:
            infos = archive.infolist()
            if len(infos) > kit.MAX_FILES+302 or sum(i.file_size for i in infos) > MAX_BYTES+64*1024**2:
                raise ValueError('Decrypted archive size/count limit')
            names = [_safe_name(i.filename) for i in infos]
            if len(set(n.casefold() for n in names)) != len(names) or names.count(INDEX) != 1:
                raise ValueError('Duplicate encrypted archive member')
            if archive.getinfo(INDEX).file_size > 64*1024**2:
                raise ValueError('Private inventory size limit')
            inventory = json.loads(archive.read(INDEX))
            if not isinstance(inventory, dict) or kit.digest(inventory) != envelope['kit_inventory_sha256']:
                raise ValueError('Private archive inventory mismatch')
            if set(names) != {INDEX} | (set(inventory)-{'.'}):
                raise ValueError('Private archive members differ')
            for info, name in zip(infos, names):
                if name == INDEX: continue
                expected = inventory[name]
                mode = info.external_attr >> 16
                if stat.S_ISLNK(mode) or (stat.S_IFMT(mode) not in (0, stat.S_IFREG, stat.S_IFDIR)):
                    raise ValueError('Linked or special archive member')
                output = target/name
                if expected['kind'] == 'directory':
                    if not info.is_dir() or info.file_size: raise ValueError('Archive directory mismatch')
                    output.mkdir(parents=True, exist_ok=True)
                elif expected['kind'] == 'file':
                    if info.is_dir() or info.file_size != expected['size']: raise ValueError('Archive file mismatch')
                    output.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(info) as input_file, output.open('xb') as destination:
                        while block := input_file.read(1024**2): destination.write(block)
                        destination.flush(); os.fsync(destination.fileno())
                    if sha256(output) != expected['sha256']: raise ValueError('Restored file SHA mismatch')
                else: raise ValueError('Unsupported inventory entry')
    if sha256(cipher) != envelope['cipher_sha256']:
        raise ValueError('Ciphertext changed during restore')
    proof = kit.verify(target, expected_manifest_sha256=envelope['kit_manifest_sha256'])
    if kit.inventory(target) != inventory:
        raise ValueError('Decrypted kit differs from selected inventory')
    _new_json(target.parent/(target.name+'.vault-proof.json'),
              {**proof, 'envelope_sha256': expected_envelope_sha256, 'decrypted_verified': True})
    return {**proof, 'decrypted_verified': True}


def deliver(envelope_path, config, *, expected_envelope_sha256, runner=None):
    """Upload exactly ciphertext+minimal envelope; never key/plaintext assets."""
    from drive_backup import _run as drive_run, md5
    runner = runner or drive_run
    value, cipher = inspect_envelope(envelope_path, expected_envelope_sha256)
    envelope_path = kit.absolute(envelope_path)
    objects = []
    remote_envelope = value['cipher_file']+'.json'
    for local, remote_name in ((cipher, cipher.name), (envelope_path, remote_envelope)):
        remote = config['remote_name']+':'+remote_name
        runner(config, ['copyto', str(local), remote, '--immutable', '--checksum'])
        metadata = json.loads(runner(config, ['lsjson', remote, '--stat', '--hash']))
        if (metadata.get('IsDir') is not False or not metadata.get('ID') or metadata.get('Size') != local.stat().st_size
                or metadata.get('Hashes', {}).get('md5') != md5(local)):
            raise ValueError('Encrypted provider read-back mismatch')
        objects.append({'name': remote_name, 'id': metadata['ID'], 'size': metadata['Size'], 'md5': md5(local)})
    inspect_envelope(envelope_path, expected_envelope_sha256)
    return {'contract': CONTRACT+'.delivery', 'envelope_sha256': expected_envelope_sha256,
            'root_folder_id': config['root_folder_id'], 'provider_objects': objects, 'ciphertext_only': True,
            'retention': 'KEEP_ALL', 'activated': False, 'full_restore_certified': False}


def retrieve(remote_name, config, target, *, expected_envelope_sha256, acl_check=kit._default_acl, runner=None):
    from drive_backup import _run as drive_run, md5
    runner = runner or drive_run
    if not re.fullmatch(r'chronos_private_[0-9a-f]{32}\.zip\.age\.json', remote_name):
        raise ValueError('Exact encrypted envelope filename required')
    target = kit._new_target(target, [], acl_check)
    for remote_file, local in ((remote_name, target/'vault.json'), (remote_name[:-5], target/remote_name[:-5])):
        remote = config['remote_name']+':'+remote_file
        runner(config, ['copyto', remote, str(local), '--immutable', '--checksum'])
        metadata = json.loads(runner(config, ['lsjson', remote, '--stat', '--hash']))
        if (metadata.get('IsDir') is not False or not metadata.get('ID') or metadata.get('Size') != local.stat().st_size
                or metadata.get('Hashes', {}).get('md5') != md5(local)):
            raise ValueError('Encrypted download read-back mismatch')
    value, _ = inspect_envelope(target/'vault.json', expected_envelope_sha256)
    if value['cipher_file'] != remote_name[:-5]: raise ValueError('Downloaded envelope filename mismatch')
    return {'download_verified': True, 'envelope_sha256': expected_envelope_sha256, 'activated': False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tool', type=Path, required=True)
    parser.add_argument('--operation', choices=('plan','seal','restore','upload','download'), default='plan')
    parser.add_argument('--kit', type=Path)
    parser.add_argument('--recipient', type=Path)
    parser.add_argument('--identity', type=Path)
    parser.add_argument('--envelope', type=Path)
    parser.add_argument('--remote-name')
    parser.add_argument('--drive-config', type=Path)
    parser.add_argument('--target', type=Path)
    parser.add_argument('--expected-sha256', required=True)
    parser.add_argument('--expected-plan-sha256')
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args(argv)
    try:
        tool = load_tool(args.tool)
        if args.operation == 'plan':
            body, _, plan_sha = review(args.kit,args.recipient,tool,expected_manifest_sha256=args.expected_sha256)
            result = {**body,'plan_sha256':plan_sha,'network_executed':False}
        elif not args.apply: raise ValueError('Explicit apply required')
        elif args.operation == 'seal':
            result = seal(args.kit,args.recipient,tool,args.target,expected_manifest_sha256=args.expected_sha256,
                          expected_plan_sha256=args.expected_plan_sha256)
        elif args.operation == 'restore':
            result = restore(args.envelope,args.identity,tool,args.target,expected_envelope_sha256=args.expected_sha256)
        else:
            from drive_backup import load
            config = load(args.drive_config)
            result = (deliver(args.envelope,config,expected_envelope_sha256=args.expected_sha256)
                      if args.operation == 'upload' else
                      retrieve(args.remote_name,config,args.target,expected_envelope_sha256=args.expected_sha256))
        print(json.dumps(result,ensure_ascii=False)); return 0
    except Exception:
        print(json.dumps({'ok':False,'reason':'ENCRYPTED_RECOVERY_FAILED','activated':False})); return 1


if __name__ == '__main__':
    raise SystemExit(main())

"""Orchestration tests use an explicitly fake helper. Real age round-trip is separate evidence."""
import io
import json
from pathlib import Path
import shutil
import zipfile

import pytest
import recovery_kit as kit
import recovery_vault as vault
from server_backup import sha256
from tests.test_recovery_kit import config, packed


def fake_helper(tool,args,*,source=None,destination=None):
    shutil.copyfileobj(source,destination)


@pytest.fixture
def sealed(config,tmp_path):
    directory,_=packed(config,tmp_path)
    recipient=tmp_path/'recipient.txt';recipient.write_text('age1'+'q'*58+'\n')
    tool={'age_sha256':'a'*64}
    body,inventory,plan=vault.review(directory,recipient,tool,expected_manifest_sha256=sha256(directory/'kit.json'))
    target=tmp_path/'encrypted'
    proof=vault.seal(directory,recipient,tool,target,expected_manifest_sha256=sha256(directory/'kit.json'),
                     expected_plan_sha256=plan,acl_check=lambda _:None,runner=fake_helper)
    return directory,target,proof,recipient,tool


def test_new_restore_checks_full_kit_and_minimal_envelope(sealed,tmp_path):
    original,target,proof,recipient,tool=sealed
    identity=tmp_path/'identity.txt';identity.write_text('fake test identity only')
    envelope=target/'vault.json';raw=envelope.read_text()
    assert all(text not in raw for text in ('raw.txt','CREDENTIALS','source_path','AGE-SECRET-KEY','originals'))
    result=vault.restore(envelope,identity,tool,tmp_path/'restored',expected_envelope_sha256=proof['envelope_sha256'],
                         acl_check=lambda _:None,runner=fake_helper)
    assert result['decrypted_verified'] and not result['activated'] and not result['full_restore_certified']
    assert kit.inventory(original)==kit.inventory(tmp_path/'restored')
    assert sorted(p.name for p in target.iterdir())==sorted(['vault.json',json.loads(raw)['cipher_file']])


def test_alternate_vault_requires_exact_format_and_reuses_authenticated_restore(sealed, tmp_path):
    original, _, _, recipient, tool = sealed
    manifest = sha256(original/'kit.json')
    protected = []
    format = vault.VaultFormat('chronos.test_isolated_recovery.v1', kit.verify, 10_000_000, 100, 65_536,
                               protect_restored=lambda path, *, directory: protected.append((path, directory)))
    _, _, plan = vault.review(original, recipient, tool, expected_manifest_sha256=manifest, vault_format=format)
    target = tmp_path/'separate_format'
    proof = vault.seal(original, recipient, tool, target, expected_manifest_sha256=manifest,
                       expected_plan_sha256=plan, acl_check=lambda _:None, runner=fake_helper, vault_format=format)
    envelope = target/'vault.json'
    with pytest.raises(ValueError, match='Invalid encrypted envelope'):
        vault.inspect_envelope(envelope, proof['envelope_sha256'])
    identity = tmp_path/'identity.txt'
    identity.write_text('fake only')
    restored = vault.restore(envelope, identity, tool, tmp_path/'separate_restored',
                             expected_envelope_sha256=proof['envelope_sha256'], acl_check=lambda _:None,
                             runner=fake_helper, vault_format=format)
    assert restored['decrypted_verified'] and kit.inventory(original) == kit.inventory(tmp_path/'separate_restored')
    assert protected[0] == (tmp_path/'separate_restored', True) and len(protected) == len(kit.inventory(original))


def test_corrupt_cipher_or_wrong_independent_hash_blocks_before_restore(sealed,tmp_path):
    _,target,proof,recipient,tool=sealed
    identity=tmp_path/'identity';identity.write_text('fake')
    with pytest.raises(ValueError):vault.restore(target/'vault.json',identity,tool,tmp_path/'absent',expected_envelope_sha256='0'*64,acl_check=lambda _:None)
    cipher=target/json.loads((target/'vault.json').read_text())['cipher_file'];cipher.write_bytes(b'tampered')
    with pytest.raises(ValueError):vault.restore(target/'vault.json',identity,tool,tmp_path/'absent',expected_envelope_sha256=proof['envelope_sha256'],acl_check=lambda _:None)
    assert not (tmp_path/'absent').exists()


def test_helper_failure_has_no_success_manifest_and_no_extracted_files(sealed,tmp_path):
    _,target,proof,recipient,tool=sealed
    identity=tmp_path/'identity';identity.write_text('fake')
    def failed(*a,**k):k['destination'].write(b'partial sensitive bytes');raise ValueError('failed')
    with pytest.raises(ValueError):vault.restore(target/'vault.json',identity,tool,tmp_path/'failed',expected_envelope_sha256=proof['envelope_sha256'],acl_check=lambda _:None,runner=failed)
    assert list((tmp_path/'failed').iterdir())==[]
    assert not (tmp_path/'failed.vault-proof.json').exists()


@pytest.mark.parametrize('name',['../outside','/root','C:/escape','a\\b','a/../b','a//b','./x','NUL','x.','x/COM1.txt'])
def test_portable_archive_paths_reject_windows_and_posix_escape(name):
    with pytest.raises(ValueError):vault._safe_name(name)


def test_review_change_and_private_key_instead_of_recipient_rejected(sealed,tmp_path):
    original,target,proof,recipient,tool=sealed
    before=vault.review(original,recipient,tool,expected_manifest_sha256=sha256(original/'kit.json'))[2]
    recipient.write_text('age1'+'p'*58)
    with pytest.raises(ValueError):vault.seal(original,recipient,tool,tmp_path/'absent',expected_manifest_sha256=sha256(original/'kit.json'),expected_plan_sha256=before,acl_check=lambda _:None)
    assert not (tmp_path/'absent').exists()
    recipient.write_text('AGE-SECRET-KEY-TEST-DO-NOT-USE')
    with pytest.raises(ValueError):vault.review(original,recipient,tool,expected_manifest_sha256=sha256(original/'kit.json'))


def test_delivery_uploads_only_cipher_and_minimal_envelope_then_reads_provider(sealed):
    _,target,proof,recipient,tool=sealed
    config={'remote_name':'private','root_folder_id':'abcdefghijk'}
    runner,uploaded,calls=provider()
    result=vault.deliver(target/'vault.json',config,expected_envelope_sha256=proof['envelope_sha256'],runner=runner)
    assert result['ciphertext_only'] and len(uploaded)==2
    assert [args[0] for args in calls].count('copyto')==2
    assert all(not item['reused'] for item in result['provider_objects'])
    assert result['retention']=='KEEP_ALL'


def test_changed_helper_and_non_public_recipient_are_refused(tmp_path):
    config={'schema_version':1,'version':'v1.3.2','age_exe':str(tmp_path/'age'),'age_sha256':'0'*64,
            'keygen_exe':str(tmp_path/'keygen'),'keygen_sha256':'0'*64}
    path=tmp_path/'tool.json';path.write_text(json.dumps(config))
    with pytest.raises(ValueError):vault.load_tool(path)


def provider():
    """Stable IDs, exact-name listing and immutable transfers, including duplicates."""
    import hashlib
    uploaded={};calls=[]
    def runner(config,args):
        calls.append(args)
        if args[0]=='copyto':
            if args[1].startswith(config['remote_name']+':'):
                Path(args[2]).write_bytes(uploaded[args[1].split(':',1)[1]])
            else:
                name=args[2].split(':',1)[1]
                assert name not in uploaded, 'Must reconcile, never overwrite'
                uploaded[name]=Path(args[1]).read_bytes()
            return ''
        assert args[0]=='lsjson' and '--include' in args and '--stat' not in args
        name=args[args.index('--include')+1][1:]
        if name not in uploaded:return '[]'
        data=uploaded[name]
        return json.dumps([{'Name':name,'Path':name,'IsDir':False,'ID':'object-'+name,
                            'Size':len(data),'Hashes':{'md5':hashlib.md5(data).hexdigest()}}])
    return runner,uploaded,calls


def test_reentry_after_unknown_upload_reuses_exact_ciphertext(sealed):
    from drive_backup import DeliveryError
    _,target,proof,_,_=sealed
    runner,uploaded,calls=provider()
    config={'remote_name':'private','root_folder_id':'abcdefghijk'}
    def interrupted(config,args):
        result=runner(config,args)
        if args[0]=='copyto':raise DeliveryError('lost response')
        return result
    with pytest.raises(DeliveryError):
        vault.deliver(target/'vault.json',config,expected_envelope_sha256=proof['envelope_sha256'],runner=interrupted)
    assert len(uploaded)==1 and sum(args[0]=='copyto' for args in calls)==1
    result=vault.deliver(target/'vault.json',config,expected_envelope_sha256=proof['envelope_sha256'],runner=runner)
    assert [item['reused'] for item in result['provider_objects']]==[True,False]
    assert sum(args[0]=='copyto' for args in calls)==2
    again=vault.deliver(target/'vault.json',config,expected_envelope_sha256=proof['envelope_sha256'],runner=runner)
    assert all(item['reused'] for item in again['provider_objects'])
    assert sum(args[0]=='copyto' for args in calls)==2


@pytest.mark.parametrize('failure',['partial','duplicate','unknown','envelope_conflict'])
def test_preexisting_conflict_or_unknown_never_uploads(sealed,failure):
    from drive_backup import DeliveryError
    _,target,proof,_,_=sealed
    runner,uploaded,calls=provider()
    name=json.loads((target/'vault.json').read_text())['cipher_file']
    if failure=='envelope_conflict':uploaded[name+'.json']=b'old conflicting envelope'
    else:uploaded[name]=b'partial upload'
    def broken(config,args):
        if failure=='unknown':raise DeliveryError('list failed')
        result=runner(config,args)
        if failure=='duplicate' and name in args[-1]:
            items=json.loads(result);return json.dumps(items+items)
        return result
    with pytest.raises(DeliveryError):
        vault.deliver(target/'vault.json',{'remote_name':'private'},expected_envelope_sha256=proof['envelope_sha256'],runner=broken)
    assert not any(args[0]=='copyto' for args in calls)


@pytest.mark.parametrize('change',['local','envelope','id','hash'])
def test_changes_during_upload_cannot_certify_delivery(sealed,change):
    from drive_backup import DeliveryError
    _,target,proof,_,_=sealed
    runner,uploaded,calls=provider()
    def changed(config,args):
        result=runner(config,args)
        if args[0]=='copyto' and change in ('local','envelope'):
            path=Path(args[1]) if change=='local' else target/'vault.json'
            path.write_bytes(path.read_bytes()+b'changed')
        if args[0]=='lsjson' and len(uploaded)==2 and change in ('id','hash'):
            items=json.loads(result)
            if items:
                if change=='id':items[0]['ID']+='changed'
                else:items[0]['Hashes']['md5']='0'*32
            return json.dumps(items)
        return result
    with pytest.raises((ValueError,DeliveryError)):
        vault.deliver(target/'vault.json',{'remote_name':'private'},expected_envelope_sha256=proof['envelope_sha256'],runner=changed)


def test_large_delivery_download_roundtrip_preserves_independent_sha(sealed,tmp_path):
    _,target,proof,_,_=sealed
    runner,uploaded,calls=provider()
    config={'remote_name':'private','root_folder_id':'abcdefghijk'}
    delivery=vault.deliver(target/'vault.json',config,expected_envelope_sha256=proof['envelope_sha256'],runner=runner,profile='recovery_large')
    name=delivery['provider_objects'][1]['name']
    result=vault.retrieve(name,config,tmp_path/'download',expected_envelope_sha256=proof['envelope_sha256'],
                          runner=runner,acl_check=lambda _:None,profile='recovery_large')
    assert result['download_verified'] and not result['full_restore_certified'] and not result['activated']
    assert sha256(tmp_path/'download/vault.json')==proof['envelope_sha256']
    uploaded[name]+=b'wrong independent SHA'
    before=len(calls)
    with pytest.raises(ValueError,match='envelope SHA'):
        vault.retrieve(name,config,tmp_path/'wrong',expected_envelope_sha256=proof['envelope_sha256'],
                       runner=runner,acl_check=lambda _:None)
    assert sum(args[0]=='copyto' for args in calls[before:])==1


def test_large_budget_only_used_for_cipher_copy(sealed,tmp_path,monkeypatch):
    import drive_backup
    _,target,proof,_,_=sealed
    runner,uploaded,calls=provider();profiles=[]
    def profiled(config,args,*,profile='periodic'):
        profiles.append((args,profile));return runner(config,args)
    monkeypatch.setattr(drive_backup,'_run',profiled)
    config={'remote_name':'private','root_folder_id':'abcdefghijk'}
    delivery=vault.deliver(target/'vault.json',config,expected_envelope_sha256=proof['envelope_sha256'],profile='recovery_large')
    vault.retrieve(delivery['provider_objects'][1]['name'],config,tmp_path/'download',
                   expected_envelope_sha256=proof['envelope_sha256'],acl_check=lambda _:None,profile='recovery_large')
    copies=[(args,profile) for args,profile in profiles if args[0]=='copyto']
    assert [profile for args,profile in copies]==['recovery_large','periodic','periodic','recovery_large']


@pytest.mark.parametrize('profile',['unbounded',None,600])
def test_unknown_profiles_rejected_before_remote_or_target_creation(tmp_path,profile):
    from drive_backup import DeliveryError
    def forbidden(*_):raise AssertionError('network forbidden')
    with pytest.raises(DeliveryError,match='profile'):
        vault.retrieve('unused',{},tmp_path/'absent',expected_envelope_sha256='a'*64,
                       runner=forbidden,acl_check=lambda _:None,profile=profile)
    assert not (tmp_path/'absent').exists()

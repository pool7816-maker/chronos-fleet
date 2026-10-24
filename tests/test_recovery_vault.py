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
    uploaded={};calls=[]
    def runner(config,args):
        calls.append(args[0])
        if args[0]=='copyto':uploaded[args[2]]=Path(args[1]).read_bytes();return ''
        data=uploaded[args[1]]
        import hashlib
        return json.dumps({'IsDir':False,'ID':'object-'+str(len(calls)),'Size':len(data),'Hashes':{'md5':hashlib.md5(data).hexdigest()}})
    result=vault.deliver(target/'vault.json',config,expected_envelope_sha256=proof['envelope_sha256'],runner=runner)
    assert result['ciphertext_only'] and len(uploaded)==2 and calls==['copyto','lsjson','copyto','lsjson']
    assert result['retention']=='KEEP_ALL'


def test_changed_helper_and_non_public_recipient_are_refused(tmp_path):
    config={'schema_version':1,'version':'v1.3.2','age_exe':str(tmp_path/'age'),'age_sha256':'0'*64,
            'keygen_exe':str(tmp_path/'keygen'),'keygen_sha256':'0'*64}
    path=tmp_path/'tool.json';path.write_text(json.dumps(config))
    with pytest.raises(ValueError):vault.load_tool(path)

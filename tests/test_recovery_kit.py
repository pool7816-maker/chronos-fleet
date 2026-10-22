"""Only synthetic files/disposable DB snapshots, never real private assets."""
import copy
import json
import os
from pathlib import Path

import pytest
import recovery_kit as kit
from server_backup import create_backup, sha256


@pytest.fixture
def config(temp_db, tmp_path):
    backup=tmp_path/'backups';backup.mkdir()
    manifest=create_backup(temp_db.path,backup)
    originals=tmp_path/'originals';originals.mkdir()
    assets=[]
    for role in sorted(kit.ROLES):
        root=originals/role;root.mkdir();(root/'raw.txt').write_text('원문\n '+role,encoding='utf-8')
        (root/'empty').mkdir()
        assets.append({'role':role,'path':str(root)})
    return {'schema_version':1,'database_manifest':str(manifest),'assets':assets}


def packed(config,tmp_path):
    target=tmp_path/'kit'
    proof=kit.pack(config,target,expected_plan_sha256=kit.digest(config),acl_check=lambda _:None)
    return target,proof


def test_plan_new_pack_restore_all_roles_preserve_originals_and_opaque_credentials(config,tmp_path):
    before={a['path']:kit.inventory(a['path']) for a in config['assets']}
    plan=kit.inspect(config);assert not (tmp_path/'kit').exists()
    target,proof=packed(config,tmp_path)
    assert proof['local_assets_verified'] and not proof['full_restore_certified'] and not proof['cloud_verified']
    for source,inventory in before.items():assert kit.inventory(source)==inventory
    original_hash=sha256(target/'kit.json')
    restored=tmp_path/'restored'
    result=kit.restore(target,restored,expected_manifest_sha256=original_hash,acl_check=lambda _:None)
    assert result['restored_to_new_directory'] and not result['activated']
    assert kit.inventory(target)==kit.inventory(restored)
    assert (tmp_path/'restored.recovery-proof.json').is_file()
    assert not any('raw.txt' in k for k in result)


def test_plan_or_target_conflict_has_no_overwrite(config,tmp_path):
    target=tmp_path/'blocked';target.mkdir();(target/'preserve.txt').write_text('original')
    with pytest.raises(ValueError):kit.pack(config,target,expected_plan_sha256=kit.digest(config),acl_check=lambda _:None)
    assert (target/'preserve.txt').read_text()=='original'
    with pytest.raises(ValueError):kit.pack(config,tmp_path/'absent',expected_plan_sha256='0'*64,acl_check=lambda _:None)
    assert not (tmp_path/'absent').exists()


def test_missing_roles_overlapping_roots_and_live_sqlite_are_rejected(config,tmp_path):
    with pytest.raises(ValueError):kit.inspect({**config,'assets':config['assets'][:-1]})
    overlap=copy.deepcopy(config);overlap['assets'][1]['path']=overlap['assets'][0]['path']
    with pytest.raises(ValueError):kit.inspect(overlap)
    (Path(config['assets'][0]['path'])/'live.db').write_bytes(b'never copied')
    with pytest.raises(ValueError):kit.inspect(config)


def test_source_changes_during_copy_leaves_incomplete_output_without_valid_manifest(config,tmp_path,monkeypatch):
    target=tmp_path/'incomplete';original=kit._copy_new;changed=[]
    def copy_file(source,destination):
        original(source,destination)
        if Path(source).name=='raw.txt' and not changed:
            Path(source).write_text('changed');changed.append(True)
    monkeypatch.setattr(kit,'_copy_new',copy_file)
    with pytest.raises(ValueError):kit.pack(config,target,expected_plan_sha256=kit.digest(config),acl_check=lambda _:None)
    assert target.exists() and not (target/'kit.json').exists()


def test_changed_missing_or_extra_assets_and_wrong_manifest_hash_fail_verification(config,tmp_path):
    target,proof=packed(config,tmp_path)
    with pytest.raises(ValueError):kit.verify(target,expected_manifest_sha256='0'*64)
    raw=next((target/'assets').rglob('raw.txt'));original=raw.read_bytes();raw.write_bytes(b'tampered')
    with pytest.raises(ValueError):kit.verify(target,expected_manifest_sha256=proof['manifest_sha256'])
    raw.write_bytes(original);(target/'unexpected.txt').write_text('extra')
    with pytest.raises(ValueError):kit.verify(target,expected_manifest_sha256=proof['manifest_sha256'])


def test_target_cannot_be_nested_under_private_source_or_restore_kit(config,tmp_path):
    nested=Path(config['assets'][0]['path'])/'target'
    with pytest.raises(ValueError):kit.pack(config,nested,expected_plan_sha256=kit.digest(config),acl_check=lambda _:None)
    target,proof=packed(config,tmp_path)
    with pytest.raises(ValueError):kit.restore(target,target/'nested',expected_manifest_sha256=proof['manifest_sha256'],acl_check=lambda _:None)


def test_private_acl_failure_precedes_creation_and_does_not_reveal_source(config,tmp_path):
    def denied(_):raise ValueError('protected root required')
    with pytest.raises(ValueError):kit.pack(config,tmp_path/'denied',expected_plan_sha256=kit.digest(config),acl_check=denied)
    assert not (tmp_path/'denied').exists()


@pytest.mark.parametrize('name',['../escape','/absolute','C:/private','a\\b','a/../b','a//b','./data'])
def test_malicious_manifest_path_rejected(name):
    with pytest.raises(ValueError):kit._relative(name)


def test_default_cli_is_offline_plan(tmp_path,capsys):
    assert kit.main([])==0
    value=json.loads(capsys.readouterr().out)
    assert not value['network_executed'] and not value['writes'] and not value['activated']
    assert kit.main(['--apply'])==1


def test_hardlink_and_count_limit_are_rejected(config,tmp_path,monkeypatch):
    source=Path(config['assets'][0]['path'])/'raw.txt'
    os.link(source,tmp_path/'alias.txt')
    with pytest.raises(ValueError):kit.inspect(config)
    monkeypatch.setattr(kit,'MAX_FILES',1)
    with pytest.raises(ValueError):kit.inventory(config['assets'][1]['path'])

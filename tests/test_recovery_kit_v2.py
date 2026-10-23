"""Content review and database-backed original-text coverage on disposable files."""
import copy
import json
from pathlib import Path
import sqlite3

import pytest
import recovery_kit as kit
from server_backup import create_backup, readonly, sha256


@pytest.fixture
def config(tmp_path):
    source = tmp_path/'originals.db'
    with sqlite3.connect(source) as con:
        con.execute('CREATE TABLE external_intelligence(id INTEGER PRIMARY KEY, raw_text TEXT)')
        con.execute('INSERT INTO external_intelligence VALUES(1,?)', ('  보존할 원문\n줄바꿈\u2028끝  ',))
        con.execute('INSERT INTO external_intelligence VALUES(2,NULL)')
    backups = tmp_path/'backups';backups.mkdir()
    manifest = create_backup(source, backups)
    originals = tmp_path/'originals';originals.mkdir()
    assets=[]
    for role in sorted(kit.ROLES-{'ORIGINAL_TEXT'}):
        path=originals/role;path.mkdir()
        (path/'raw.txt').write_text('synthetic '+role,encoding='utf-8')
        (path/'empty').mkdir()
        assets.append({'role':role,'path':str(path)})
    return {'schema_version':2,'database_manifest':str(manifest),
            'database_roles':['ORIGINAL_TEXT'],'assets':assets}


def pack(config,tmp_path):
    target=tmp_path/'kit'
    proof=kit.pack(config,target,expected_plan_sha256=kit.inspect(config)['plan_sha256'],acl_check=lambda _:None)
    return target,proof


def test_db_originals_and_six_file_roles_restore_without_fabricated_original_directory(config,tmp_path):
    original=copy.deepcopy(config)
    plan=kit.inspect(config)
    assert plan['database_roles']['ORIGINAL_TEXT']['table_inventory']['rows']==2
    assert plan['plan_sha256'] != kit.digest(config)
    target,proof=pack(config,tmp_path)
    value=json.loads((target/'kit.json').read_text(encoding='utf-8'))
    assert value['contract']==kit.CONTRACT_V2 and 'ORIGINAL_TEXT' not in value['roles'].values()
    assert '보존할 원문' not in (target/'kit.json').read_text(encoding='utf-8')
    assert proof['database_roles']==['ORIGINAL_TEXT'] and proof['content_bound']
    restored=tmp_path/'restored'
    restored_proof=kit.restore(target,restored,expected_manifest_sha256=proof['manifest_sha256'],acl_check=lambda _:None)
    assert restored_proof['local_assets_verified'] and not restored_proof['activated']
    db_manifest=json.loads((restored/value['database_manifest']).read_text(encoding='utf-8'))
    with readonly((restored/value['database_manifest']).parent/db_manifest['database_file']) as con:
        rows=con.execute('SELECT id,raw_text FROM external_intelligence ORDER BY id').fetchall()
    assert rows==[(1,'  보존할 원문\n줄바꿈\u2028끝  '),(2,None)]
    assert config==original


def test_content_change_after_review_rejected_before_creating_target(config,tmp_path):
    reviewed=kit.inspect(config)['plan_sha256']
    (Path(config['assets'][0]['path'])/'raw.txt').write_text('changed after selection',encoding='utf-8')
    assert kit.inspect(config)['plan_sha256'] != reviewed
    with pytest.raises(ValueError,match='Reviewed private plan differs'):
        kit.pack(config,tmp_path/'blocked',expected_plan_sha256=reviewed,acl_check=lambda _:None)
    assert not (tmp_path/'blocked').exists()


def test_database_manifest_bytes_are_bound_even_when_snapshot_content_is_identical(config,tmp_path):
    reviewed=kit.inspect(config)['plan_sha256']
    manifest=Path(config['database_manifest'])
    value=json.loads(manifest.read_text(encoding='utf-8'));value['operator_note']='new metadata'
    manifest.write_text(json.dumps(value),encoding='utf-8')
    with pytest.raises(ValueError,match='Reviewed private plan differs'):
        kit.pack(config,tmp_path/'blocked',expected_plan_sha256=reviewed,acl_check=lambda _:None)
    assert not (tmp_path/'blocked').exists()


@pytest.mark.parametrize('roles', [['RESEARCH'],['ORIGINAL_TEXT','ORIGINAL_TEXT'], 'ORIGINAL_TEXT',
                                 {'ORIGINAL_TEXT':True},[['ORIGINAL_TEXT']],[]])
def test_unsupported_duplicate_or_missing_database_roles_fail_closed(config,roles):
    with pytest.raises(ValueError):kit.inspect({**config,'database_roles':roles})


@pytest.mark.parametrize('table_sql', ['CREATE TABLE other(raw_text TEXT)',
                                     'CREATE TABLE external_intelligence(summary TEXT)',
                                     'CREATE VIEW external_intelligence AS SELECT 1 AS raw_text'])
def test_db_role_requires_actual_table_and_original_column(config,tmp_path,table_sql):
    source=tmp_path/'missing.db'
    with sqlite3.connect(source) as con:con.execute(table_sql)
    backup=tmp_path/'missing-backup';backup.mkdir()
    manifest=create_backup(source,backup)
    with pytest.raises(ValueError,match='Original text table/column missing'):
        kit.inspect({**config,'database_manifest':str(manifest)})


def test_claimed_db_coverage_is_rechecked_against_restored_bundle(config,tmp_path):
    target,_=pack(config,tmp_path)
    manifest=target/'kit.json';value=json.loads(manifest.read_text(encoding='utf-8'))
    value['review']['database_roles']['ORIGINAL_TEXT']['table_inventory']['rows']=999
    value['plan_sha256']=kit.digest(value['review'])
    manifest.write_text(json.dumps(value),encoding='utf-8')
    with pytest.raises(ValueError,match='Database storage coverage differs'):
        kit.verify(target,expected_manifest_sha256=sha256(manifest))


def test_file_inventory_cannot_be_rebased_without_updating_review(config,tmp_path):
    target,_=pack(config,tmp_path)
    manifest=target/'kit.json';value=json.loads(manifest.read_text(encoding='utf-8'))
    (target/'assets/0/raw.txt').write_text('changed stored file',encoding='utf-8')
    value['inventory']=kit.inventory(target);value['inventory'].pop('kit.json')
    manifest.write_text(json.dumps(value),encoding='utf-8')
    with pytest.raises(ValueError,match='Stored private asset differs'):
        kit.verify(target,expected_manifest_sha256=sha256(manifest))


def test_role_claim_must_map_to_an_existing_reviewed_asset_root(config,tmp_path):
    target,_=pack(config,tmp_path)
    manifest=target/'kit.json';value=json.loads(manifest.read_text(encoding='utf-8'))
    value['roles']['99']=value['roles'].pop('0')
    manifest.write_text(json.dumps(value),encoding='utf-8')
    with pytest.raises(ValueError,match='Every reviewed asset'):
        kit.verify(target,expected_manifest_sha256=sha256(manifest))


def test_database_and_external_originals_can_both_be_selected(config,tmp_path):
    original=tmp_path/'external-original.txt';original.write_text('separate selected source',encoding='utf-8')
    config={**config,'assets':config['assets']+[{'role':'ORIGINAL_TEXT','path':str(original)}]}
    target,proof=pack(config,tmp_path)
    assert proof['content_bound'] and proof['database_roles']==['ORIGINAL_TEXT']
    assert kit.verify(target,expected_manifest_sha256=proof['manifest_sha256'])['local_assets_verified']

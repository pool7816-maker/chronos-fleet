import hashlib,json

import pytest

import broker_recovery_inventory as inventory
import broker_review_store as original
import platform_broker_trades as trades
import platform_broker_dividends as dividends
import platform_broker_toss_trades as toss_trades
import platform_broker_fx as fx


def test_recovery_includes_both_enrollments_and_the_original_source_chain(tmp_path,monkeypatch):
    for name,module,reader in [('meritz',trades,'read_enrollment'),('toss',dividends,'_enrollment'),('toss-trades',toss_trades,'read_enrollment'),('fx',fx,'read_enrollment')]:
        path=tmp_path/(name+'.json');path.write_text('{}',encoding='utf-8')
        monkeypatch.setattr(module,'CONFIG',path);monkeypatch.setattr(module,reader,lambda:{})
    index=tmp_path/'index';index.mkdir();folder=tmp_path/'source-1';folder.mkdir()
    attempt='a'*32
    for suffix in ('started','finished'):(index/f'{attempt}_{suffix}.json').write_text('{}',encoding='utf-8')
    raw=b'{"private_source":"synthetic"}'
    (folder/'meritz_history.json').write_bytes(raw)
    manifest={'files':{'meritz_history.json':{'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}}}
    encoded=json.dumps(manifest).encode();(folder/'review_manifest.json').write_bytes(encoded)
    monkeypatch.setattr(original,'OUTPUT_ROOT',tmp_path);monkeypatch.setattr(original,'INDEX_ROOT',index)
    pin={'attempt_id':attempt,'source_folder':folder.name,'manifest_sha256':hashlib.sha256(encoded).hexdigest()}
    monkeypatch.setattr(original,'_read_latest_sources',lambda:(pin,{}))
    monkeypatch.setattr(inventory.collection,'_read_bound',lambda p,**kwargs:p.read_bytes())
    entries=inventory._import_entries()
    paths=[r[0] for r in entries]
    assert 'imports/meritz/enrollment.json' in paths and 'imports/toss/enrollment.json' in paths
    assert 'imports/toss-trades/enrollment.json' in paths
    assert 'imports/fx/enrollment.json' in paths
    assert len([p for p in paths if '/review-index/' in p])==2
    assert any(p.endswith('/meritz_history.json') for p in paths)
    assert all(inventory.validate_logical_path(p)==p for p in paths)


@pytest.mark.parametrize('path',['imports/meritz/private-key.json','imports/toss/../enrollment.json',
                               'imports/review-source/../account.json','imports/review-index/credentials.json'])
def test_private_key_or_arbitrary_file_is_not_a_recovery_role(path):
    with pytest.raises(ValueError):inventory.validate_logical_path(path)

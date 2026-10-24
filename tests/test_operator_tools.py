"""Special tools preserve reviewed inputs; no import or plan can mutate production."""
import json
import socket
from pathlib import Path

import pytest
import database
import operator_tools as tools
from server_backup import create_backup


def source(tmp_path,content='date,keyword,value\n2026-01-02,VIX,12.5\n'):
    path=tmp_path/'input.csv';path.write_text(content,encoding='utf-8');return path


def test_csv_plan_is_offline_without_database_resolution(tmp_path,monkeypatch):
    monkeypatch.setattr(database,'require_database_path',lambda *a,**k:pytest.fail('plan opens no DB'))
    value,checksum=tools.review('CSV_BACKFILL',source(tmp_path))
    assert value['rows']==1 and value['csv_maintenance_window_required'] and not value['network_executed']
    assert len(checksum)==64


@pytest.mark.parametrize('content',[
    'date,keyword,value\n2026-01-02,UNRECOGNIZED,1\n',
    'date,keyword,value\n2026-01-02,VIX,nan\n',
    'date,keyword,value\n2026-01-02,VIX,1\n2026-01-02,VIX,2\n',
    'date,keyword,value\n2099-01-01,VIX,1\n',
    'date,keyword,value,secret\n2026-01-02,VIX,1,x\n',
])
def test_csv_unknown_or_malformed_rows_are_not_silently_coerced(tmp_path,content):
    with pytest.raises(ValueError):tools.review('CSV_BACKFILL',source(tmp_path,content))


def test_api_only_csv_cannot_grant_itself_a_write_channel(temp_db,tmp_path,monkeypatch):
    import write_authority,collect_lease
    monkeypatch.setattr(collect_lease,'assert_primary_writer',lambda:None)
    monkeypatch.setattr(write_authority,'policy',lambda:'API_ONLY')
    path=source(tmp_path);_,checksum=tools.review('CSV_BACKFILL',path)
    with pytest.raises(ValueError):tools.apply('CSV_BACKFILL',path,tmp_path/'new',expected_plan_sha256=checksum,maintenance_window_confirmed=True,acl_check=lambda _:None)
    assert not (tmp_path/'new').exists() and temp_db.count('market_indicators')==0


def test_reviewed_csv_uses_verified_backup_lease_and_atomic_lineage(temp_db,tmp_path,monkeypatch):
    import collect_lease
    monkeypatch.setattr(collect_lease,'assert_primary_writer',lambda *a:socket.gethostname())
    path=source(tmp_path);manifest=create_backup(temp_db.path,tmp_path/'backups')
    _,checksum=tools.review('CSV_BACKFILL',path,manifest)
    result=tools.apply('CSV_BACKFILL',path,tmp_path/'new',expected_plan_sha256=checksum,backup_manifest=manifest,
                       maintenance_window_confirmed=True,acl_check=lambda _:None)
    assert result['rows']==1 and not result['historical_publication_certified']
    with database.db_session() as con:
        assert con.execute('SELECT date,keyword,value FROM market_indicators').fetchall()==[('2026-01-02','VIX',12.5)]
        row=con.execute('SELECT source,observation_date,run_id,inputs_json FROM indicator_meta').fetchone()
        assert row[:3]==('manual_backfill','2026-01-02',result['run_id'])
        assert json.loads(row[3])['historical_publication_certified'] is False
    assert (tmp_path/'new/completed.json').is_file()
    assert collect_lease.get_active_lease() is None


def test_changed_database_or_csv_is_rejected_without_indicator_mutation(temp_db,tmp_path,monkeypatch):
    import collect_lease
    monkeypatch.setattr(collect_lease,'assert_primary_writer',lambda *a:socket.gethostname())
    path=source(tmp_path);manifest=create_backup(temp_db.path,tmp_path/'backups')
    _,checksum=tools.review('CSV_BACKFILL',path,manifest)
    with database.db_session(write=True) as con:con.execute("INSERT INTO manual_indicators(date,keyword,value) VALUES('2026-01-02','TEST',1)")
    with pytest.raises(ValueError):tools.apply('CSV_BACKFILL',path,tmp_path/'failed',expected_plan_sha256=checksum,backup_manifest=manifest,
                       maintenance_window_confirmed=True,acl_check=lambda _:None)
    assert temp_db.count('market_indicators')==0 and (tmp_path/'failed/pending.json').is_file()
    path.write_text('date,keyword,value\n2026-01-02,VIX,99\n')
    with pytest.raises(ValueError):tools.apply('CSV_BACKFILL',path,tmp_path/'absent',expected_plan_sha256=checksum,backup_manifest=manifest,
                       maintenance_window_confirmed=True,acl_check=lambda _:None)
    assert not (tmp_path/'absent').exists()

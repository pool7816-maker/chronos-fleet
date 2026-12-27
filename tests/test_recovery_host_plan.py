from copy import deepcopy
from datetime import datetime, timezone
import re
import socket

import pytest
from server_backup import create_backup, sha256
import recovery_host_plan as planner

pytestmark = pytest.mark.windows_only


def reviewed_now():
    return datetime.now(timezone.utc).isoformat()


@pytest.fixture(params=[14, 15, 16, "16_without_15",17,18])
def selected(temp_db,tmp_path,request):
    with temp_db.conn() as con:
        if request.param!=18:
            from broker_fx_schema import STATEMENTS as fx
            for statement in reversed(fx):
                parts=statement.split()
                con.execute(f"DROP {parts[1]} {parts[2]}")
            con.execute("DELETE FROM schema_migrations WHERE version=18")
        if request.param not in (17,18):
            from broker_toss_trade_schema import STATEMENTS as toss
            for statement in reversed(toss):
                parts=statement.split()
                con.execute(f"DROP {parts[1]} {parts[2]}")
            con.execute('DELETE FROM schema_migrations WHERE version=17')
        if request.param in (14, 15):
            from broker_trade_import_schema import STATEMENTS
            for statement in reversed(STATEMENTS):
                parts = statement.split()
                con.execute(f"DROP {parts[1]} {parts[2]}")
            con.execute("DELETE FROM schema_migrations WHERE version=16")
    if request.param in (14, "16_without_15"):
        with temp_db.conn() as con:
            for trigger in ("broker_dividend_trade_no_update", "broker_dividend_trade_no_delete",
                            "broker_dividend_trade_no_replace"):
                con.execute(f"DROP TRIGGER {trigger}")
            con.execute("DROP TABLE broker_dividend_event")
            con.execute("DROP TABLE broker_dividend_day")
            con.execute("DELETE FROM schema_migrations WHERE version=15")
    manifest=create_backup(temp_db.path,tmp_path/"immutable-backup")
    profile=dict(schema_version=3,database_role="PRODUCTION",host_role="PRIMARY",write_policy="API_ONLY",
        writer_host=socket.gethostname(),db_path=str(temp_db.path),advisor_root=str(tmp_path/"advisor"),research_root=r"G:\내 드라이브\시장 상황 분석")
    target=dict(host="ISOLATED-RECOVERY-PC",engine_root=r"D:\chronos-fleet",db_path=r"D:\chronos-data\db\chronos.db",
        advisor_root=r"D:\chronos-advisor",research_root=profile["research_root"])
    return manifest,sha256(manifest),profile,target


def test_plan_preserves_every_migration_and_proposes_only_frozen_readonly_host(selected,temp_db):
    manifest,sha,profile,target=selected
    original=deepcopy(profile); source_before=sha256(temp_db.path)
    result=planner.build(manifest,sha,profile,target,reviewed_at=reviewed_now())
    p=result["payload"]
    with temp_db.conn() as con:
        version=con.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0]
        applied=[row[0] for row in con.execute("SELECT version FROM schema_migrations ORDER BY version")]
    assert p["schema_version"]==version and [r[0] for r in p["migration_registry"]]==applied
    assert set(range(1,15)).issubset(applied)
    assert p["contract"]==f"chronos.v{version}_new_host_recovery_plan.v1"
    assert profile==original and sha256(temp_db.path)==source_before and not p["db_writes"]
    proposed=p["proposed_frozen_readonly_profile"]
    assert proposed["write_policy"]=="FROZEN" and proposed["host_role"]=="READ_ONLY" and proposed["writer_host"]==profile["writer_host"]
    assert not p["activated"] and p["activation_plan"] is None and not p["source_fence_verified"]
    assert {r["code"] for r in p["requirements"]}==set(planner.REQUIREMENTS) and all(r["state"]=="UNVERIFIED" for r in p["requirements"])


@pytest.mark.parametrize("problem,expected", [
    ("manifest", "Reviewed immutable backup manifest changed"),
    ("same-host", "Explicit different physical target host required"),
    ("nested-db", "Separate fixed-storage DB descriptor outside target checkout required"),
    ("research-move", "Existing live Drive research-root contract must be preserved"),
    ("wrong-source", "Backup source differs from the reviewed writer profile"),
    ("development", "Current PRIMARY/PRODUCTION schema-3 source profile required"),
    ("retired", "Retired source cannot become a recovery authority"),
])
def test_ambiguous_or_retired_authority_never_becomes_target_writer(selected,problem,expected):
    manifest,sha,profile,target=selected
    if problem=="manifest": sha="0"*64
    elif problem=="same-host": target["host"]=profile["writer_host"]
    elif problem=="nested-db": target["db_path"]=r"D:\chronos-fleet\data\chronos.db"
    elif problem=="research-move": target["research_root"]=r"D:\new-research"
    elif problem=="wrong-source": profile["db_path"]=r"G:\内ドライブ\chronos-fleet-db\chronos.db"
    elif problem=="development": profile["database_role"]="DEVELOPMENT"
    else:
        from pathlib import Path
        Path(profile["db_path"]+".retired.json").write_text("preserved retirement marker",encoding="utf-8")
    with pytest.raises(ValueError,match=re.escape(expected)):
        planner.build(manifest,sha,profile,target,reviewed_at=reviewed_now())


def test_separate_drive_descriptor_does_not_touch_actual_target(selected):
    manifest,sha,profile,target=selected
    target["engine_root"]=r"C:\new-chronos-engine"
    result=planner.build(manifest,sha,profile,target,reviewed_at=reviewed_now())
    assert not result["payload"]["activated"] and result["payload"]["target"]["db_path"]==target["db_path"]

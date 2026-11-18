"""Read-only new-host recovery planning, separate from initial SSD transfer.

Checks an immutable backup using existing typed-table verification and schema
validation. Target paths are remote-host descriptors, never opened on this PC.
No writer fencing, copying, migration, config installation or activation.
"""
import argparse
from datetime import datetime, timezone
import json
import ntpath
import re
from pathlib import Path
import socket

import host_config
from server_backup import verify, readonly, sha256, _new_json
from research_observations import digest, instant, keys

CONTRACT = "chronos.v14_new_host_recovery_plan.v1"
REQUIREMENTS = {
    "SOURCE_WRITER_FENCED":"기존 PC 쓰기·수집 중단과 기존 writer 자격 차단의 실제 근거",
    "SOURCE_FINAL_BACKUP":"중단 시점의 최종 DB·감사·확인서와 백업 snapshot 대조",
    "TARGET_FIXED_STORAGE_ACL":"새 PC의 로컬 고정 저장소·보호 권한·새 복원 경로 확인",
    "TARGET_PRIVATE_ASSETS":"설정·인증·연구·Advisor·보존 runtime·외부 pin의 역할별 복원 대조",
    "TARGET_READONLY_ACCESS":"새 PC의 읽기 전용 서버·VPN·본인 인증·Advisor 실제 읽기 확인",
    "TARGET_BACKUP_ACK":"새 host·DB·스키마에 묶인 최근 300초 클라우드 백업 ACK",
    "TARGET_MONITOR_TASKS":"단독 수집자·서버·백업·감시·알림 작업 정의와 실제 실행 확인",
    "SINGLE_WRITER_HANDOFF":"기존 host 차단을 유지한 단독 writer 전환 계획·기록 수용 확인",
    "RECOVERY_MEASUREMENT":"장애 cutoff·생존 사실·사용자 접근/기록 수용까지 RPO/RTO 실측",
}


def _path(value):
    if not isinstance(value,str) or not ntpath.isabs(value) or ntpath.splitdrive(value)[0].startswith("\\\\"):
        raise ValueError("Explicit local absolute target descriptor required")
    return ntpath.normpath(value)


def build(manifest_path, expected_manifest_sha256, source_profile, target, *, reviewed_at):
    reviewed=instant(reviewed_at)
    manifest_path=Path(manifest_path).resolve(strict=True)
    if sha256(manifest_path) != expected_manifest_sha256:
        raise ValueError("Reviewed immutable backup manifest changed")
    source=host_config.validate(source_profile)
    if (source["schema_version"] != 3 or source["database_role"] != "PRODUCTION" or source["host_role"] != "PRIMARY"
            or source["write_policy"] not in {"API_ONLY","FROZEN"}):
        raise ValueError("Current PRIMARY/PRODUCTION schema-3 source profile required")
    if Path(source["db_path"] + ".retired.json").exists():
        raise ValueError("Retired source cannot become a recovery authority")
    # Verify opens only the selected immutable bundle DB, never source_profile.db_path.
    manifest,database=verify(manifest_path)
    if instant(manifest["captured_at"]) > reviewed:
        raise ValueError("A recovery plan cannot precede its selected backup snapshot")
    if (ntpath.normcase(manifest["source_path"]) != ntpath.normcase(source["db_path"])
            or manifest["source_host"].casefold() != source["writer_host"].casefold()):
        raise ValueError("Backup source differs from the reviewed writer profile")
    with readonly(database) as con:
        from broker_dividend_import_schema import VERSION as broker_schema_version
        from broker_trade_import_schema import VERSION as trade_schema_version
        from broker_toss_trade_schema import VERSION as toss_trade_schema_version
        from broker_fx_schema import VERSION as fx_schema_version
        from schema_migrations import inspect_schema
        schema=inspect_schema(con)
        version=schema.current_version
        if not schema.compatible or version not in {14, broker_schema_version, trade_schema_version,toss_trade_schema_version,fx_schema_version}:
            raise ValueError("Verified v14 or supported broker schema backup required")
        migrations=[list(row) for row in con.execute("SELECT version,name,checksum FROM schema_migrations ORDER BY version")]
        applied = {row[0] for row in migrations}
        if not set(range(1, 15)).issubset(applied):
            raise ValueError("Complete financial migration registry through v14 required")
        if con.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise ValueError("Recovery backup integrity failed")
    keys(target,("host","engine_root","db_path","advisor_root","research_root"))
    if (not isinstance(target["host"],str) or not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?",target["host"])
            or target["host"].casefold() == source["writer_host"].casefold()):
        raise ValueError("Explicit different physical target host required")
    destination={k:_path(v) if k != "host" else v.strip() for k,v in target.items()}
    try:
        nested=ntpath.commonpath([destination["db_path"],destination["engine_root"]]).casefold() == destination["engine_root"].casefold()
    except ValueError:  # Different local drive letters are also valid descriptors.
        nested=False
    if ntpath.basename(destination["db_path"]) != "chronos.db" or nested:
        raise ValueError("Separate fixed-storage DB descriptor outside target checkout required")
    if ntpath.normcase(destination["research_root"]) != ntpath.normcase(source["research_root"]):
        raise ValueError("Existing live Drive research-root contract must be preserved")
    frozen=host_config.validate({"schema_version":3,"database_role":"PRODUCTION","host_role":"READ_ONLY",
        "write_policy":"FROZEN","writer_host":source["writer_host"],"db_path":destination["db_path"],
        "advisor_root":destination["advisor_root"],"research_root":destination["research_root"]})
    if sha256(manifest_path) != expected_manifest_sha256 or sha256(database) != manifest["database_sha256"]:
        raise ValueError("Selected recovery bundle changed during planning")
    contract=CONTRACT if version==14 else f"chronos.v{version}_new_host_recovery_plan.v1"
    payload={"contract":contract,"reviewed_at":reviewed_at,"planning_host":socket.gethostname(),
        "state":f"VERIFIED_V{version}_BUNDLE_PHYSICAL_HANDOFF_PENDING","manifest_sha256":expected_manifest_sha256,
        "backup_db_sha256":manifest["database_sha256"],"backup_captured_at":manifest["captured_at"],
        "schema_version":version,"migration_registry":migrations,"typed_inventory_sha256":digest(manifest["inventory"]),
        "pending_optional_versions":list(schema.pending_versions),
        "source_profile_sha256":digest(source),"source_writer_host":source["writer_host"],"source_write_policy":source["write_policy"],
        "target":destination,"proposed_frozen_readonly_profile":frozen,
        "requirements":[{"code":code,"label":label,"state":"UNVERIFIED"} for code,label in REQUIREMENTS.items()],
        "activation_plan":None,"source_fence_verified":False,"target_physical_host_verified":False,
        "single_writer_handoff_certified":False,"rpo_certified":False,"rto_certified":False,
        "automatic_migration":False,"financial_writes_enabled":False,"config_installed":False,"activated":False,
        "db_writes":False,"external_network_used":False}
    return {"payload":payload,"sha256":digest(payload)}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest",type=Path,required=True)
    parser.add_argument("--expected-manifest-sha256",required=True)
    parser.add_argument("--source-profile",type=Path,required=True)
    parser.add_argument("--target-descriptor",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args(argv)
    result=build(args.manifest,args.expected_manifest_sha256,json.loads(args.source_profile.read_text(encoding="utf-8")),
                 json.loads(args.target_descriptor.read_text(encoding="utf-8")),reviewed_at=datetime.now(timezone.utc).isoformat())
    root=Path(__file__).resolve().parent
    if not args.output.is_absolute() or args.output.resolve().is_relative_to(root):
        raise ValueError("NEW private output outside repository required")
    _new_json(args.output,result)
    print(json.dumps({"plan_sha256":result["sha256"],"schema_version":result["payload"]["schema_version"],
                      "activated":False,"db_writes":False}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

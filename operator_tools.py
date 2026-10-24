"""Explicit PC-only tools. Default plan is offline and never opens a DB.

No network/download, policy switch, migration, automatic retry or UI-load writes.
CSV backfill requires a separately approved LEGACY maintenance window; it cannot
bypass API_ONLY/FROZEN. Research ZIP publication uses an explicit trusted channel.
"""
import argparse
import csv
from datetime import date, datetime, timezone
import io
import hashlib
import json
import math
from pathlib import Path
import uuid
from zoneinfo import ZoneInfo

import recovery_kit as kit
from server_backup import sha256, _new_json, _copy_new
from market_input_taxonomy import BACKFILL_KEYWORDS

TOOLS = {'CSV_BACKFILL':'CSV 지표 소급 입력', 'PRICE_SNAPSHOT_IMPORT':'확보한 조정가격 참고본 보관',
         'RESEARCH_ZIP_PUBLISH':'연구 ZIP 원문 보관'}


def _read_source(tool, path):
    path = kit.absolute(path)
    if tool not in TOOLS or not path.is_file() or path.stat().st_nlink != 1 or path.stat().st_size > 32*1024**2:
        raise ValueError('Bounded ordinary source file and canonical tool required')
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != sha256(path):
        raise ValueError('Tool input changed during read')
    if tool == 'CSV_BACKFILL':
        reader = csv.DictReader(io.StringIO(raw.decode('utf-8-sig')))
        if reader.fieldnames != ['date','keyword','value']: raise ValueError('CSV columns: date,keyword,value')
        rows, seen = [], set()
        for item in reader:
            if None in item or len(rows) >= 10000: raise ValueError('CSV shape/count limit')
            day = date.fromisoformat(item['date'])
            key = (day.isoformat(),item['keyword'])
            value = float(item['value'])
            if (day.isoformat() != item['date'] or day > datetime.now(ZoneInfo('Asia/Seoul')).date()
                    or key[1] not in BACKFILL_KEYWORDS or key in seen or not math.isfinite(value)):
                raise ValueError('CSV date, indicator, duplicate or finite value invalid')
            rows.append((*key,value)); seen.add(key)
        if not rows: raise ValueError('Empty CSV')
        return raw, rows
    if tool == 'PRICE_SNAPSHOT_IMPORT':
        from analyzers.adjusted_price_snapshot import _validate, _encode, MAX_BYTES
        if len(raw) > MAX_BYTES: raise ValueError('Price snapshot size limit')
        wrapper=json.loads(raw); payload=wrapper['payload']
        if set(wrapper) != {'payload','payload_sha256'} or hashlib.sha256(_encode(payload)).hexdigest()!=wrapper['payload_sha256']:
            raise ValueError('Price evidence SHA mismatch')
        frame=_validate(payload)
        frame.attrs={key:payload[key] for key in ('provider','auto_adjust','requested_start','fetched_at')}
        return raw, frame
    from research_artifacts import read_artifact
    read_artifact(raw,recompute=True)
    return raw, None


def review(tool, source, backup_manifest=None):
    source=kit.absolute(source)
    raw, parsed=_read_source(tool,source)
    body={'contract':'chronos.operator_tool_plan.v1','tool':tool,'source_sha256':hashlib.sha256(raw).hexdigest(),
          'source_path_sha256':kit.digest(str(source)),'source_bytes':len(raw),'network_executed':False,
          'csv_maintenance_window_required':tool=='CSV_BACKFILL'}
    if tool=='CSV_BACKFILL':
        body['rows']=len(parsed)
        body['backup_manifest_sha256']=sha256(kit.absolute(backup_manifest)) if backup_manifest else None
    if tool=='PRICE_SNAPSHOT_IMPORT':
        from analyzers.adjusted_price_snapshot import SNAPSHOT_PATH
        current=kit.absolute(SNAPSHOT_PATH)
        body['current_cache_sha256']=sha256(current) if current.exists() else None
    return body,kit.digest(body)


def apply(tool, source, target, *, expected_plan_sha256, backup_manifest=None,
          maintenance_window_confirmed=False, acl_check=kit._default_acl):
    body,plan_sha=review(tool,source,backup_manifest)
    if plan_sha!=expected_plan_sha256: raise ValueError('Reviewed tool input changed')
    from collect_lease import assert_primary_writer
    from write_authority import policy, service_scope
    assert_primary_writer()
    if policy()=='FROZEN': raise ValueError('Host is frozen')
    if tool=='CSV_BACKFILL' and (policy()!='LEGACY' or maintenance_window_confirmed is not True or not backup_manifest):
        raise ValueError('CSV needs an approved LEGACY maintenance window and verified backup; policy is never switched automatically')
    source=kit.absolute(source)
    raw,parsed=_read_source(tool,source)
    if hashlib.sha256(raw).hexdigest()!=body['source_sha256']: raise ValueError('Tool input changed after review')
    target=kit._new_target(target,[source],acl_check)
    preserved=target/('source.csv' if tool=='CSV_BACKFILL' else 'source.json' if tool=='PRICE_SNAPSHOT_IMPORT' else 'source.zip')
    _copy_new(source,preserved)
    if sha256(preserved)!=body['source_sha256']: raise ValueError('Preserved tool input differs')
    _new_json(target/'pending.json',{**body,'plan_sha256':plan_sha,'outcome':'UNCONFIRMED'})
    if review(tool,source,backup_manifest)[1]!=plan_sha: raise ValueError('Tool input changed before apply')
    if tool=='CSV_BACKFILL':
        from server_backup import verify, inventory
        from database import require_database_path, db_session, _insert_market_indicator_rows
        from collect_lease import collection_lease
        backup,_=verify(backup_manifest)
        if Path(backup['source_path']).resolve()!=Path(require_database_path(write=True)).resolve():
            raise ValueError('Backup belongs to another database')
        run_id='manual_backfill_'+uuid.uuid4().hex
        with collection_lease(source='cli_manual',run_id=run_id) as lease:
            with db_session(write=True) as con:
                current=inventory(con)
                strip=lambda value:{**value,'tables':{k:v for k,v in value['tables'].items() if k!='collect_lease'}}
                if strip(current)!=strip(backup['inventory']): raise ValueError('Database changed since backup')
                owner=con.execute('SELECT owner_id,run_id,expires_at FROM collect_lease WHERE lease_name=?',('collect_all',)).fetchone()
                if (not owner or owner[:2]!=(lease.owner_id,run_id)
                        or datetime.fromisoformat(owner[2])<=datetime.now(timezone.utc)):
                    raise ValueError('Backfill lease ownership expired')
                retrieved=datetime.now(timezone.utc).isoformat()
                lineage={(day,key):{'source':'manual_backfill','source_series':key,'observation_date':day,
                          'fetch_status':'ok','derivation_version':'manual_backfill.v1',
                          'inputs_json':{'input_sha256':body['source_sha256'],'historical_publication_certified':False}}
                         for day,key,_ in parsed}
                _insert_market_indicator_rows(con,parsed,lineage=lineage,run_id=run_id,retrieved_at=retrieved)
        result={'rows':len(parsed),'run_id':run_id,'historical_publication_certified':False}
    elif tool=='PRICE_SNAPSHOT_IMPORT':
        from analyzers.adjusted_price_snapshot import SNAPSHOT_PATH, save_snapshot
        if SNAPSHOT_PATH.exists(): _copy_new(SNAPSHOT_PATH,target/'previous-price-snapshot.json')
        result={'payload_sha256':save_snapshot(parsed,parsed.attrs['requested_start']),'authority':'PARTIAL_REFERENCE'}
    else:
        from research_artifacts import publish_artifact
        with service_scope('API'): result=publish_artifact(raw)
    _new_json(target/'completed.json',{'plan_sha256':plan_sha,'result':result,'automatic_retry':False})
    return result


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tool',choices=tuple(TOOLS),required=True)
    parser.add_argument('--source',type=Path,required=True)
    parser.add_argument('--backup-manifest',type=Path)
    parser.add_argument('--target',type=Path)
    parser.add_argument('--expected-plan-sha256')
    parser.add_argument('--maintenance-window-confirmed',action='store_true')
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args(argv)
    try:
        if args.apply:
            result=apply(args.tool,args.source,args.target,expected_plan_sha256=args.expected_plan_sha256,
                         backup_manifest=args.backup_manifest,maintenance_window_confirmed=args.maintenance_window_confirmed)
        else:
            body,checksum=review(args.tool,args.source,args.backup_manifest);result={**body,'plan_sha256':checksum,'writes':False}
        print(json.dumps(result,ensure_ascii=False));return 0
    except Exception:
        print(json.dumps({'ok':False,'reason':'OPERATOR_TOOL_FAILED','automatic_retry':False}));return 1


if __name__=='__main__':raise SystemExit(main())

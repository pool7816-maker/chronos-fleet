"""Read local dedicated-backup receipts; never contact Drive or decrypt files."""
from datetime import datetime,time,timedelta,timezone
from pathlib import Path
import hashlib

from broker_collection_plan import KST
from broker_service_storage import BACKUP_ROOT

LABELS={'BROKER_BACKUP_UNVERIFIED':'증권사 암호화 외부 백업 확인서 검증 필요',
    'BROKER_BACKUP_PENDING':'증권사 외부 백업 전송 실패 또는 재시도 대기',
    'BROKER_BACKUP_STALE':'증권사 11:10 외부 백업 확인 지연'}
# The registered backup task is bounded at 20 minutes; allow one observer race minute.
IN_FLIGHT=timedelta(minutes=21)


def observe(*,now=None,config_path=BACKUP_ROOT/'config.json'):
    path=Path(config_path)
    if not path.exists():return {}
    try:
        import broker_backup_worker as worker
        now=now or datetime.now(timezone.utc)
        if now.utcoffset() is None:raise ValueError('BACKUP_OBSERVER_CLOCK')
        now=now.astimezone(KST)
        raw=worker.read_private(path,limit=16384)
        config=worker.load_config(path,hashlib.sha256(raw).hexdigest())
        state=worker._load_state(config)
        record=worker._private_json(config.root/worker.RUN_NAME)
        if (set(record)!={'contract','config_sha256','started_at','finished_at','status','state_sha256'}
                or record['contract']!=worker.RUN_CONTRACT or record['config_sha256']!=config.pin
                or record['status'] not in {'RUNNING','VERIFIED','ALREADY_VERIFIED','FAILED'}):
            raise ValueError('BACKUP_RUN')
        started=datetime.fromisoformat(record['started_at'])
        if started.utcoffset() is None or started>now:raise ValueError('BACKUP_RUN_CLOCK')
        if record['status']=='RUNNING':
            if record['finished_at'] is not None:raise ValueError('BACKUP_RUN_CLOCK')
            # This is a bounded in-progress grace, never a new cloud ACK.
            return {} if now-started<=IN_FLIGHT else {'BROKER_BACKUP_PENDING':'warning'}
        finished=datetime.fromisoformat(record['finished_at'])
        if finished.utcoffset() is None or not started<=finished<=now:
            raise ValueError('BACKUP_RUN_CLOCK')
        if record['status']=='FAILED' or state['pending'] is not None:return {'BROKER_BACKUP_PENDING':'warning'}
        if state['current'] is None or record['state_sha256']!=hashlib.sha256(
                worker.read_private(config.root/worker.STATE_NAME,limit=32768)).hexdigest():
            raise ValueError('BACKUP_RUN_STATE')
        due=now.date()-timedelta(days=now.time()<time(11,35))
        if started.astimezone(KST).date()<due:return {'BROKER_BACKUP_STALE':'warning'}
        return {}
    except (OSError,ValueError,KeyError,TypeError,AttributeError,OverflowError):
        return {'BROKER_BACKUP_UNVERIFIED':'critical'}

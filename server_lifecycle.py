"""Bounded startup readiness and runtime identity. No database/network operations."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import time
import uuid

IDENTITY_CONTRACT = 'chronos.server_instance.v1'
IDENTITY_FILES = ('server_runtime.py', 'server_lifecycle.py', 'platform_api.py', 'platform_api_core.py', 'requirements.txt')


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def expected_identity(root, config):
    root = Path(root).resolve()
    files = {name: hashlib.sha256((root/name).read_bytes().replace(b'\r\n', b'\n')).hexdigest() for name in IDENTITY_FILES}
    digest = lambda v: hashlib.sha256(json.dumps(v, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    return {'contract': IDENTITY_CONTRACT, 'root_sha256': digest(str(root).casefold()),
            'code_sha256': digest(files), 'config_sha256': digest(config)}


def new_identity(root, config):
    return {**expected_identity(root, config), 'instance_id': str(uuid.uuid4()), 'started_at': now_iso(), 'pid': os.getpid()}


def atomic_json(path, value):
    """Explicit caller only. A failed replacement preserves the old status; no automatic cleanup."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError('Diagnostic path must not be a symlink')
    temporary = path.with_name('.'+path.name+'.'+uuid.uuid4().hex+'.tmp')
    with temporary.open('x', encoding='utf-8', newline='\n') as stream:
        json.dump(value, stream, ensure_ascii=False, allow_nan=False, sort_keys=True)
        stream.write('\n'); stream.flush(); os.fsync(stream.fileno())
    os.replace(temporary, path)


def wait_for_storage(config, seconds, *, probe=None, clock=time.monotonic, sleep=time.sleep, report=lambda _: None):
    if type(seconds) is not int or not 0 <= seconds <= 600:
        raise ValueError('Startup wait must be 0..600 seconds')
    probe = probe or (lambda: Path(config['db_path']).is_file())
    started, attempts, delay = clock(), 0, 1
    while True:
        attempts += 1
        try:
            ready = probe() is True
        except OSError:
            ready = False
        if ready:
            return {'storage_probe_count': attempts, 'storage_wait_seconds': round(clock()-started, 3)}
        remaining = seconds-(clock()-started)
        if remaining <= 0:
            raise TimeoutError('Configured storage unavailable; no fallback or database creation')
        if attempts == 1:
            report({'phase': 'WAITING_STORAGE', 'recorded_at': now_iso(), 'max_wait_seconds': seconds})
        sleep(min(delay, remaining))
        delay = min(15, delay*2)

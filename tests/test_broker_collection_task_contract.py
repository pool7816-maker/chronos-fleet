import json
import os
from pathlib import Path
import subprocess

import pytest


pytestmark = pytest.mark.skipif(os.name != 'nt', reason='Windows Task Scheduler plan')
SCRIPT = Path(__file__).resolve().parents[1] / 'setup_broker_collection_task.ps1'


def _run(*arguments):
    shell = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    return subprocess.run([str(shell), '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
                           '-File', str(SCRIPT), *arguments], capture_output=True, timeout=15)


def test_default_task_plan_is_read_only_and_fixed_to_local_service():
    result = _run()
    assert result.returncode == 0
    value = json.loads(result.stdout.decode('utf-8-sig'))
    assert value['status'] == 'PLAN_ONLY' and value['register'] is value['start'] is False
    plan = value['plan']
    assert plan['userSid'] == 'S-1-5-19' and plan['logonType'] == 'ServiceAccount'
    assert plan['runLevel'] == 'Limited' and plan['registrationMode'] == 'CreateOnly'
    assert plan['startBoundary'].endswith('T10:20:00+09:00')
    assert plan['startWhenAvailable'] and not plan['wakeToRun']
    assert '--service --run --max-window-days 7' in plan['arguments']


def test_task_apply_rejects_missing_review_pins_before_scheduler_access():
    result = _run('-Apply')
    assert result.returncode != 0
    assert b'BROKER_TASK_REVIEWED_PLAN_REQUIRED' in result.stderr

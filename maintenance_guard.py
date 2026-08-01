"""운영 DB 유지보수 도구의 공통 apply 사전 점검."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from backup_db import backup_db
from collect_lease import assert_primary_writer
from database import require_database_target
from schema_migrations import require_schema_compatible


@dataclass(frozen=True)
class MaintenancePreflight:
    tool_name: str
    db_path: str
    backup_path: str


def prepare_maintenance_apply(tool_name: str) -> MaintenancePreflight:
    """지정 기록자·schema·백업을 확인한 뒤에만 maintenance write를 허용한다."""
    target = require_database_target(write=True)
    if target.mode == "shared":
        assert_primary_writer()
    require_schema_compatible()
    backup_path = backup_db(keep=60)
    if not backup_path:
        raise RuntimeError(f"{tool_name}: 사전 DB 백업 실패")
    return MaintenancePreflight(
        tool_name=tool_name,
        db_path=target.path,
        backup_path=str(backup_path),
    )


_LOCAL_SCRIPT_RISKS = {
    "fix_action.py": (
        "danger",
        "ignored 파일이 import 즉시 action_log를 수정합니다. 실행하지 말고 제거하세요.",
    ),
    "check_holdings.py": (
        "danger",
        "check_* 파일이 거래 삭제를 포함합니다. 최신 코드에서는 제거되어야 합니다.",
    ),
    "check_move.py": (
        "notice",
        "untracked 읽기 전용 진단 파일입니다. 정식 도구로 승격하거나 작업 후 정리하세요.",
    ),
}


def find_local_script_risks(root: str | Path | None = None) -> list[dict]:
    """사용자 소유 ignored/untracked 파일을 수정하지 않고 존재 여부만 진단한다."""
    project_root = Path(root) if root is not None else Path(__file__).resolve().parent
    findings = []
    paths_by_name = {name: [] for name in _LOCAL_SCRIPT_RISKS}
    skipped_dirs = {".git", "venv", ".venv", ".pytest_cache", "__pycache__"}
    for dirpath, dirnames, filenames in os.walk(project_root, onerror=lambda _e: None):
        dirnames[:] = [name for name in dirnames if name not in skipped_dirs]
        for filename in filenames:
            if filename in paths_by_name:
                paths_by_name[filename].append(Path(dirpath) / filename)
    for filename, (severity, message) in _LOCAL_SCRIPT_RISKS.items():
        for path in sorted(paths_by_name[filename]):
            display = str(path.relative_to(project_root))
            findings.append({
                "filename": display,
                "severity": severity,
                "message": message,
                "path": str(path),
            })
    return findings

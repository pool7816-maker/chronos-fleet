"""Phase 31-E — 일회성/유지보수 스크립트 안전 경계."""

from __future__ import annotations

import ast
import hashlib
import re
from pathlib import Path

import pytest

import maintenance_guard


ROOT = Path(__file__).resolve().parents[1]
REMOVED_ONE_OFFS = {
    "check_holdings.py",
    "import_trades.py",
    "migrate_invest_tags.py",
    "backfill_bubble_4months_gap.py",
    "backfill_bubble_5y.py",
}
MAINTENANCE_PREFIXES = (
    "approve_", "backfill_", "cleanup_", "import_", "link_", "migrate_",
    "rebuild_", "repair_",
)
WRITE_SQL = re.compile(
    r"\b(DELETE\s+FROM|UPDATE\s+\w+\s+SET|INSERT\s+(?:OR\s+\w+\s+)?INTO|"
    r"CREATE\s+TABLE|ALTER\s+TABLE|DROP\s+TABLE)\b",
    re.IGNORECASE,
)
WRITE_CALLS = {
    "apply_migrations",
    "approve_ledger_exception",
    "backfill_period_snapshots",
}


def _call_name(node: ast.Call) -> str:
    func = node.func
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return ""


def _is_write_capable(tree: ast.AST) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if WRITE_SQL.search(node.value):
                return True
        if isinstance(node, ast.Call):
            name = _call_name(node)
            if (
                name in WRITE_CALLS
                or name.startswith(("save_", "update_", "delete_", "publish_"))
                or name in {"commit", "executemany"}
            ):
                return True
    return False


def _has_main_guard(tree: ast.Module) -> bool:
    for node in tree.body:
        if not isinstance(node, ast.If):
            continue
        test = node.test
        if (
            isinstance(test, ast.Compare)
            and isinstance(test.left, ast.Name)
            and test.left.id == "__name__"
            and any(
                isinstance(comp, ast.Constant) and comp.value == "__main__"
                for comp in test.comparators
            )
        ):
            return True
    return False


def _top_level_write(tree: ast.Module) -> bool:
    """함수·class·__main__ guard 바깥에서 실행되는 write를 찾는다."""
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        if isinstance(node, ast.If):
            # __main__ guard 내부는 명시 실행 경계이므로 별도 계약으로 검사한다.
            probe = ast.Module(body=[node], type_ignores=[])
            if _has_main_guard(probe):
                continue
        probe = ast.Module(body=[node], type_ignores=[])
        if _is_write_capable(probe):
            return True
    return False


def test_completed_one_off_scripts_are_removed():
    assert [name for name in sorted(REMOVED_ONE_OFFS) if (ROOT / name).exists()] == []


def test_check_scripts_are_read_only_and_have_no_top_level_write():
    offenders = []
    for path in ROOT.glob("check_*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        if _is_write_capable(tree) or _top_level_write(tree):
            offenders.append(path.name)
    assert offenders == []


def test_write_capable_maintenance_cli_requires_apply_and_preflight():
    offenders = []
    guarded = []
    for path in ROOT.glob("*.py"):
        if not path.name.startswith(MAINTENANCE_PREFIXES):
            continue
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(path))
        if not _is_write_capable(tree):
            continue
        guarded.append(path.name)
        if not _has_main_guard(tree) or "--apply" not in source:
            offenders.append(f"{path.name}: missing main/--apply")
        if path.name != "migrate_db.py" and "prepare_maintenance_apply" not in source:
            offenders.append(f"{path.name}: missing common preflight")
        if _top_level_write(tree):
            offenders.append(f"{path.name}: top-level write")
    assert sorted(guarded) == [
        "approve_oversell.py",
        "backfill_indicator_history.py",
        "cleanup_orphan_keywords.py",
        "link_legacy_cash.py",
        "migrate_db.py",
        "rebuild_period_snapshots.py",
    ]
    assert offenders == []


def test_reusable_tools_default_to_dry_run():
    backfill = (ROOT / "backfill_indicator_history.py").read_text(encoding="utf-8")
    rebuild = (ROOT / "rebuild_period_snapshots.py").read_text(encoding="utf-8")
    assert 'apply = "--apply" in argv' in backfill
    assert "dry = not apply" in backfill
    assert 'if "--apply" not in argv:' in rebuild


def test_rebuild_default_run_does_not_change_db(temp_db):
    import rebuild_period_snapshots

    before = hashlib.sha256(Path(temp_db.path).read_bytes()).hexdigest()
    assert rebuild_period_snapshots.main([]) == 0
    after = hashlib.sha256(Path(temp_db.path).read_bytes()).hexdigest()
    assert after == before


def test_preflight_orders_writer_schema_then_backup(monkeypatch):
    events = []
    monkeypatch.setattr(
        maintenance_guard, "require_database_target",
        lambda **kwargs: events.append(("target", kwargs["write"]))
        or type("Target", (), {"path": "X:/chronos.db", "mode": "shared"})(),
    )
    monkeypatch.setattr(
        maintenance_guard, "assert_primary_writer",
        lambda: events.append(("writer", True)),
    )
    monkeypatch.setattr(
        maintenance_guard, "require_schema_compatible",
        lambda: events.append(("schema", True)),
    )
    monkeypatch.setattr(
        maintenance_guard, "backup_db",
        lambda: events.append(("backup", "KEEP_ALL_DEFAULT"))
        or "X:/backups/preflight.db",
    )

    result = maintenance_guard.prepare_maintenance_apply("repair_test")

    assert events == [
        ("target", True), ("writer", True), ("schema", True), ("backup", "KEEP_ALL_DEFAULT")]
    assert result.db_path == "X:/chronos.db"
    assert result.backup_path.endswith("preflight.db")


def test_preflight_fails_closed_when_backup_fails(monkeypatch):
    target = type(
        "Target", (), {"path": "X:/chronos.db", "mode": "local_dev"})()
    monkeypatch.setattr(
        maintenance_guard, "require_database_target", lambda **_kwargs: target)
    monkeypatch.setattr(maintenance_guard, "assert_primary_writer", lambda: None)
    monkeypatch.setattr(
        maintenance_guard, "require_schema_compatible", lambda: None)
    monkeypatch.setattr(maintenance_guard, "backup_db", lambda **_kwargs: None)
    with pytest.raises(RuntimeError, match="사전 DB 백업 실패"):
        maintenance_guard.prepare_maintenance_apply("repair_test")


def test_local_dev_preflight_does_not_require_production_writer(monkeypatch):
    target = type(
        "Target", (), {"path": "C:/temp/dev.db", "mode": "local_dev"})()
    monkeypatch.setattr(
        maintenance_guard, "require_database_target", lambda **_kwargs: target)
    monkeypatch.setattr(
        maintenance_guard, "assert_primary_writer",
        lambda: pytest.fail("local-dev should not require production hostname"),
    )
    monkeypatch.setattr(
        maintenance_guard, "require_schema_compatible", lambda: None)
    monkeypatch.setattr(
        maintenance_guard, "backup_db", lambda **_kwargs: "C:/temp/backup.db")
    assert maintenance_guard.prepare_maintenance_apply(
        "repair_test").db_path == target.path


def test_shared_migration_rejects_secondary_before_schema_or_write(monkeypatch):
    import collect_lease
    import database
    import schema_migrations

    target = type(
        "Target", (), {"path": "X:/chronos.db", "mode": "shared"})()
    monkeypatch.setattr(
        database, "require_database_target", lambda **_kwargs: target)
    monkeypatch.setattr(
        collect_lease, "assert_primary_writer",
        lambda: (_ for _ in ()).throw(
            collect_lease.WriterHostMismatch("secondary")),
    )
    monkeypatch.setattr(
        schema_migrations, "inspect_schema",
        lambda **_kwargs: pytest.fail("schema opened before writer rejection"),
    )
    with pytest.raises(collect_lease.WriterHostMismatch, match="secondary"):
        schema_migrations.apply_migrations()


def test_local_user_scripts_are_reported_without_modification(tmp_path):
    dangerous = tmp_path / "fix_action.py"
    notice = tmp_path / "check_move.py"
    dangerous.write_text("do not run", encoding="utf-8")
    notice.write_text("read only", encoding="utf-8")
    before = (dangerous.read_bytes(), notice.read_bytes())

    findings = maintenance_guard.find_local_script_risks(tmp_path)

    assert [(item["filename"], item["severity"]) for item in findings] == [
        ("fix_action.py", "danger"),
        ("check_move.py", "notice"),
    ]
    assert (dangerous.read_bytes(), notice.read_bytes()) == before


def test_health_counts_notice_and_danger_as_warn(monkeypatch, capsys):
    import health_check as hc

    monkeypatch.setattr(
        maintenance_guard,
        "find_local_script_risks",
        lambda: [
            {"filename": "fix_action.py", "severity": "danger", "message": "danger"},
            {"filename": "check_move.py", "severity": "notice", "message": "notice"},
        ],
    )
    before = dict(hc._counts)
    hc.check_local_script_safety()
    delta = {key: hc._counts[key] - before[key] for key in before}
    output = capsys.readouterr().out
    assert delta["WARN"] == 2
    assert delta["OK"] == 0
    assert "[WARN] 즉시 실행 금지: fix_action.py" in output
    assert "[WARN] 정리 검토: check_move.py" in output


def test_local_script_scan_finds_nested_quarantine_file(tmp_path):
    nested = tmp_path / "logs" / "quarantine"
    nested.mkdir(parents=True)
    (nested / "check_move.py").write_text("read only", encoding="utf-8")

    findings = maintenance_guard.find_local_script_risks(tmp_path)

    assert [(item["filename"], item["severity"]) for item in findings] == [
        (str(Path("logs") / "quarantine" / "check_move.py"), "notice"),
    ]

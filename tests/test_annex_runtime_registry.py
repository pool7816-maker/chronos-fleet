from copy import deepcopy
import json
from pathlib import Path

import pytest

import annex_runtime_registry as registry
import annex_history as history
import annex_sources as sources
from research_observations import ResearchError, digest, encode
from tests.test_annex_history_writer import db, candidate, audit, pin


@pytest.fixture
def capsule(tmp_path):
    path=tmp_path/"capsule"
    pack=registry.create_temporary_bundle(path)
    return path,pack


def test_closure_includes_transitive_calculation_and_package_initializers(capsule):
    path,pack=capsule
    files=pack["payload"]["files"]
    assert {"config.py","analyzers/regime_source_kernels.py","annex_history_schema.py",
            "database.py","advisor/contracts.py","annex_archived_runner.py"} <= set(files)
    assert not any(name.endswith((".db",".json",".env")) for name in files)
    assert registry.verify_bundle(path,pack["sha256"]) == pack


def test_archived_full_replay_with_external_pin_is_read_only_and_ignores_parent_policy(db,capsule,monkeypatch):
    history.publish_temporary(db,candidate(db))
    trusted=pin(audit(db)["receipt"]); path=Path(db.execute("PRAGMA database_list").fetchone()[2])
    before=path.read_bytes(); root,pack=capsule
    original=deepcopy(sources.config.DATA_QUALITY)
    monkeypatch.setattr(sources.config,"DATA_QUALITY",{"critical":{"QQQ_PRICE":0}})
    monkeypatch.setattr(sources,"producer_identity",lambda:{"code":"changed current checkout"})
    result=registry.audit_bundle(root,pack["sha256"],path,trusted,timeout_seconds=10)
    p=result["payload"]
    assert p["trusted_history_pin"]==trusted and p["audit_sha256"]==trusted["sha256"]
    assert p["sequence"]==1 and p["manifest_sha256"]==pack["sha256"]
    assert p["production_connected"] is p["execution_authority"] is p["db_writes"] is False
    assert p["package_binary_integrity_certified"] is False and result["sha256"]==digest(p)
    assert path.read_bytes()==before
    assert original != sources.config.DATA_QUALITY
    assert digest(original)==pack["payload"]["producer_identity"]["quality_policy_sha256"]


@pytest.mark.parametrize("kind",["code","extra","manifest","symlink_path","external"])
def test_changed_or_unregistered_capsule_fails_closed(capsule,kind):
    root,pack=capsule
    expected=pack["sha256"]
    if kind=="code": (root/"config.py").write_text("# replaced",encoding="utf-8")
    elif kind=="extra": (root/"undeclared.py").write_text("pass",encoding="utf-8")
    elif kind=="external": expected="0"*64
    else:
        body=pack["payload"]
        if kind=="manifest": body["production_connected"]=True
        else: body["files"]["../escape.py"]="a"*64
        pack["sha256"]=digest(body);expected=pack["sha256"]
        (root/"manifest.json").write_bytes(encode(pack))
    with pytest.raises((ResearchError,FileNotFoundError)): registry.verify_bundle(root,expected)


def test_wrong_history_pin_and_timeout_do_not_write(db,capsule):
    history.publish_temporary(db,candidate(db))
    trusted=pin(audit(db)["receipt"]);path=Path(db.execute("PRAGMA database_list").fetchone()[2])
    before=path.read_bytes();root,pack=capsule
    with pytest.raises(ResearchError,match="PIN_MISMATCH"):
        registry.audit_bundle(root,pack["sha256"],path,{**trusted,"sha256":"a"*64},timeout_seconds=10)
    with pytest.raises(ResearchError,match="TIME_BUDGET"):
        registry.audit_bundle(root,pack["sha256"],path,trusted,timeout_seconds=.05)
    assert path.read_bytes()==before


def test_missing_database_and_non_temp_bundle_are_never_created(capsule,tmp_path):
    root,pack=capsule
    with pytest.raises(ResearchError,match="TEMP_ONLY"):
        registry.create_temporary_bundle(Path(registry.__file__).parent/"would-be-capsule")
    missing=tmp_path/"missing.db"
    with pytest.raises(FileNotFoundError):
        registry.audit_bundle(root,pack["sha256"],missing,{"sequence":1,"sha256":"a"*64})
    assert not missing.exists()
    with pytest.raises(FileExistsError): registry.create_temporary_bundle(root)


@pytest.mark.parametrize("effect",["file","network","database","outside_import"])
def test_explicitly_trusted_code_still_cannot_write_connect_or_load_outside_archive(db,capsule,tmp_path,effect):
    history.publish_temporary(db,candidate(db))
    trusted=pin(audit(db)["receipt"]);path=Path(db.execute("PRAGMA database_list").fetchone()[2])
    before=path.read_bytes();root,pack=capsule
    marker=tmp_path/"forbidden.db"
    if effect=="file": code="\nfrom pathlib import Path\nPath("+repr(str(marker))+ ").write_text('forbidden')\n"
    elif effect=="network": code="\nimport socket\nsocket.create_connection(('127.0.0.1',9),timeout=.1)\n"
    elif effect=="database": code="\nimport sqlite3\nsqlite3.connect("+repr(str(marker))+ ")\n"
    else:
        (tmp_path/"unregistered_module.py").write_text("VALUE=1",encoding="utf-8")
        code="\nimport sys\nsys.path.insert(0,"+repr(str(tmp_path))+")\nimport unregistered_module\n"
    target=root/"config.py"
    target.write_text(target.read_text(encoding="utf-8")+code,encoding="utf-8")
    import hashlib
    pack["payload"]["files"]["config.py"]=hashlib.sha256(registry._code(target)).hexdigest()
    pack["sha256"]=digest(pack["payload"]);(root/"manifest.json").write_bytes(encode(pack))
    with pytest.raises(ResearchError,match="WRITE_DENIED|DENIED_SOCKET|CONNECTION_DENIED|IMPORT_ORIGIN"):
        registry.audit_bundle(root,pack["sha256"],path,trusted,timeout_seconds=10)
    assert not marker.exists() and path.read_bytes()==before


def test_cli_freeze_is_dry_run_without_apply(tmp_path,capsys):
    import audit_annex_runtime as cli
    destination=tmp_path/"not-created"
    assert cli.main(["freeze","--output",str(destination)])==0
    result=json.loads(capsys.readouterr().out)
    assert result["status"]=="DRY_RUN" and result["filesystem_writes"] is False
    assert not destination.exists()


def test_blocked_realistic_path_does_not_require_loading_unexecuted_regime_branch(db,capsule):
    from tests.test_annex_source_journal import AT
    db.execute("BEGIN")
    blocked=history.prepare(db,AT)
    db.rollback()
    assert blocked["checkpoint"]["payload"]["market_state"]=="BLOCKED_DATA"
    history.publish_temporary(db,blocked)
    trusted=pin(audit(db)["receipt"]);path=Path(db.execute("PRAGMA database_list").fetchone()[2])
    root,pack=capsule
    result=registry.audit_bundle(root,pack["sha256"],path,trusted,timeout_seconds=10)
    assert result["payload"]["market_state"]=="BLOCKED_DATA"
    assert result["payload"]["audit_sha256"]==trusted["sha256"]

# ══════════════════════════════════════════════════════════════════════
# tests/test_cascade_n4_collect.py — Cascade 내성 N4 (collect 제어흐름)
#
# collect_all 이 프로세스를 종료하지 않고(CollectionFatalError 승격), run log 를
# **항상** 남기며(프레임 밖 예외도), 백업/무결성 실패가 SystemExit 대신 치명 예외가
# 되는지 검증. aux→regime 의존성·exit code 배선은 test_collect_pipeline(소스 스캔)이 담당.
# ══════════════════════════════════════════════════════════════════════

import pytest
from contextlib import nullcontext
from types import SimpleNamespace

import collect_all as ca


@pytest.fixture(autouse=True)
def _compatible_schema(monkeypatch):
    """제어흐름 단위 테스트가 실제 운영 DB version에 의존하지 않게 격리."""
    monkeypatch.setattr(ca, "require_schema_compatible", lambda: None)
    monkeypatch.setattr(
        ca, "require_database_target",
        lambda **_kwargs: SimpleNamespace(mode="local_dev"))
    monkeypatch.setattr(
        ca, "require_database_path", lambda **_kwargs: "test-local.db")
    monkeypatch.setattr(
        ca, "collection_lease",
        lambda **_kwargs: nullcontext(SimpleNamespace(acquisition="acquired")))


def test_body_exception_promoted_to_fatal(monkeypatch):
    """본문의 예측 못 한 예외(예: fetch) → CollectionFatalError 승격(프로세스 미종료)."""
    def _boom(*a, **k):
        raise RuntimeError("프레임 밖 폭발")
    monkeypatch.setattr(ca, "_collect_all_body", _boom)
    monkeypatch.setattr(ca, "_write_run_log", lambda t, cr, **k: None)
    with pytest.raises(ca.CollectionFatalError):
        ca.collect_all(save_to_db=True)


def test_runlog_always_written_on_fatal(monkeypatch):
    """치명 실패에도 run log 가 fatal 단계와 함께 항상 기록된다(사일런트 사망 차단)."""
    captured = {}
    def _boom(*a, **k):
        raise RuntimeError("프레임 밖 폭발")
    monkeypatch.setattr(ca, "_collect_all_body", _boom)
    monkeypatch.setattr(ca, "_write_run_log", lambda t, cr, **k: captured.update(cr=cr))
    with pytest.raises(ca.CollectionFatalError):
        ca.collect_all(save_to_db=True)
    cr = captured["cr"]
    assert cr.ok is False
    assert any(s.name == "fatal" and s.status == "failed" for s in cr.stages)


def test_explicit_fatal_preserved_not_double_wrapped(monkeypatch):
    """본문이 CollectionFatalError 를 직접 던지면 원문 보존 + fatal 단계 기록."""
    captured = {}
    def _fatal(*a, **k):
        raise ca.CollectionFatalError("백업 무결성 실패")
    monkeypatch.setattr(ca, "_collect_all_body", _fatal)
    monkeypatch.setattr(ca, "_write_run_log", lambda t, cr, **k: captured.update(cr=cr))
    with pytest.raises(ca.CollectionFatalError) as ei:
        ca.collect_all(save_to_db=True)
    assert "백업 무결성 실패" in str(ei.value)        # 이중 wrap 아님
    assert any(s.name == "fatal" for s in captured["cr"].stages)


def test_runlog_skipped_when_dry(monkeypatch):
    """save_to_db=False(dry) 면 run log 미기록 + 예외는 그대로 승격."""
    calls = {"log": 0}
    def _boom(*a, **k):
        raise RuntimeError("x")
    monkeypatch.setattr(ca, "_collect_all_body", _boom)
    monkeypatch.setattr(ca, "_write_run_log", lambda t, cr, **k: calls.__setitem__("log", calls["log"] + 1))
    with pytest.raises(ca.CollectionFatalError):
        ca.collect_all(save_to_db=False)
    assert calls["log"] == 0


def test_backup_integrity_failure_raises_fatal_not_systemexit(monkeypatch):
    """무결성 실패 → CollectionFatalError (SystemExit 아님 → Streamlit 미종료)."""
    class _C:
        def execute(self, q):
            class _R:
                def fetchone(self_inner):
                    return ("malformed",)
            return _R()
        def close(self):
            pass
    monkeypatch.setattr(ca, "get_connection", lambda: _C())
    monkeypatch.setattr("backup_db.backup_db", lambda keep=60: None)
    with pytest.raises(ca.CollectionFatalError):
        ca._backup_db("2026-06-22")


def test_normal_body_result_passthrough(monkeypatch):
    """정상: 본문 dict 그대로 반환 + run log 기록."""
    monkeypatch.setattr(ca, "_collect_all_body",
                        lambda s, t, cr, identity: {"collect_ok": True, "date": t})
    logged = {}
    monkeypatch.setattr(ca, "_write_run_log", lambda t, cr, **k: logged.update(done=True))
    out = ca.collect_all(save_to_db=True)
    assert out["collect_ok"] is True
    assert logged.get("done") is True


def test_schema_mismatch_stops_before_body_and_runlog(monkeypatch):
    calls = {"body": 0, "log": 0}

    def _blocked():
        raise ca.SchemaVersionError("migration required")

    monkeypatch.setattr(ca, "require_schema_compatible", _blocked)
    monkeypatch.setattr(
        ca, "_collect_all_body",
        lambda *a, **k: calls.__setitem__("body", calls["body"] + 1))
    monkeypatch.setattr(
        ca, "_write_run_log",
        lambda *a, **k: calls.__setitem__("log", calls["log"] + 1))

    with pytest.raises(ca.CollectionFatalError, match="migration required"):
        ca.collect_all(save_to_db=True)
    assert calls == {"body": 0, "log": 0}

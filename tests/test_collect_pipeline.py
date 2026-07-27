# ══════════════════════════════════════════════════════════════════════
# tests/test_collect_pipeline.py — G 수집 파이프라인 명시적 성공/실패
#
# 불변식 4: critical 저장 하나라도 실패하면 자동 수집 비정상 종료.
#   · save_* 는 행수 반환 + 예외 전파(삼키지 않음)
#   · StageResult/CollectResult 로 critical failed → ok=False → exit(1)
#   · ETF 저장 실패 → 스냅샷·regime dependency_failed skip
#   · run_collect.bat 가 Python exit code 보존(exit /b %RC%)
# ══════════════════════════════════════════════════════════════════════

import os

import pytest

import database
from collect_all import CollectResult

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(rel):
    with open(os.path.join(_ROOT, rel), encoding="utf-8") as f:
        return f.read()


def _boom():
    raise RuntimeError("저장 실패 모사")


# ── CollectResult.ok 판정 ────────────────────────────────────────
def test_critical_failure_makes_not_ok():
    cr = CollectResult()
    cr.run("indicators", critical=True, fn=lambda: 5)
    assert cr.ok is True
    cr.run("portfolio_etf", critical=True, fn=_boom)
    assert cr.ok is False                      # critical 실패 → 비정상


def test_noncritical_failure_stays_ok():
    cr = CollectResult()
    cr.run("qqq_sma", critical=False, fn=_boom)
    assert cr.ok is True                       # optional 실패는 종료코드에 영향 없음
    assert cr.status == "degraded"             # 단, 거짓 ok 대신 degraded 기록


def test_critical_skip_makes_not_ok():
    cr = CollectResult()
    cr.skip("portfolio_snapshot", critical=True, reason="dependency_failed: portfolio_etf")
    assert cr.ok is False
    assert cr.stages[-1].status == "failed"    # Phase 32 상태 정본은 3단계


# ── save_* 행수 반환 + 예외 전파 ─────────────────────────────────
def test_save_indicators_returns_count(temp_db):
    n = database.save_indicators("2026-06-19", {"CPI": 3.1, "X": None}, {}, {})
    assert n == 1                              # CPI 만(X None skip)


def test_save_indicators_propagates_error(temp_db):
    # dict 값은 sqlite 바인딩 불가 → executemany 예외 → 전파(삼키면 거짓 성공)
    with pytest.raises(Exception):
        database.save_indicators("2026-06-19", {"BAD": {"nested": 1}}, {}, {})


def test_save_portfolio_returns_count(temp_db):
    n = database.save_portfolio("2026-06-19", {"QLD": {"price": 90.0}})
    assert n == 1


# ── 파이프라인 배선(소스 스캔 — 네트워크 의존 collect 본체 대신) ──
def test_pipeline_exit_code_and_dependency_skip_wired():
    src = _read("collect_all.py")
    assert 'sys.exit(0 if _res.get("collect_ok"' in src, "exit code 미배선"
    assert "dependency_failed" in src, "의존 skip 미배선"
    assert '_cr.skip("portfolio_snapshot"' in src
    assert '_cr.skip("regime"' in src
    assert '_cr.run("indicators", critical=True' in src
    assert '_cr.run("portfolio_etf", critical=True' in src
    # S1+N4-c: regime 은 indicators ∧ ETF ∧ complete snapshot ∧ aux(SKEW/PC) 의존
    assert "if _ind_ok and _etf_ok and _snap_ok and _aux_ok:" in src, "regime 의존 체인 미배선"
    assert 'status != "complete"' in src or '_st != "complete"' in src, "snapshot status 계약 미배선"
    # N4: 치명 예외 승격(프로세스 종료 금지 — Streamlit 보호)
    assert "class CollectionFatalError" in src, "치명 예외 미정의"
    assert "raise CollectionFatalError" in src, "치명 예외 승격 미배선"


def test_bat_preserves_exit_code():
    bat = _read("run_collect.bat")
    assert "set RC=%errorlevel%" in bat
    assert "exit /b %RC%" in bat

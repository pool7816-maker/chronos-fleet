# ══════════════════════════════════════════════════════════════════════
# tests/test_cascade_n5_adversarial.py — Cascade 내성 N5 (적대적 통합)
#
# N1~N4 단위 계약을 교차·종단으로 엮어, 출발점이던 "단일 오염값 → 전체 붕괴"가
# 실제로 죽었음을 입증한다. (단위 격리는 N1~N4 가 담당 — 여기선 통합/경계 차이.)
#   1) inf 1개가 모든 읽기 경계에서 일관 강등(교차)
#   2) 종단: 오염 지표 1개가 run_regime 전체로 번지지 않음(봉쇄)
#   3) 동일 치명 예외 — CLI 는 exit 1, Streamlit 은 프로세스 유지(경계 차이)
#   4) fetch 단계(백업 이전·_cr 프레임 밖) 예외도 run log 에 남음(사일런트 사망 차단)
# ══════════════════════════════════════════════════════════════════════

import math

import pytest

import collect_all as ca
from analyzers import regime
from analyzers import period_analytics as pa


def _seed_calm(db):
    _n = lambda b, k: [round(b + 0.001 * i, 4) for i in range(k)]
    db.add_series("VIX", _n(15, 10))
    db.add_series("MOVE", _n(90, 10))
    db.add_series("SKEW", _n(125, 10))
    db.add_series("VIX3M", _n(16, 10))     # v2026.06.25 critical 게이트 편입
    db.add_series("HY_SPREAD", [3.0] * 5)
    db.add_series("FEAR_GREED", [55] * 5)
    db.add_series("PC_EQUITY", _n(0.6, 5))
    db.set_qqq_mdd(0.0)
    import database as _dbm
    from datetime import date as _date
    _dbm.publish_portfolio_snapshot(_date.today().isoformat(), [], [])


def _all_floats_finite(obj) -> bool:
    """결과 트리 전체에 NaN/inf float 이 하나도 없는가(종단 봉쇄 검증)."""
    if isinstance(obj, float):
        return math.isfinite(obj)
    if isinstance(obj, dict):
        return all(_all_floats_finite(v) for v in obj.values())
    if isinstance(obj, (list, tuple)):
        return all(_all_floats_finite(v) for v in obj)
    return True


# ── 1) inf 1개 → 모든 읽기 경계 일관 강등(교차) ────────────────
def test_inf_consistent_across_all_read_boundaries(temp_db):
    temp_db.add_indicator("XKW", float("inf"))
    # regime 경계
    assert regime._get("XKW") is None
    assert regime._get_latest("XKW", 5) == []
    # period_analytics 경계
    assert pa._get_latest_value("XKW") is None
    assert pa._get_avg_value("XKW", "2000-01-01", "2999-12-31") is None
    # 점수 경계(in-memory) — 최고구간 둔갑 아님
    assert pa._score_value(float("inf"), [0, 1, 2], [10, 20, 30, 40]) is None


# ── 2) 종단: 오염 지표 1개가 regime 전체로 번지지 않음(봉쇄) ───
def test_single_corrupt_indicator_contained_in_regime(temp_db):
    _seed_calm(temp_db)
    # 단일 오염 주입: 최신 SKEW = inf (날짜는 신선)
    temp_db.add_indicator("SKEW", float("inf"))

    r = regime.run_regime(save=True)

    # (a) 크래시 없음 + 핵심 레짐 생존
    assert r["priority"] is not None and r["label"]
    # (b) 오염값은 읽기 경계에서 None 으로 봉쇄(inf 미전파)
    assert r["skew"] is None
    # (c) 결과 트리 어디에도 NaN/inf float 없음(종단 봉쇄)
    assert _all_floats_finite(r)
    # (d) 데이터품질 게이트가 오염을 가시화(조용히 통과 아님)
    dq = r["data_quality"]
    assert dq["level"] != "ok"
    assert any("SKEW" in s for s in dq["stale_core"])
    # (e) judge 크래시는 아니므로 graceful — actions 는 유효·저장됨
    #     (fail-closed 는 N3, 여기선 읽기경계 degradation 봉쇄)
    assert r["actions_usable"] is True
    assert r.get("save_ok") is True


# ── 3) 동일 치명 예외 — CLI exit 1 vs Streamlit 프로세스 유지 ──
def test_cli_vs_streamlit_divergence(temp_db, monkeypatch):
    def _boom(*a, **k):
        raise RuntimeError("동일 치명")
    monkeypatch.setattr(ca, "_collect_all_body", _boom)
    monkeypatch.setattr(ca, "_write_run_log", lambda t, cr, **k: None)

    # CLI 경계: 예외 → exit code 1 (__main__ 계약 재현)
    def _cli_exit():
        try:
            res = ca.collect_all(save_to_db=True)
        except ca.CollectionFatalError:
            res = {"collect_ok": False}
        return 0 if res.get("collect_ok", True) else 1
    assert _cli_exit() == 1

    # Streamlit 경계: 동일 예외 잡고 계속(프로세스 미종료)
    flow = []
    try:
        ca.collect_all(save_to_db=True)
    except ca.CollectionFatalError:
        flow.append("st.error")          # 배너 표시 후
    flow.append("rerun_continues")        # 스크립트 계속
    assert flow == ["st.error", "rerun_continues"]


def test_collect_all_raises_fatal_not_systemexit(temp_db, monkeypatch):
    """collect_all 은 SystemExit 가 아닌 CollectionFatalError 만 던진다(Streamlit 보호)."""
    monkeypatch.setattr(ca, "_collect_all_body",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
    monkeypatch.setattr(ca, "_write_run_log", lambda t, cr, **k: None)
    with pytest.raises(ca.CollectionFatalError):
        ca.collect_all(save_to_db=True)


# ── 4) fetch 단계(백업 이전·_cr 프레임 밖) 예외도 run log 에 남음 ──
def test_fetch_stage_failure_still_writes_runlog(temp_db, monkeypatch):
    captured = {}
    monkeypatch.setattr(ca, "_write_run_log", lambda t, cr, **k: captured.update(cr=cr))

    def _fetch_boom():
        raise RuntimeError("FRED 수집 폭발(프레임 밖)")
    monkeypatch.setattr(ca, "fred_fetch_all", _fetch_boom)

    with pytest.raises(ca.CollectionFatalError):
        ca.collect_all(save_to_db=True)

    # 본문이 _cr 단계에 도달하기 전(fetch)에서 죽어도 run log 는 fatal 로 남음
    cr = captured["cr"]
    assert cr.ok is False
    assert any(s.name == "fatal" and s.status == "failed" for s in cr.stages)

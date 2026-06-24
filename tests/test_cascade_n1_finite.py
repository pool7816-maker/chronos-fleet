# ══════════════════════════════════════════════════════════════════════
# tests/test_cascade_n1_finite.py — Cascade 내성 N1 (읽기 경계 finite sanitize)
#
# 위협 모델(검증됨):
#   · SQLite 는 NaN 저장 시 NULL 로 강제 → OLD `float(None)` 이 TypeError 로
#     _get_latest 전체를 [] 로 강등(단일 NULL 행 = 키워드 전체 이력 소실 cascade).
#   · inf 는 DB 에 그대로 저장/조회 → 비유한 값이 룰 입력으로 침투.
#   · in-memory 계산(yfinance/pandas NaN, 0division inf)이 점수·판정에 직접 침투.
# N1: 모든 읽기 경계에서 비유한을 None 으로 강등(행 단위 격리) + 데이터품질 가시화.
# ══════════════════════════════════════════════════════════════════════

import math

from analyzers import regime
from analyzers import period_analytics as pa


# ── 중립 헬퍼 계약 ──────────────────────────────────────────────
def test_numeric_utils_contracts():
    import numeric_utils as nu
    assert nu.finite_or_none(1.5) == 1.5
    assert nu.finite_or_none(float("nan")) is None
    assert nu.finite_or_none(float("inf")) is None
    assert nu.finite_or_none(float("-inf")) is None
    assert nu.finite_or_none(None) is None
    assert nu.finite_or_none("x") is None
    assert nu.is_finite(0.0) is True
    assert nu.is_finite(float("nan")) is False
    # sanitize: 오염(NaN/inf)만 기록, None(이미 결측)은 기록 안 함
    sink: list = []
    assert nu.sanitize(float("nan"), sink=sink, label="vix") is None
    assert sink == [{"label": "vix", "raw": repr(float("nan"))}]
    assert nu.sanitize(None, sink=sink) is None
    assert len(sink) == 1
    assert nu.sanitize(3.0, sink=sink) == 3.0
    assert len(sink) == 1


def test_reexport_paths_preserved():
    """기존 import 경로 보존(계층 역전 해소하되 회귀 0)."""
    from analyzers.ai_context import finite_or_none as a
    from database import finite_or_none as b, _finite
    assert a(float("inf")) is None
    assert b(float("nan")) is None
    assert _finite(2.0) is True and _finite(float("nan")) is False


# ── _score_value: NaN→최고구간 둔갑 차단(상류 누수) ────────────
def test_score_value_nonfinite_not_top_bucket():
    th, sc = [0, 1, 2], [10, 20, 30, 40]
    assert pa._score_value(float("nan"), th, sc) is None    # 최고구간(40) 아님
    assert pa._score_value(float("inf"), th, sc) is None
    assert pa._score_value(5.0, th, sc) == 40               # 정상 최고구간 불변
    assert pa._score_value(-1.0, th, sc) == 10
    assert pa._score_value(None, th, sc) is None


# ── _get_latest: NULL/inf 행 격리(전체 소실 차단) ──────────────
def test_get_latest_isolates_bad_rows(temp_db):
    # 최신=NULL(NaN 저장의 실제 형태) + inf + 정상 2개
    with temp_db.conn() as c:
        from tests.conftest import _BASE
        from datetime import timedelta
        rows = [(0, None), (1, float("inf")), (2, 11.0), (3, 12.0)]
        for off, v in rows:
            d = (_BASE - timedelta(days=off)).isoformat()
            c.execute("INSERT OR REPLACE INTO market_indicators(date,keyword,value) "
                      "VALUES(?,?,?)", (d, "TEST_KW", v))
    vals = regime._get_latest("TEST_KW", 4)
    # 비유한·NULL 은 빠지고 정상값만 — OLD 라면 float(None) 크래시로 전체 [] 였음
    assert all(math.isfinite(v) for v in vals)
    assert 11.0 in vals and 12.0 in vals
    # 최신 1개(_get)가 비유한이면 None 강등(미산출) — 다음 정상값으로 폴백 안 함(보수)
    assert regime._get("TEST_KW") is None


# ── period_analytics 읽기 경계 ─────────────────────────────────
def test_get_latest_value_drops_inf(temp_db):
    temp_db.add_indicator("INFL_KW", float("inf"))
    assert pa._get_latest_value("INFL_KW") is None
    temp_db.add_indicator("INFL_KW", 2.5)
    assert pa._get_latest_value("INFL_KW") == 2.5


def test_get_avg_value_drops_nonfinite_result(temp_db):
    """열에 inf 가 섞이면 SQLite AVG 결과가 inf → None 강등."""
    from datetime import date
    d = date.today().isoformat()
    temp_db.add_indicator("AVG_KW", float("inf"), d)
    out = pa._get_avg_value("AVG_KW", "2000-01-01", "2999-12-31")
    assert out is None       # 비유한 평균 강등(오염된 정상값 위장 차단)


# ── 데이터품질: 신선하나 비유한인 값 적발(N1-c) ────────────────
def _seed_all_fresh(temp_db):
    from datetime import date
    for kw in ("VIX", "MOVE", "VIX3M", "SKEW", "HY_SPREAD", "PC_EQUITY", "SAHM_RULE", "ICSA"):
        temp_db.add_indicator(kw, 1.0)
    with temp_db.conn() as c:
        c.execute("INSERT OR REPLACE INTO portfolio_etf(date,ticker,price) "
                  "VALUES(?,?,?)", (date.today().isoformat(), "QQQ", 100.0))


def test_data_quality_flags_fresh_but_nonfinite(temp_db):
    _seed_all_fresh(temp_db)
    assert regime._assess_data_quality()["level"] == "ok"
    # SKEW 를 오늘자 inf 로 오염(날짜는 신선) → 정체와 동급(core)으로 적발
    temp_db.add_indicator("SKEW", float("inf"))
    out = regime._assess_data_quality()
    assert out["level"] != "ok"
    assert any("SKEW" in s and "비유한" in s for s in out["stale_core"]), out["stale_core"]

# ══════════════════════════════════════════════════════════════════════
# tests/test_vehicle_monitor.py — P25-Q3 비히클 건전성 모니터
#
# 코어 8 중 위기 실존 이력 펀드는 QLD/EDV/AVUV 뿐 — 신생 스태킹 ETF 폐지·
# 유동성 리스크 감시. 판정은 순수 함수(_vehicle_verdict), 월 1회 캐시는
# fetch 주입으로 hermetic 검증 (네트워크 불요).
# ══════════════════════════════════════════════════════════════════════

import json

import health_check as hc
from config import PORTFOLIO_TICKERS, VEHICLE_MONITOR


CFG = VEHICLE_MONITOR


# ── _vehicle_verdict (순수 함수) ─────────────────────────────────────

def test_verdict_healthy():
    level, msg = hc._vehicle_verdict("RSSB", 500.0, 3.2, CFG, "NTSX")
    assert level == "ok" and "RSSB" in msg


def test_verdict_aum_warn():
    """AUM $40M — floor 50 미달 → warn + fallback 표시."""
    level, msg = hc._vehicle_verdict("RSSY", 40.0, 2.0, CFG, "제거 + RSSB 증액")
    assert level == "warn"
    assert "RSSB 증액" in msg


def test_verdict_aum_fail():
    """AUM $20M — fail floor 25 미달 → 폐지 리스크 [FAIL]."""
    level, msg = hc._vehicle_verdict("GDE", 20.0, 1.0, CFG, "GLD+SPY")
    assert level == "fail"
    assert "GLD+SPY" in msg
    assert "실패 티커 0%" in msg and "자동 교체 금지" in msg


def test_verdict_volume_warn():
    """AUM 충분해도 거래대금 $0.2M/일 → 유동성 warn."""
    level, msg = hc._vehicle_verdict("KMLM", 200.0, 0.2, CFG)
    assert level == "warn" and "유동성" in msg


def test_verdict_fetch_failed_warn_not_fail():
    """조회 실패(None)는 warn — 정보성 감시라 fail-closed 금지."""
    level, _ = hc._vehicle_verdict("CTA", None, None, CFG)
    assert level == "warn"


def test_verdict_volume_missing_ok():
    """AUM 정상 + 거래대금만 결측 → ok (부분 데이터 관대)."""
    level, _ = hc._vehicle_verdict("EDV", 1000.0, None, CFG)
    assert level == "ok"


# ── config 계약 ──────────────────────────────────────────────────────

def test_fallback_fields_designated():
    """결재 표: QLD 제외 코어 7종 전부 fallback 보유."""
    core = {t["ticker"]: t for t in PORTFOLIO_TICKERS if t.get("weight", 0) > 0}
    assert len(core) == 8
    assert "fallback" not in core["QLD"]          # 폐지 리스크 사실상 0
    for tk in ("RSSB", "EDV", "RSSY", "KMLM", "CTA", "GDE", "AVUV"):
        assert core[tk].get("fallback"), f"{tk} fallback 누락"


def test_monitor_thresholds_sane():
    assert CFG["aum_fail_musd"] < CFG["aum_warn_musd"]


# ── check_vehicle_health 캐시 (fetch 주입 — hermetic) ────────────────

def _run_counts(fn, *args, **kw):
    before = dict(hc._counts)
    fn(*args, **kw)
    return {k: hc._counts[k] - before[k] for k in before}


def test_monthly_cache_single_fetch(tmp_path):
    """같은 달 2회 실행 → fetch 는 1회만, WARN/FAIL 은 캐시로 재판정 유지."""
    db = str(tmp_path / "chronos.db")
    open(db, "wb").close()
    calls = []

    def fake_fetch(ticker):
        calls.append(ticker)
        return {"aum_musd": 30.0, "vol_musd": 2.0}   # warn 구간 (50 미달)

    d1 = _run_counts(hc.check_vehicle_health, db, fetch=fake_fetch)
    n_first = len(calls)
    assert n_first == 8                                # 코어 8 조회
    assert d1["WARN"] >= 8

    d2 = _run_counts(hc.check_vehicle_health, db,
                     fetch=lambda t: (_ for _ in ()).throw(AssertionError))
    assert len(calls) == n_first                       # 재조회 없음 (캐시)
    assert d2["WARN"] >= 8                             # 경고는 달 내내 유지

    with open(hc._vehicle_cache_path(db), encoding="utf-8") as f:
        cached = json.load(f)
    assert set(cached["stats"].keys()) == {
        t["ticker"] for t in PORTFOLIO_TICKERS if t.get("weight", 0) > 0}


def test_stale_month_cache_refetches(tmp_path):
    """지난달 캐시 → 신규 조회 발생."""
    db = str(tmp_path / "chronos.db")
    open(db, "wb").close()
    with open(hc._vehicle_cache_path(db), "w", encoding="utf-8") as f:
        json.dump({"month": "2020-01", "stats": {}}, f)
    calls = []

    def fake_fetch(ticker):
        calls.append(ticker)
        return {"aum_musd": 500.0, "vol_musd": 5.0}

    d = _run_counts(hc.check_vehicle_health, db, fetch=fake_fetch)
    assert len(calls) == 8
    assert d["FAIL"] == 0 and d["OK"] >= 8


def test_default_health_never_starts_uncapped_vehicle_network(tmp_path, monkeypatch):
    db = str(tmp_path / "chronos.db")
    open(db, "wb").close()
    monkeypatch.delenv("CHRONOS_HEALTH_ALLOW_NETWORK", raising=False)
    monkeypatch.setattr(
        hc, "_fetch_vehicle_stats",
        lambda _ticker: (_ for _ in ()).throw(AssertionError("network called")),
    )
    delta = _run_counts(hc.check_vehicle_health, db)
    assert delta["WARN"] == 1
    assert not (tmp_path / "vehicle_check.json").exists()

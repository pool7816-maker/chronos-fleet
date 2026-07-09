# ══════════════════════════════════════════════════════════════════════
# tests/test_corr_health.py — P29-K2 상관 판정 배선 핀
#
# 2026-04-03 정의 후 미배선이던 CORR_RULES 의 배선 검증: 밴드 경계,
# 1Y 단독 격발 금지 병기, 2분기말 연속 자동 등재, 그룹 정정(RSSY/RSST).
# ══════════════════════════════════════════════════════════════════════

from datetime import date

import config
import health_check as hc
from health_check import _corr_verdict, _last_quarter_ends


def _run_counts(fn, *args):
    before = dict(hc._counts)
    fn(*args)
    return {k: hc._counts[k] - before[k] for k in before}


# ── ① 밴드 판정 (순수 함수) ──────────────────────────────────────────

def test_stacking_bands():
    # 코요리 실측 RSSB 0.957 → danger_hi WARN (수동 리뷰가 잡던 것의 자동화)
    lv, msg = _corr_verdict(0.957, None, "stacking")
    assert lv == "warn" and "0.9" in msg and "축소 검토" in msg
    assert _corr_verdict(0.87, None, "stacking")[0] == "info"      # caution
    assert _corr_verdict(0.60, None, "stacking")[0] == "ok"        # normal
    lv_lo, msg_lo = _corr_verdict(0.35, None, "stacking")
    assert lv_lo == "warn" and "디커플" in msg_lo                   # danger_lo


def test_alternative_bands():
    assert _corr_verdict(0.45, None, "alternative")[0] == "warn"   # 주식화
    assert _corr_verdict(0.30, None, "alternative")[0] == "info"
    assert _corr_verdict(0.10, None, "alternative")[0] == "ok"


def test_no_solo_1y_firing_note():
    """1Y 단독 격발 금지 — 3M 정상이면 '관찰 우선' 병기 (코요리 KMLM 원칙)."""
    lv, msg = _corr_verdict(0.957, 0.60, "stacking")   # 3M 은 정상 밴드
    assert lv == "warn" and "관찰 우선" in msg
    lv2, msg2 = _corr_verdict(0.957, 0.95, "stacking")  # 3M 도 이탈
    assert lv2 == "warn" and "관찰 우선" not in msg2


def test_unjudgeable_groups():
    assert _corr_verdict(0.95, None, "equity_core")[0] is None
    assert _corr_verdict(None, None, "stacking")[0] is None


# ── ② 그룹 정정 핀 (결재 2026-07-09) ─────────────────────────────────

def test_corr_group_correction():
    assert config.CORR_GROUP["RSSY"] == "stacking"       # alternative 오탐 정정
    assert config.CORR_GROUP["QLD"] == "equity_core"     # 주식 본대 판정 제외
    assert config.CORR_GROUP["AVUV"] == "equity_core"
    assert "RSST" not in config.CORR_GROUP               # 죽은 티커 제거


# ── ③ DB 판정 + 2분기 연속 자동 등재 ─────────────────────────────────

def _seed_corr(db, ticker, date_str, c1y, c3m=None):
    with db.conn() as c:
        c.execute(
            "INSERT OR REPLACE INTO portfolio_etf"
            "(date,ticker,price,corr_252d,corr_63d) VALUES(?,?,100,?,?)",
            (date_str, ticker, c1y, c3m))


def test_check_correlation_health_danger_warn(temp_db):
    _seed_corr(temp_db, "RSSB", date.today().isoformat(), 0.957, 0.60)
    d = _run_counts(hc.check_correlation_health, temp_db.path)
    assert d["WARN"] == 1 and d["FAIL"] == 0


def test_two_quarter_streak_auto_enrollment(temp_db):
    """2분기말 연속 caution 이상 → '축소 후보 자동 등재' WARN 추가."""
    today = date.today().isoformat()
    qes = _last_quarter_ends(date.today(), 2)
    _seed_corr(temp_db, "RSSB", today, 0.957, 0.95)
    for qe, v in zip(qes, (0.957, 0.91)):
        _seed_corr(temp_db, "RSSB", qe, v)
    d = _run_counts(hc.check_correlation_health, temp_db.path)
    assert d["WARN"] == 2        # danger WARN + 자동 등재 WARN


def test_one_quarter_only_no_enrollment(temp_db):
    """직전 분기말 이력이 1개뿐이면 등재 안 함 (검정불가 게이트)."""
    today = date.today().isoformat()
    qes = _last_quarter_ends(date.today(), 2)
    _seed_corr(temp_db, "RSSB", today, 0.87)
    _seed_corr(temp_db, "RSSB", qes[0], 0.90)
    d = _run_counts(hc.check_correlation_health, temp_db.path)
    assert d["WARN"] == 0        # caution 은 info(OK) — 등재 WARN 없음


def test_no_data_silent(temp_db):
    """상관 이력 전무 — WARN 없이 대기 안내만 (검정불가 게이트)."""
    d = _run_counts(hc.check_correlation_health, temp_db.path)
    assert d["WARN"] == 0 and d["OK"] == 1

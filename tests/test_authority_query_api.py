# ══════════════════════════════════════════════════════════════════════
# tests/test_authority_query_api.py — Phase E 권위 조회 단일 API
#
# 불변식 2: 현재 포트폴리오는 권위 메타 날짜로만 조회. 전량 매도 시 빈 권위날짜의
# 0행을 반환해 과거 보유 부활 차단. 발행(published)/최신 시도(latest_attempt) 분리로
# "D complete + D+1 partial" 동시 노출. integrity_ok 로 행 정합 교차검증.
# ══════════════════════════════════════════════════════════════════════

from datetime import date, timedelta

import database as db


def _daily_row(ticker, weight, mv, pnl_usd=10.0, pnl_pct=1.0):
    return {"ticker": ticker, "weight_pct": weight, "market_value_usd": mv,
            "shares": 1, "avg_cost_usd": 100, "current_price": 110,
            "target_weight_pct": weight, "drift_pct": 0,
            "pnl_pct": pnl_pct, "pnl_usd": pnl_usd, "daily_ret_pct": 0,
            "peak_price_252d": 120, "mdd_from_peak": -5, "is_satellite": 0,
            "source": "test"}


def _holding_row(ticker, weight):
    return {"ticker": ticker, "weight_pct": weight, "amount_krw": 0, "memo": "t"}


# ── 발행/시도 분리 + 기본 형태 ───────────────────────────────────
def test_published_and_latest_attempt_separated(temp_db):
    d0 = "2026-06-18"
    d1 = "2026-06-19"
    db.publish_portfolio_snapshot(d0,
        [_daily_row("QLD", 100.0, 1000.0)], [_holding_row("QLD", 100.0)])
    # D+1 부분 실패(가격 미확보) — complete 발행은 안 됨, 시도만 기록
    db.record_snapshot_attempt(d1, "partial", missing_tickers=["QLD"])

    auth = db.load_authoritative_portfolio_snapshot()
    assert auth["found"] is True
    assert auth["date"] == d0                      # 발행은 여전히 D0(직전 complete 보존)
    assert auth["published_status"] == "complete"
    assert auth["latest_attempt_status"] == "partial"   # D+1 실패 노출
    assert auth["row_count"] == 1
    assert auth["holdings"] == {"QLD": 100.0}
    assert auth["integrity_ok"] is True


# ── 전량 매도 빈 complete → 모든 소비처 빈 포트(부활 0) ──────────
def test_empty_complete_returns_empty_everywhere(temp_db):
    d0 = "2026-06-18"
    d1 = "2026-06-19"
    db.publish_portfolio_snapshot(d0,
        [_daily_row("QLD", 100.0, 1000.0)], [_holding_row("QLD", 100.0)])
    # 전량 매도 → 빈 complete 발행
    db.publish_portfolio_snapshot(d1, [], [])

    auth = db.load_authoritative_portfolio_snapshot()
    assert auth["found"] is True and auth["date"] == d1
    assert auth["row_count"] == 0 and auth["holdings"] == {} and auth["daily_rows"] == []
    assert auth["integrity_ok"] is True

    # 소비처: get_latest_portfolio_state (MAX(date) 아님 — 권위날짜) → []
    assert db.get_latest_portfolio_state() == []

    # 소비처: exposure → 빈 dict (직전 보유 부활 없음)
    from analyzers.exposure import _load_latest_market_values
    mv, asof = _load_latest_market_values()
    assert mv == {} and asof == d1


# ── 정상 보유: 소비처가 권위날짜 데이터 반환 ─────────────────────
def test_consumers_use_authoritative_date(temp_db):
    d0 = "2026-06-19"
    db.publish_portfolio_snapshot(d0,
        [_daily_row("QLD", 60.0, 600.0), _daily_row("RSSB", 40.0, 400.0)],
        [_holding_row("QLD", 60.0), _holding_row("RSSB", 40.0)])

    rows = db.get_latest_portfolio_state()
    assert {r["ticker"] for r in rows} == {"QLD", "RSSB"}

    from analyzers.exposure import _load_latest_market_values
    mv, asof = _load_latest_market_values()
    assert mv == {"QLD": 600.0, "RSSB": 400.0} and asof == d0


# ── integrity_ok: 메타 행수 != 실제 행수 감지 ────────────────────
def test_integrity_detects_rowcount_mismatch(temp_db):
    d0 = "2026-06-19"
    db.publish_portfolio_snapshot(d0,
        [_daily_row("QLD", 100.0, 1000.0)], [_holding_row("QLD", 100.0)])
    # 메타 published_row_count 를 인위적으로 어긋나게(부분쓰기 모사)
    with temp_db.conn() as c:
        c.execute("UPDATE portfolio_snapshot_meta SET published_row_count=5 WHERE date=?",
                  (d0,))
    auth = db.load_authoritative_portfolio_snapshot()
    assert auth["integrity_ok"] is False


# ── 발행 이력 없음 → found False, 빈 형태 ────────────────────────
def test_no_snapshot_found_false(temp_db):
    auth = db.load_authoritative_portfolio_snapshot()
    assert auth["found"] is False
    assert auth["holdings"] == {} and auth["daily_rows"] == []
    assert auth["row_count"] == 0 and auth["integrity_ok"] is True

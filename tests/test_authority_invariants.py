# ══════════════════════════════════════════════════════════════════════
# tests/test_authority_invariants.py — 권위 데이터 모델 핵심 불변식 (v2026.06.19)
#
# 코드리뷰 4건(전량매도 계약단절 / dirty 뒤 BUY·SELL 누출 / FIFO 오류 무시 /
# AI None 크래시)을 못박는다. ①② 는 Phase A 권위 불변식(목표비중 위장 금지 +
# dirty 시 실행 보류)을 깨던 회귀.
# ══════════════════════════════════════════════════════════════════════

import os
import re
from datetime import date

import database as db
from analyzers import regime
from analyzers.portfolio_state import auto_snapshot_portfolio_state

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _add_trade(temp_db, d, ticker, action, qty, price):
    with temp_db.conn() as c:
        c.execute("INSERT INTO trades(date,ticker,action,quantity,price) "
                  "VALUES(?,?,?,?,?)", (d, ticker, action, qty, price))


# ── ① 전량 매도 후에도 빈 complete 스냅샷 발행 + dirty 해제 ───────────────
def test_full_liquidation_publishes_empty_and_clears_dirty(temp_db):
    today = date.today().isoformat()
    from tests.conftest import snap_rows
    # 직전 정상 보유 발행 → 거래 변경(dirty) 모사
    db.publish_portfolio_snapshot(today, *snap_rows({"AAA": 100.0}))
    db.mark_portfolio_snapshot_dirty(today + " 16:00:00")
    assert db.load_authoritative_portfolio_snapshot()["dirty"] is True

    # 전량 매도 거래(보유 0) → 재수집
    _add_trade(temp_db, today, "AAA", "BUY", 10, 100.0)
    _add_trade(temp_db, today, "AAA", "SELL", 10, 110.0)
    auto_snapshot_portfolio_state(today, verbose=False)

    auth = db.load_authoritative_portfolio_snapshot()
    assert auth["found"] is True          # 빈 스냅샷도 발행됨(조기 return 회귀 차단)
    assert auth["dirty"] is False         # dirty 해제
    assert auth["holdings"] == {}         # 빈 보유 — 과거 보유 잔존 아님


# ── ② dirty + 위기 MDD 에서도 BUY/SELL 0건(현재비중 없는 풀베팅도 보류) ─────
def _seed_crisis(temp_db):
    temp_db.add_series("VIX", [42] * 10)
    temp_db.add_series("MOVE", [140] * 10)
    temp_db.add_series("SKEW", [125] * 10)
    temp_db.add_series("HY_SPREAD", [6.0] * 5)
    temp_db.add_series("FEAR_GREED", [10] * 5)
    temp_db.add_series("PC_EQUITY", [1.1] * 5)
    temp_db.set_qqq_mdd(-35.0)            # 3단계 풀베팅(BUY QLD, current_pct 없음) 유발
    today = date.today().isoformat()
    from tests.conftest import snap_rows
    db.publish_portfolio_snapshot(today, *snap_rows({"QLD": 20.0, "SGOV": 30.0}))
    return today


def _buy_sell(items):
    return [a for a in items if isinstance(a, dict) and a.get("action") in ("BUY", "SELL")]


def test_dirty_gate_blocks_all_buy_sell_even_in_crisis(temp_db):
    today = _seed_crisis(temp_db)
    # 신선 상태: 위기라 BUY/SELL 실행 지시가 존재해야(게이트 검증 전제)
    fresh = regime.run_regime(save=False)
    assert fresh["portfolio_status"]["usable_for_actions"] is True
    assert len(_buy_sell(fresh["action_items"])) >= 1, "위기 시 BUY/SELL 지시 전제 미충족"

    # 거래 변경(dirty) → 모든 BUY/SELL 보류(WATCH·신호만 유지)
    db.mark_portfolio_snapshot_dirty(today + " 16:00:00")
    dirty = regime.run_regime(save=False)
    assert dirty["portfolio_status"]["usable_for_actions"] is False
    assert _buy_sell(dirty["action_items"]) == [], "dirty 인데 BUY/SELL 잔존(누출)"
    assert dirty["vix"] == 42.0           # 시장 신호는 유지


# ── ③ S3 승인형 over_sell: 미승인 차단 / 승인 시 비치명 발행 ──────────────
def test_unapproved_oversell_blocks_publish(temp_db):
    """신규/미승인 over_sell(오타성 초과매도)은 partial 차단."""
    today = date.today().isoformat()
    _add_trade(temp_db, today, "AAA", "BUY", 10, 100.0)
    _add_trade(temp_db, today, "AAA", "SELL", 15, 110.0)   # 미승인 over_sell
    auto_snapshot_portfolio_state(today, verbose=False)
    assert db.load_authoritative_portfolio_snapshot()["found"] is False   # 차단


def test_approved_oversell_publishes(temp_db):
    """명시 승인(ledger_exception)된 과거 over_sell 만 비치명 → 발행 계속."""
    today = date.today().isoformat()
    _add_trade(temp_db, today, "AAA", "BUY", 10, 100.0)
    _add_trade(temp_db, today, "AAA", "SELL", 15, 110.0)   # over_sell → AAA net 0
    with temp_db.conn() as c:
        sell_rid = c.execute("SELECT rowid FROM trades WHERE action='SELL'").fetchone()[0]
    db.approve_ledger_exception(sell_rid, "over_sell")     # 승인
    auto_snapshot_portfolio_state(today, verbose=False)

    auth = db.load_authoritative_portfolio_snapshot()
    assert auth["found"] is True          # 승인 → 비치명 → 발행(닫힌 종목 빈 보유)
    assert auth["holdings"] == {}


def test_fatal_validation_records_partial(temp_db):
    """invalid_action 등 치명 오류는 보유 오기재 위험 → partial(발행 보류)."""
    today = date.today().isoformat()
    with temp_db.conn() as c:
        c.execute("INSERT INTO trades(date,ticker,action,quantity,price) "
                  "VALUES(?,?,?,?,?)", (today, "AAA", "DIVIDEND", 10, 100.0))
    auto_snapshot_portfolio_state(today, verbose=False)

    auth = db.load_authoritative_portfolio_snapshot()
    assert auth["found"] is False         # complete 발행 안 됨
    with temp_db.conn() as c:
        row = c.execute("SELECT status, published_at FROM portfolio_snapshot_meta "
                        "WHERE date=?", (today,)).fetchone()
    assert row is not None and row[0] == "partial" and row[1] is None


# ── ④ AI 컨텍스트 None 가드(qqq_mdd / 4분면 inflation) 소스 못박기 ──────────
def test_09_ask_none_guards_present():
    with open(os.path.join(_ROOT, "pages/09_ask.py"), encoding="utf-8") as f:
        src = f.read()
    # qqq_mdd: 키 존재+None 시 None*100 크래시 방지(or 0)
    assert re.search(r'r\.get\(["\']qqq_mdd["\']\)\s*or\s*0', src), "qqq_mdd None 가드 누락"
    # 4분면: growth 만이 아니라 inflation 도 None 아님 확인
    assert 'q.get("inflation") is not None' in src, "4분면 inflation None 가드 누락"

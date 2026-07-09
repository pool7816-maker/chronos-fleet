# ══════════════════════════════════════════════════════════════════════
# tests/test_execution_ledger.py — P29-K1 집행 원장 핀
#
# rule_attribution.executed 배선: trades 대조 매칭 + pending/overdue/lapsed
# 3분류. 전부 hermetic (temp_db) — 매칭 윈도/제외 규약/추상 티커가 핀 대상.
# 날짜는 2026-03 고정 (US 휴장일 없음 — 영업일 계산 결정적).
# ══════════════════════════════════════════════════════════════════════

from analyzers.execution_ledger import (
    match_executions, pending_directives, execution_rate_summary, _bd_add,
)
from database import upsert_rule_attribution, get_connection


def _add_trade(db, d, ticker, action, leg_type=None):
    with db.conn() as c:
        c.execute(
            "INSERT INTO trades (date, ticker, action, quantity, price, "
            "amount_krw, memo, leg_type) VALUES (?,?,?,1,100,0,'test',?)",
            (d, ticker, action, leg_type))


def _executed(rule_id: str) -> int:
    con = get_connection()
    try:
        return con.execute(
            "SELECT executed FROM rule_attribution WHERE rule_id=?",
            (rule_id,)).fetchone()[0]
    finally:
        con.close()


# ── ① 매칭 (방향·윈도·제외 규약) ─────────────────────────────────────

def test_buy_match_within_window(temp_db):
    upsert_rule_attribution("2026-03-02", "GEAR_MAIN1", "BUY", "QLD", 10.0)
    _add_trade(temp_db, "2026-03-04", "QLD", "BUY")
    out = match_executions("2026-03-06")
    assert out == {"checked": 1, "matched": 1}
    assert _executed("GEAR_MAIN1") == 1


def test_direction_mismatch_no_match(temp_db):
    upsert_rule_attribution("2026-03-02", "QLD_CUTLOSS_1", "SELL", "QLD", -10.0)
    _add_trade(temp_db, "2026-03-03", "QLD", "BUY")     # 방향 불일치
    assert match_executions("2026-03-06")["matched"] == 0
    assert _executed("QLD_CUTLOSS_1") == 0


def test_trade_after_window_no_match(temp_db):
    # last_seen 03-02 + 5영업일 = 03-09 마감 → 03-10 체결은 불인정
    upsert_rule_attribution("2026-03-02", "QLD_CUTLOSS_1", "SELL", "QLD", -10.0)
    _add_trade(temp_db, "2026-03-10", "QLD", "SELL")
    assert match_executions("2026-03-13")["matched"] == 0


def test_dividend_and_cash_rows_excluded(temp_db):
    upsert_rule_attribution("2026-03-02", "GEAR_MAIN1", "BUY", "QLD", 10.0)
    _add_trade(temp_db, "2026-03-03", "CASH", "BUY")               # 현금 원장
    _add_trade(temp_db, "2026-03-03", "QLD", "BUY", "DIVIDEND")    # 배당 leg
    _add_trade(temp_db, "2026-03-03", "QLD", "BUY", "AUTO_CASH")   # 자동 동기화
    assert match_executions("2026-03-06")["matched"] == 0


def test_abstract_ticker_groups(temp_db):
    # 방어자산 → 그룹(EDV/KMLM/CTA/GDE) 중 아무 SELL / 수익권자산 → 코어 SELL
    upsert_rule_attribution("2026-03-02", "REVERSE_VIX", "SELL", "방어자산", None)
    upsert_rule_attribution("2026-03-02", "DEEPBUY_SELL", "SELL", "수익권자산", None)
    _add_trade(temp_db, "2026-03-03", "KMLM", "SELL")
    _add_trade(temp_db, "2026-03-04", "AVUV", "SELL")
    out = match_executions("2026-03-06")
    assert out["matched"] == 2
    assert _executed("REVERSE_VIX") == 1 and _executed("DEEPBUY_SELL") == 1


# ── ② 3분류 (pending / overdue / lapsed) ────────────────────────────

def test_pending_within_window(temp_db):
    upsert_rule_attribution("2026-03-05", "GEAR_SCOUT", "BUY", "QQQ", 8.0)
    (d,) = pending_directives("2026-03-06")
    assert d["state"] == "pending" and d["elapsed_bd"] == 1
    assert d["label"].startswith("§2-D 선발대")


def test_overdue_signal_alive(temp_db):
    # 발행 03-02, 신호 지속(03-06/03-12 연속 발동 → 같은 에피소드 last_seen
    # 갱신) — 윈도(5bd) 초과인데 미집행 → overdue
    upsert_rule_attribution("2026-03-02", "QLD_CUTLOSS_1", "SELL", "QLD", -10.0)
    upsert_rule_attribution("2026-03-06", "QLD_CUTLOSS_1", "SELL", "QLD", -10.0)
    upsert_rule_attribution("2026-03-12", "QLD_CUTLOSS_1", "SELL", "QLD", -10.0)
    (d,) = pending_directives("2026-03-13")
    assert d["state"] == "overdue" and d["elapsed_bd"] > 5


def test_lapsed_signal_gone(temp_db):
    # last_seen 03-03 후 신호 소멸 — as_of 03-31 (달력 28일 경과) → lapsed 박제
    upsert_rule_attribution("2026-03-02", "MOVE_OVERRIDE", "SELL", "RSSB", -5.0)
    upsert_rule_attribution("2026-03-03", "MOVE_OVERRIDE", "SELL", "RSSB", -5.0)
    (d,) = pending_directives("2026-03-31")
    assert d["state"] == "lapsed"
    # 이행률 요약에 확정 미이행으로 집계
    (s,) = [r for r in execution_rate_summary() if r["rule_id"] == "MOVE_OVERRIDE"]
    assert s["episodes"] == 1 and s["executed"] == 0 and s["lapsed"] == 1


def test_executed_episode_not_listed(temp_db):
    upsert_rule_attribution("2026-03-02", "GEAR_MAIN2", "BUY", "QLD", 10.0)
    _add_trade(temp_db, "2026-03-03", "QLD", "BUY")
    match_executions("2026-03-06")
    assert pending_directives("2026-03-06") == []
    (s,) = execution_rate_summary()
    assert s["executed"] == 1 and s["lapsed"] == 0


# ── ③ 영업일 헬퍼 (R7 휴장일 규약) ───────────────────────────────────

def test_bd_add_skips_holiday():
    # 2026-07-03(금) 독립기념일 대체휴장: 07-01(수) + 2영업일 → 07-06(월)
    assert _bd_add("2026-07-01", 2) == "2026-07-06"
    # 휴장 없는 주: 03-02(월) + 5영업일 → 03-09(월)
    assert _bd_add("2026-03-02", 5) == "2026-03-09"

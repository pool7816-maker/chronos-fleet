# ══════════════════════════════════════════════════════════════════════
# tests/test_shadow_ledger.py — P23 반사실 그림자 원장
#
# 설계 §8 (PHASE23_RULE_ATTRIBUTION_DESIGN.md) 테스트 계획 구현:
# 분류 핀 / D0 시딩·결정론 / 현금흐름 미러(TLH 상쇄) / stale fail-closed /
# B1 밴드 복귀 / 에피소드 / 귀속 수식 핀 / no-lookahead.
# ══════════════════════════════════════════════════════════════════════

from datetime import date

import pytest

from analyzers.shadow_portfolio import (
    classify_rule_id, record_attributions, step_shadow, mature_attributions,
    _bd_offset, _etf_price_asof,
)
from database import upsert_rule_attribution, get_connection


CORE = ["QLD", "RSSB", "EDV", "RSSY", "KMLM", "CTA", "GDE", "AVUV"]
W = {"QLD": .20, "RSSB": .20, "EDV": .10, "RSSY": .10,
     "KMLM": .10, "CTA": .10, "GDE": .10, "AVUV": .10}


def _bd(n: int) -> str:
    return _bd_offset(date.today(), n).isoformat()


def _seed_day(db, d_iso: str, prices: dict, total_usd: float = 100_000):
    """portfolio_daily_state 하루치 시딩 (mv 는 목표비중 배분)."""
    with db.conn() as c:
        for tk, p in prices.items():
            mv = total_usd * W.get(tk, 0.1)
            c.execute(
                """INSERT OR REPLACE INTO portfolio_daily_state
                   (date, ticker, shares, current_price, market_value_usd,
                    is_satellite) VALUES (?,?,?,?,?,0)""",
                (d_iso, tk, mv / p, p, mv))


def _trade(db, d_iso: str, ticker: str, action: str, qty: float, price: float):
    with db.conn() as c:
        c.execute("INSERT INTO trades (date,ticker,action,quantity,price) "
                  "VALUES (?,?,?,?,?)", (d_iso, ticker, action, qty, price))


def _shadow_rows(db, d_iso: str, variant: str) -> dict:
    with db.conn() as c:
        return {tk: dict(shares=sh, price=pr, mv=mv, w=w, stale=st)
                for tk, sh, pr, mv, w, st in c.execute(
                    """SELECT ticker, shares, price, market_value_usd,
                              weight_pct, stale_price
                       FROM shadow_portfolio_state
                       WHERE date=? AND variant=?""", (d_iso, variant))}


# ── ① 룰 계보 분류 핀 ────────────────────────────────────────────────

@pytest.mark.parametrize("item,expected", [
    ({"action": "SELL", "ticker": "QLD",
      "reason": "§2-E Layer 2 컷로스 1차 — QQQ 60일선 붕괴 → 30%"}, "QLD_CUTLOSS_1"),
    ({"action": "SELL", "ticker": "QLD",
      "reason": "§2-E Layer 2 컷로스 2차 — QQQ 120일선 붕괴 → 20%"}, "QLD_CUTLOSS_2"),
    ({"action": "SELL", "ticker": "QLD",
      "reason": "§2-E QLD Hard Cap 35% 초과 (거품·위험) → 상한 복귀, SPY 이동"},
     "QLD_HARD_CAP"),
    ({"action": "SELL", "ticker": "방어자산",
      "reason": "🔥 역VIX 수확 — VIX 42 → 10~20% 추가 매도 후 SGOV"}, "REVERSE_VIX"),
    ({"action": "WATCH", "ticker": "SEMI",
      "reason": "⚡ SEMI 신호 발동: 신호1"}, "SEMI_SIGNAL"),
    ({"action": "WATCH", "ticker": "적립",
      "reason": "⚠️ SKEW 감속 — 155 이상, 투입 50% 축소"}, "SKEW_BRAKE"),
    ({"action": "SELL", "ticker": "RSSB",
      "reason": "MOVE 118 + TLT 1M 마이너스 → RSSB 20→15%"}, "MOVE_OVERRIDE"),
    ({"action": "SELL", "ticker": "QLD",
      "reason": "모래시계 발동 — QLD 20→15%"}, "HOURGLASS"),
    ({"action": "SELL", "ticker": "AVUV",
      "reason": "팩터 순환 스위칭 — AVUV→QUAL. HY 4.6%"}, "FACTOR_ROT"),
    ({"action": "SELL", "ticker": "EDV",
      "reason": "2단계 위기 알파 수확 — EDV 12.0%→7% 매도 → SGOV"}, "DEEPBUY_SELL"),
    ({"action": "BUY", "ticker": "QQQ",
      "reason": "🟢 선발대 격발 — 매도금 40% QQQ 즉시"}, "GEAR_SCOUT"),
    ({"action": "BUY", "ticker": "QLD",
      "reason": "🟢 본대 1차 격발 [Green Light] — 20일선 3일 안착"}, "GEAR_MAIN1"),
    ({"action": "BUY", "ticker": "QLD",
      "reason": "본대 2차 격발 — 60일선 돌파 + VIX 30↓"}, "GEAR_MAIN2"),
    ({"action": "SELL", "ticker": "GDE",
      "reason": "GDE Max 14% 초과 (평시) → 상한 복귀"}, "BAND_REBALANCE"),
    ({"action": "WATCH", "ticker": "QQQ",
      "reason": "VIX 태풍 구간. 신규 매수 중지. 딥바이 격발 조건 대기."}, "VIX_STORM"),
    ({"action": "HOLD", "ticker": "ALL",
      "reason": "현재 매매 지시 없음 — 시스템 유지"}, None),
])
def test_classify_rule_id(item, expected):
    assert classify_rule_id(item) == expected


# ── ② D0 시딩 + 결정론 ──────────────────────────────────────────────

def test_d0_seed_and_idempotent(temp_db):
    d0 = _bd(3)
    _seed_day(temp_db, d0, {tk: 100.0 for tk in CORE})
    out = step_shadow(d0)
    assert out["published"] == 2 and not out["blocked"]
    for variant in ("B0_hold", "B1_band"):
        rows = _shadow_rows(temp_db, d0, variant)
        assert set(rows) == set(CORE)
        assert rows["QLD"]["mv"] == pytest.approx(20_000)     # 20% of 100k
        assert rows["QLD"]["w"] == pytest.approx(20.0)
    first = _shadow_rows(temp_db, d0, "B0_hold")
    step_shadow(d0)                                            # 재실행 멱등
    assert _shadow_rows(temp_db, d0, "B0_hold") == first


# ── ③ 현금흐름 미러 (5영업일 지연 + TLH 왕복 상쇄) ───────────────────

def test_flow_mirror_inflow(temp_db):
    d0, today = _bd(10), _bd(0)
    _seed_day(temp_db, d0, {tk: 100.0 for tk in CORE})
    step_shadow(d0)
    _trade(temp_db, _bd(6), "SGOV", "BUY", 12, 100.0)          # 신규 적립 $1,200
    _seed_day(temp_db, today, {tk: 100.0 for tk in CORE})
    out = step_shadow(today)
    assert out["flows"]["B0_hold"] == pytest.approx(1200.0)
    rows = _shadow_rows(temp_db, today, "B0_hold")
    total = sum(r["mv"] for r in rows.values())
    assert total == pytest.approx(101_200)                     # 100k + 유입
    assert rows["QLD"]["mv"] == pytest.approx(20_000 + 1200 * 0.2)  # 목표비중 배분


def test_flow_mirror_tlh_wash(temp_db):
    """TLH 왕복(SELL 후 재매수)이 지연 창 안에서 상쇄 → 미러 0."""
    d0, today = _bd(10), _bd(0)
    _seed_day(temp_db, d0, {tk: 100.0 for tk in CORE})
    step_shadow(d0)
    _trade(temp_db, _bd(7), "AVUV", "SELL", 10, 100.0)
    _trade(temp_db, _bd(6), "AVUV", "BUY", 10, 100.0)
    _seed_day(temp_db, today, {tk: 100.0 for tk in CORE})
    out = step_shadow(today)
    assert out["flows"].get("B0_hold", 0.0) == pytest.approx(0.0)


def test_flow_before_baseline_excluded(temp_db):
    """D0 이전(기준선 포함) 거래는 미러 대상 아님 — forward-only."""
    _trade(temp_db, _bd(20), "SGOV", "BUY", 100, 100.0)        # 과거 적립
    d0, today = _bd(10), _bd(0)
    _seed_day(temp_db, d0, {tk: 100.0 for tk in CORE})
    step_shadow(d0)
    _seed_day(temp_db, today, {tk: 100.0 for tk in CORE})
    out = step_shadow(today)
    assert out["flows"].get("B0_hold", 0.0) == pytest.approx(0.0)


# ── ④ stale 이월 + fail-closed 차단 ─────────────────────────────────

def test_stale_carry_then_block(temp_db):
    prices_full = {tk: 100.0 for tk in CORE}
    prices_no_cta = {tk: 100.0 for tk in CORE if tk != "CTA"}
    _seed_day(temp_db, _bd(3), prices_full)
    step_shadow(_bd(3))
    _seed_day(temp_db, _bd(2), prices_no_cta)
    out1 = step_shadow(_bd(2))                                 # 이월 1일째
    assert out1["published"] == 2
    assert _shadow_rows(temp_db, _bd(2), "B0_hold")["CTA"]["stale"] == 1
    _seed_day(temp_db, _bd(1), prices_no_cta)
    out2 = step_shadow(_bd(1))                                 # 이월 2일째 (한도)
    assert out2["published"] == 2
    _seed_day(temp_db, _bd(0), prices_no_cta)
    out3 = step_shadow(_bd(0))                                 # 3일째 → 차단
    assert out3["published"] == 0
    assert len(out3["blocked"]) == 2
    assert _shadow_rows(temp_db, _bd(0), "B0_hold") == {}


# ── ⑤ B1 밴드 복귀 vs B0 무개입 ─────────────────────────────────────

def test_b1_band_rebalance_b0_holds(temp_db):
    d0, today = _bd(3), _bd(0)
    _seed_day(temp_db, d0, {tk: 100.0 for tk in CORE})
    step_shadow(d0)
    prices = {tk: 100.0 for tk in CORE}
    prices["QLD"] = 300.0                                      # QLD 3배 폭등
    _seed_day(temp_db, today, prices)
    step_shadow(today)
    b0 = _shadow_rows(temp_db, today, "B0_hold")
    b1 = _shadow_rows(temp_db, today, "B1_band")
    assert b0["QLD"]["w"] > 40.0                               # 방임 (max 40 초과)
    assert b1["QLD"]["w"] == pytest.approx(20.0, abs=0.01)     # 목표 복귀
    assert sum(r["mv"] for r in b0.values()) == pytest.approx(
        sum(r["mv"] for r in b1.values()))                     # 총액 동일 (매매만)


# ── ⑥ 에피소드 로직 ─────────────────────────────────────────────────

def test_attribution_episode(temp_db):
    assert upsert_rule_attribution("2026-06-01", "QLD_CUTLOSS_1", "SELL",
                                   "QLD", -10.0) == "new"
    assert upsert_rule_attribution("2026-06-02", "QLD_CUTLOSS_1", "SELL",
                                   "QLD", -10.0) == "continued"
    assert upsert_rule_attribution("2026-06-03", "QLD_CUTLOSS_1", "SELL",
                                   "QLD", -10.0) == "continued"
    # 20일 무발동 후 재격발 → 새 에피소드
    assert upsert_rule_attribution("2026-06-23", "QLD_CUTLOSS_1", "SELL",
                                   "QLD", -10.0) == "new"
    con = get_connection()
    try:
        n, last = con.execute(
            "SELECT COUNT(*), MAX(last_seen_date) FROM rule_attribution "
            "WHERE rule_id='QLD_CUTLOSS_1'").fetchone()
    finally:
        con.close()
    assert n == 2 and last == "2026-06-23"


def test_record_attributions_delta(temp_db):
    items = [
        {"action": "SELL", "ticker": "QLD", "rule_id": "QLD_CUTLOSS_1",
         "target_pct": 30.0, "current_pct": 38.5},
        {"action": "WATCH", "ticker": "적립", "rule_id": "SKEW_BRAKE"},
        {"action": "HOLD", "ticker": "ALL", "reason": "유지"},   # rule_id 없음
    ]
    out = record_attributions("2026-07-01", items)
    assert out["new"] == 2 and out["skipped"] == 1
    con = get_connection()
    try:
        d = con.execute("SELECT delta_weight_pct FROM rule_attribution "
                        "WHERE rule_id='QLD_CUTLOSS_1'").fetchone()[0]
        w = con.execute("SELECT delta_weight_pct FROM rule_attribution "
                        "WHERE rule_id='SKEW_BRAKE'").fetchone()[0]
    finally:
        con.close()
    assert d == pytest.approx(-8.5)
    assert w is None                                           # WATCH — 횟수만


# ── ⑦ 귀속 수식 핀 + no-lookahead ───────────────────────────────────

def _etf_price(db, ticker, d_iso, price):
    with db.conn() as c:
        c.execute("INSERT OR REPLACE INTO portfolio_etf (date,ticker,price) "
                  "VALUES (?,?,?)", (d_iso, ticker, price))


def test_maturation_pnl_pin(temp_db):
    """Δw=-5%p, QLD -10% vs SGOV +0.4% → 컷로스가 +0.52%p 번 것."""
    fired = "2026-01-05"
    due30 = _bd_offset_forward(fired, 30)
    _etf_price(temp_db, "QLD", fired, 100.0)
    _etf_price(temp_db, "QLD", due30, 90.0)
    _etf_price(temp_db, "SGOV", fired, 100.0)
    _etf_price(temp_db, "SGOV", due30, 100.4)
    upsert_rule_attribution(fired, "QLD_CUTLOSS_1", "SELL", "QLD", -5.0)
    out = mature_attributions(_bd(0))
    assert out["measured_30"] == 1
    con = get_connection()
    try:
        pnl = con.execute("SELECT pnl_30d_pctp FROM rule_attribution "
                          "WHERE rule_id='QLD_CUTLOSS_1'").fetchone()[0]
    finally:
        con.close()
    assert pnl == pytest.approx(-5.0 * (-0.10 - 0.004), abs=1e-6)   # +0.52


def _bd_offset_forward(d_iso: str, n_bd: int) -> str:
    from datetime import timedelta
    d = date.fromisoformat(d_iso)
    while n_bd > 0:
        d += timedelta(days=1)
        if d.weekday() < 5:
            n_bd -= 1
    return d.isoformat()


def test_no_lookahead_price_asof(temp_db):
    """미래 날짜 가격 행은 asof 조회에 절대 안 잡힘."""
    _etf_price(temp_db, "QLD", _bd(1), 100.0)
    _etf_price(temp_db, "QLD", "2099-01-01", 999.0)
    con = get_connection()
    try:
        assert _etf_price_asof(con, "QLD", _bd(0)) == 100.0
    finally:
        con.close()


def test_watch_unpriceable_closure(temp_db):
    """Δw 없는 WATCH 는 90일 지평 도달 시 unpriceable 종결 (횟수 보존)."""
    upsert_rule_attribution("2026-01-05", "SKEW_BRAKE", "WATCH", "적립", None)
    out = mature_attributions(_bd(0))
    assert out["unpriceable"] == 1
    con = get_connection()
    try:
        st = con.execute("SELECT status FROM rule_attribution "
                         "WHERE rule_id='SKEW_BRAKE'").fetchone()[0]
    finally:
        con.close()
    assert st == "unpriceable"


# ── ⑧ 23-④ 노출 집계 — 곡선 로더 + 룰 P&L 요약 ─────────────────────

def test_load_shadow_curves_flow_adjusted(temp_db):
    """유입 $1,200 이 수익률로 왜곡되지 않음 — flow 조정 후 r=0."""
    d0, d1 = _bd(1), _bd(0)
    with temp_db.conn() as c:
        for tk in CORE:
            c.execute("""INSERT INTO shadow_portfolio_state
                         (date,variant,ticker,shares,price,market_value_usd,
                          weight_pct) VALUES (?,?,?,?,?,?,?)""",
                      (d0, "B0_hold", tk, 1, 100, 12_500, 12.5))
            c.execute("""INSERT INTO shadow_portfolio_state
                         (date,variant,ticker,shares,price,market_value_usd,
                          weight_pct) VALUES (?,?,?,?,?,?,?)""",
                      (d1, "B0_hold", tk, 1, 100, 12_650, 12.5))
        c.execute("INSERT INTO shadow_cashflow_log VALUES (?,?,?,?)",
                  (d1, "B0_hold", 1200.0, "{}"))
    from analyzers.shadow_portfolio import load_shadow_curves
    curves = load_shadow_curves()
    # V0=100k, V1=101.2k, flow 1.2k → r = (101200-1200)/100000 - 1 = 0
    assert curves.loc[d1, "B0_hold"] == pytest.approx(0.0, abs=1e-9)


def test_rule_pnl_summary_gating(temp_db):
    """룰 P&L 요약 — 집계 + 표본 부족(n<5) 게이트."""
    from analyzers.shadow_portfolio import compute_rule_pnl_summary
    assert compute_rule_pnl_summary()["available"] is False
    with temp_db.conn() as c:
        for i, (p30, p90) in enumerate([(0.5, 0.8), (-0.2, -0.1)]):
            c.execute(
                """INSERT INTO rule_attribution
                   (fired_date, rule_id, action, ticker, delta_weight_pct,
                    pnl_30d_pctp, pnl_90d_pctp, status)
                   VALUES (?,?,?,?,?,?,?, 'measured_90')""",
                (f"2026-0{i+1}-05", "QLD_CUTLOSS_1", "SELL", "QLD",
                 -10.0, p30, p90))
        c.execute("""INSERT INTO rule_attribution
                     (fired_date, rule_id, action, ticker, status)
                     VALUES ('2026-03-05', 'SKEW_BRAKE', 'WATCH', '적립',
                             'unpriceable')""")
    out = compute_rule_pnl_summary()
    assert out["available"] and len(out["rules"]) == 2
    cut = next(r for r in out["rules"] if r["rule_id"] == "QLD_CUTLOSS_1")
    assert cut["episodes"] == 2 and cut["measured"] == 2
    assert cut["sum_pnl_30"] == pytest.approx(0.3)
    assert cut["sum_pnl_90"] == pytest.approx(0.7)
    assert cut["sample_ok"] is False                    # n=2 < 5 → 표본 부족
    brake = next(r for r in out["rules"] if r["rule_id"] == "SKEW_BRAKE")
    assert brake["unpriceable"] == 1 and brake["measured"] == 0
    # 기간 필터 (분기 문서 경로)
    q1 = compute_rule_pnl_summary("2026-01-01", "2026-01-31")
    assert q1["n"] == 1

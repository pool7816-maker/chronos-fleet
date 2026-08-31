# ══════════════════════════════════════════════════════════════════════
# tests/test_tax_estimator.py — T1 세금 추정 엔진(로트·매도조각·epoch)
#
# 조언 핵심 회귀: 부분 over_sell 분할 / 매수누락 미도달=known / 일부소비 부분unknown /
# 매도누락 미래무오염 / 오염 후 체크포인트 clean / 체크포인트 없으면 partial 유지 /
# 동일날 정렬 결정성 / 소수점 vs material / 다른 종목 무영향(연도간 비전파).
# (순수 함수 — DB 무관)
# ══════════════════════════════════════════════════════════════════════

import sqlite3

from analyzers.tax_estimator import (
    build_tax_estimate, preview_hypothetical_sale,
    STATUS_COMPLETE, STATUS_PARTIAL, STATUS_UNAVAILABLE,
)


def _t(i, d, act, tk, qty, amt=None, gid=None, leg=None):
    return {"id": i, "date": d, "action": act, "ticker": tk,
            "quantity": qty, "amount_krw": amt, "trade_group_id": gid, "leg_type": leg}


def test_hypothetical_sale_preview_is_read_only_and_fifo_based():
    con = sqlite3.connect(":memory:")
    con.execute(
        "CREATE TABLE trades (date TEXT, action TEXT, ticker TEXT, quantity REAL, "
        "price REAL, amount_krw REAL, trade_group_id TEXT, leg_type TEXT)")
    con.execute(
        "CREATE TABLE position_checkpoint (ticker TEXT, as_of_date TEXT, "
        "quantity REAL, cost_krw REAL, cost_usd REAL)")
    con.execute(
        "INSERT INTO trades VALUES (?,?,?,?,?,?,?,?)",
        ("2026-01-05", "BUY", "QLD", 10, 100, 1_300_000, "g1", "ASSET"),
    )
    before_count = con.execute("SELECT COUNT(*) FROM trades").fetchone()[0]
    preview = preview_hypothetical_sale(
        ticker="QLD", quantity=2, price_usd=150, fx_rate=1300,
        trade_date="2026-08-11", con=con)
    after_count = con.execute("SELECT COUNT(*) FROM trades").fetchone()[0]
    assert before_count == after_count == 1
    assert preview["status"] == "COMPLETE"
    assert preview["annual_estimate_after_status"] == STATUS_COMPLETE
    assert preview["realized_gain_usd"] == 100.0
    assert preview["realized_gain_krw"] == 130_000
    assert preview["estimated_incremental_tax_krw"] == 0


# ── 깨끗한 경우 → COMPLETE + 확실분 정확 ────────────────────────
def test_clean_complete():
    tr = [_t(1, "2026-01-05", "BUY", "QLD", 10, 1_000_000),
          _t(2, "2026-02-05", "SELL", "QLD", 5, 550_000)]   # 5주 @110k, 원가 @100k
    e = build_tax_estimate(2026, tr)
    assert e.status == STATUS_COMPLETE
    assert abs(e.known_gain_krw - 50_000) < 1      # 5×(110k-100k)=50,000
    assert e.affected_tickers == ()


# ── 부분 over_sell: matched known + unmatched unresolved ────────
def test_partial_oversell_splits():
    tr = [_t(1, "2026-01-05", "BUY", "AAA", 8, 800_000),     # @100k
          _t(2, "2026-02-05", "SELL", "AAA", 10, 1_100_000)]  # @110k, 2주 초과
    e = build_tax_estimate(2026, tr)
    assert e.status == STATUS_PARTIAL
    # 확실분 = 8×(110k-100k)=80,000. 미해결 매도대금 = 2×110k=220,000
    assert abs(e.known_gain_krw - 80_000) < 1
    assert abs(e.unresolved_proceeds_krw - 220_000) < 1
    assert "AAA" in e.affected_tickers


# ── 매수금액 누락 로트가 FIFO에 아직 도달 안 함 → 8주 known ──────
def test_missing_buy_amount_not_yet_reached():
    tr = [_t(1, "2026-01-01", "BUY", "QLD", 10, 1_000_000),   # EXACT
          _t(2, "2026-01-02", "BUY", "QLD", 5, None),          # 금액 누락(UNKNOWN)
          _t(3, "2026-03-01", "SELL", "QLD", 8, 880_000)]       # 8주 → 전부 1번 로트
    e = build_tax_estimate(2026, tr)
    assert e.status == STATUS_COMPLETE          # 누락 로트 미소비 → 영향 없음
    assert abs(e.known_gain_krw - 80_000) < 1   # 8×(110k-100k)


# ── 매수금액 누락 로트 일부 소비 → 그 조각만 unresolved ──────────
def test_missing_buy_amount_partially_consumed():
    tr = [_t(1, "2026-01-01", "BUY", "QLD", 10, 1_000_000),
          _t(2, "2026-01-02", "BUY", "QLD", 5, None),          # UNKNOWN 원가
          _t(3, "2026-03-01", "SELL", "QLD", 12, 1_320_000)]    # 10 known + 2 unknown
    e = build_tax_estimate(2026, tr)
    assert e.status == STATUS_PARTIAL
    assert abs(e.known_gain_krw - 100_000) < 1   # 10×(110k-100k)
    assert abs(e.unresolved_proceeds_krw - 220_000) < 1  # 2×110k


# ── 매도금액 누락은 미래 FIFO 오염시키지 않음 ───────────────────
def test_missing_sell_amount_no_future_corruption():
    tr = [_t(1, "2026-01-01", "BUY", "QLD", 10, 1_000_000),
          _t(2, "2026-02-01", "SELL", "QLD", 3, None),          # 매도대금 누락
          _t(3, "2026-03-01", "BUY", "QLD", 5, 600_000),
          _t(4, "2026-04-01", "SELL", "QLD", 5, 700_000)]        # 정상 — 오염 X
    e = build_tax_estimate(2026, tr)
    # 4번 매도는 정상 계산되어야(미래 무오염). affected 엔 2번(매도금액 누락)만.
    assert "QLD" in e.affected_tickers           # 2번 때문에 partial
    assert e.known_gain_krw > 0                   # 4번 매도분 known 계산됨


# ── 오염 후 체크포인트 없으면 partial 유지(carry-forward) ───────
def test_corruption_persists_without_checkpoint():
    tr = [_t(1, "2024-05-01", "BUY", "TQQQ", 5, 500_000),
          _t(2, "2024-06-01", "SELL", "TQQQ", 9, 990_000),      # 4주 초과(material)
          _t(3, "2026-01-01", "BUY", "TQQQ", 10, 1_500_000),
          _t(4, "2026-02-01", "SELL", "TQQQ", 8, 1_280_000)]     # 오염 carry → 불확실
    e = build_tax_estimate(2026, tr)
    assert e.status == STATUS_PARTIAL
    assert "TQQQ" in e.affected_tickers


# ── 오염 후 zero 체크포인트 → 이후 clean ────────────────────────
def test_zero_checkpoint_clears_corruption():
    tr = [_t(1, "2024-05-01", "BUY", "TQQQ", 5, 500_000),
          _t(2, "2024-06-01", "SELL", "TQQQ", 9, 990_000),      # over_sell
          _t(3, "2026-01-01", "BUY", "TQQQ", 10, 1_500_000),
          _t(4, "2026-02-01", "SELL", "TQQQ", 8, 1_280_000)]
    cps = {"TQQQ": [{"as_of_date": "2025-01-01", "quantity": 0, "cost_krw": None}]}
    e = build_tax_estimate(2026, tr, checkpoints=cps)
    assert e.status == STATUS_COMPLETE           # 체크포인트로 오염 종료
    assert abs(e.known_gain_krw - (8 * 160_000 - 8 * 150_000)) < 1   # @160k vs 원가@150k


# ── 미세 소수점 잔량은 ROUNDING_GAP(무시) ───────────────────────
def test_tiny_oversell_is_rounding_gap():
    tr = [_t(1, "2026-01-01", "BUY", "QLD", 10, 1_000_000),
          _t(2, "2026-02-01", "SELL", "QLD", 10.0000001, 1_100_000)]  # 0.0000001 초과
    e = build_tax_estimate(2026, tr)
    assert e.status == STATUS_COMPLETE           # 잔량 무시
    assert e.affected_tickers == ()


# ── 다른 종목·연도 비전파: 2024 A 오류가 2026 B 안 가림 ─────────
def test_other_ticker_unaffected():
    tr = [_t(1, "2024-05-01", "BUY", "TQQQ", 5, 500_000),
          _t(2, "2024-06-01", "SELL", "TQQQ", 9, 990_000),      # TQQQ 오염
          _t(3, "2026-01-01", "BUY", "SPY", 10, 5_000_000),
          _t(4, "2026-02-01", "SELL", "SPY", 5, 2_600_000)]      # SPY 깨끗
    e = build_tax_estimate(2026, tr)
    assert e.status == STATUS_COMPLETE           # 2026 SPY 만 → 깨끗
    assert "TQQQ" not in e.affected_tickers
    assert abs(e.known_gain_krw - 100_000) < 1   # 5×(520k-500k)


# ── 정렬 결정성: 같은 날 id 순서 고정 ───────────────────────────
def test_deterministic_same_day_order():
    a = [_t(2, "2026-01-01", "SELL", "QLD", 5, 550_000),
         _t(1, "2026-01-01", "BUY", "QLD", 10, 1_000_000)]
    b = list(reversed(a))
    assert build_tax_estimate(2026, a).known_gain_krw == build_tax_estimate(2026, b).known_gain_krw


def test_split_checkpoint_without_krw_cost_never_invents_negative_gain():
    """CRWD 사례: 분할 후 USD 평단은 알지만 원화 총취득원가는 아직 없다."""
    tr = [{
        "id": 10, "date": "2026-07-16", "action": "SELL", "ticker": "CRWD",
        "quantity": 1.0, "price": 208.94, "amount_krw": 310_902.72,
        "trade_group_id": None, "leg_type": None,
    }]
    cps = {"CRWD": [{
        "as_of_date": "2026-07-08", "quantity": 4.0,
        "cost_usd": 109.6975, "cost_krw": None,
    }]}
    e = build_tax_estimate(2026, tr, checkpoints=cps)
    assert e.status == STATUS_PARTIAL
    assert e.known_gain_krw == 0.0
    assert len(e.sale_details) == 1
    sale = e.sale_details[0]
    assert sale.realized_krw is None
    assert sale.status == "KRW_COST_REQUIRED"
    assert abs(sale.realized_usd - 99.2425) < 1e-6
    assert not any(issue.reason == "OVER_SELL" for issue in e.issues)

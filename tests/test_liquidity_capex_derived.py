# ══════════════════════════════════════════════════════════════════════
# tests/test_liquidity_capex_derived.py — Phase L1 유동성·capex derived (순수 함수)
#
# M2 임펄스(연율/YoY) + 분기 capex YoY(4분기 lag) 계산 계약. 외부 API 무관.
# 정보성 지표 — 격발 미연결(수집/derived 단계만 검증).
# ══════════════════════════════════════════════════════════════════════

from collectors.fred import annualized_change, yoy_series


# ── annualized_change: 연율화 변화율 + 갭/분모 가드 ──────────────
def test_m2_6m_annualized():
    # 6개월 +3%(100→103) → 연율 (1.03^2 − 1) = 6.09%
    m2 = [("2026-06-01", 103.0), ("2026-05-01", 102.5), ("2026-04-01", 102.0),
          ("2026-03-01", 101.5), ("2026-02-01", 101.0), ("2026-01-01", 100.5),
          ("2025-12-01", 100.0)]
    assert annualized_change(m2, periods=6, gap_range=(150, 210), ppy=2) == 6.09


def test_capex_qoq_annualized():
    # 1분기 110→112(+1.82%) → 연율 (1.0182^4 − 1) ≈ 7.47%
    cx = [("2026-04-01", 112.0), ("2026-01-01", 110.0), ("2025-10-01", 108.0)]
    assert annualized_change(cx, periods=1, gap_range=(80, 100), ppy=4) == 7.47


def test_annualized_change_gap_guard():
    # 1개월 차인데 6개월(150~210일) 요구 → 결측갭으로 차단(None)
    bad = [("2026-06-01", 103.0), ("2026-05-01", 100.0)]
    assert annualized_change(bad, periods=1, gap_range=(150, 210), ppy=2) is None


def test_annualized_change_nonpositive_guard():
    zero = [("2026-06-01", 103.0), ("2025-12-01", 0.0)]
    neg = [("2026-06-01", -1.0), ("2025-12-01", 100.0)]
    assert annualized_change(zero, periods=1, gap_range=(150, 210), ppy=2) is None
    assert annualized_change(neg, periods=1, gap_range=(150, 210), ppy=2) is None


def test_annualized_change_insufficient_length():
    assert annualized_change([("2026-06-01", 100.0)], periods=6,
                             gap_range=(150, 210), ppy=2) is None


# ── 분기 capex YoY: yoy_series(months=4) — 4분기≈365일 갭 검증 통과 ──
def test_capex_yoy_quarterly():
    # 분기 시계열(최신순). 2026-04 vs 2025-04 = 112/104 − 1 = +7.69%
    cx = [("2026-04-01", 112.0), ("2026-01-01", 110.0), ("2025-10-01", 108.0),
          ("2025-07-01", 106.0), ("2025-04-01", 104.0), ("2025-01-01", 103.0)]
    out = yoy_series(cx, months=4)
    assert out and out[0] == ("2026-04-01", 7.69)


def test_capex_yoy_rejects_bad_gap():
    # 분기인데 months=12 요구 → 12분기 차(≈1095일)는 330~400 밖 → 빈 결과
    cx = [(f"20{y:02d}-{m:02d}-01", 100.0 + i)
          for i, (y, m) in enumerate(
              [(26, 4), (26, 1), (25, 10), (25, 7), (25, 4), (25, 1),
               (24, 10), (24, 7), (24, 4), (24, 1), (23, 10), (23, 7), (23, 4)])]
    assert yoy_series(cx, months=12) == []


# ── M2 임펄스 산식(현 YoY − 3M 전 YoY) — 평활 가속/감속 ──────────
def test_monthly_change_pct_month_anchored():
    # 현재월 중복 append off-by-one 차단 — 월-앵커로 정확한 N개월 전 월말 비교
    import sqlite3
    from datetime import date
    from collect_all import _monthly_change_pct
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE market_indicators(date TEXT, keyword TEXT, value REAL)")
    for d, v in [("2025-12-31", 0.44), ("2026-03-31", 0.50), ("2026-06-26", 0.84)]:
        c.execute("INSERT INTO market_indicators VALUES(?,?,?)", (d, "K", v))
    ref = date(2026, 6, 26)
    assert _monthly_change_pct(c, "K", 0.84, 3, _today=ref) == round((0.84 / 0.50 - 1) * 100, 2)
    assert _monthly_change_pct(c, "K", 0.84, 6, _today=ref) == round((0.84 / 0.44 - 1) * 100, 2)
    assert _monthly_change_pct(c, "K", 0.84, 99, _today=ref) is None   # 결측월
    assert _monthly_change_pct(c, "K", 0.0, 3, _today=ref) is None     # 0 현재값


def test_m2_impulse_arithmetic():
    # collect_all 인라인 산식 재현: yoy 최신순에서 [0]−[3]
    yoy = [("2026-06", 5.0), ("2026-05", 4.6), ("2026-04", 4.3), ("2026-03", 4.0)]
    impulse = round(yoy[0][1] - yoy[3][1], 2)
    assert impulse == 1.0      # 가속(+) — 3개월간 YoY 5.0−4.0

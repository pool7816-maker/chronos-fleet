# ══════════════════════════════════════════════════════════════════════
# tests/test_regime_layer0.py — Phase 14-④
# Annex D 4단계 신호등(순수) + 빌딩블록(_count_settled_days / _calc_mdd_52w)
# ══════════════════════════════════════════════════════════════════════

from analyzers import regime


# ── Annex D 4단계 (순수 함수) ───────────────────────────────────────────

def test_annex_d_green():
    out = regime._judge_annex_d_4tier(layer0_active=0, layer1_active=0, layer1_score=0)
    assert out["tier"] == "Green"


def test_annex_d_amber():
    """L0 활성 + L1 점수 0 → Amber (조기경보, 매도 X)."""
    out = regime._judge_annex_d_4tier(layer0_active=1, layer1_active=0, layer1_score=0)
    assert out["tier"] == "Amber"


def test_annex_d_orange():
    """L0 활성 + L1 점수 1 → Orange."""
    out = regime._judge_annex_d_4tier(layer0_active=1, layer1_active=1, layer1_score=1)
    assert out["tier"] == "Orange"


def test_annex_d_red_by_score():
    """L1 점수 ≥ 2 → Red (전시)."""
    out = regime._judge_annex_d_4tier(layer0_active=0, layer1_active=1, layer1_score=2)
    assert out["tier"] == "Red"


def test_annex_d_red_by_price_breach():
    """가격층(Layer 2) 붕괴 → Red."""
    out = regime._judge_annex_d_4tier(0, 0, 0, price_layer_breached=True)
    assert out["tier"] == "Red"


def test_annex_d_score1_without_layer0_is_green():
    """L1 점수 1 이지만 L0 비활성 → Orange/Amber 아님 → Green."""
    out = regime._judge_annex_d_4tier(layer0_active=0, layer1_active=0, layer1_score=1)
    assert out["tier"] == "Green"


# ── 빌딩블록 ────────────────────────────────────────────────────────────

def test_count_settled_days_consecutive(temp_db):
    """최신부터 연속으로 조건 만족하는 일수만 카운트."""
    temp_db.add_series("VIX", [10, 10, 10, 5, 10])  # 최신 3개만 연속 >=10
    n = regime._count_settled_days("VIX", lambda v: v >= 10, max_days=10)
    assert n == 3


def test_count_settled_days_breaks_immediately(temp_db):
    temp_db.add_series("VIX", [4, 10, 10])  # 최신값이 조건 불만족
    assert regime._count_settled_days("VIX", lambda v: v >= 10) == 0


def test_layer0_vix_term_excludes_weekend_rows(temp_db):
    """v2026.06.12: VIX 텀스트럭처 '5거래일 연속' — 주말 행은 카운트 제외.

    금~일 3행 역전(<1.00) 시딩 → 영업일 1일이므로 미격발이어야 한다.
    """
    from datetime import date, timedelta
    d = date.today()
    while d.weekday() != 6:          # 가장 최근 일요일
        d -= timedelta(days=1)
    for off in (0, 1, 2):            # 일·토·금
        temp_db.add_indicator("VIX_TERM_RATIO", 0.95,
                               (d - timedelta(days=off)).isoformat())
    out = regime._judge_layer0_vix_term()
    assert out["days_inv"] == 1, out
    assert out["triggered"] == 0


def test_calc_mdd_52w(temp_db):
    """52주 고점 대비 현재 낙폭."""
    temp_db.add_etf_prices("SPY", [100, 120, 90])  # peak 120, 현재 90
    assert regime._calc_mdd_52w("SPY") == round((90 - 120) / 120, 4)  # -0.25


def test_calc_mdd_52w_insufficient(temp_db):
    temp_db.add_etf_prices("SPY", [100])  # 1개뿐
    assert regime._calc_mdd_52w("SPY") is None

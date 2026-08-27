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
    """L1 1점·L0 비활성은 Green 밴드와 별도 단일확인 관찰을 유지한다."""
    out = regime._judge_annex_d_4tier(layer0_active=0, layer1_active=0, layer1_score=1)
    assert out["tier"] == "Green"
    assert out["single_confirmation_watch"]["active"] is True
    assert out["single_confirmation_watch"]["changes_market_state"] is False
    assert out["single_confirmation_watch"]["forces_trade"] is False


def test_annex_d_all_binary_l0_l1_and_price_combinations_are_deterministic():
    for l0 in (0, 1):
        for score in range(5):
            for price_breach in (False, True):
                out = regime._judge_annex_d_4tier(
                    l0, int(score >= 2), score,
                    price_layer_breached=price_breach,
                )
                expected = (
                    "Red" if score >= 2 or price_breach
                    else "Orange" if l0 and score == 1
                    else "Amber" if l0 and score == 0
                    else "Green"
                )
                assert out["tier"] == expected
                assert out["single_confirmation_watch"]["active"] is bool(
                    not price_breach and not l0 and score == 1
                )


# ── 빌딩블록 ────────────────────────────────────────────────────────────

def test_count_settled_days_consecutive(temp_db):
    """최신부터 연속으로 조건 만족하는 일수만 카운트."""
    temp_db.add_series("VIX", [10, 10, 10, 5, 10])  # 최신 3개만 연속 >=10
    n = regime._count_settled_days("VIX", lambda v: v >= 10, max_days=10)
    assert n == 3


def test_count_settled_days_breaks_immediately(temp_db):
    temp_db.add_series("VIX", [4, 10, 10])  # 최신값이 조건 불만족
    assert regime._count_settled_days("VIX", lambda v: v >= 10) == 0


# ── Phase 18-④ 선행 ①: 주간 샘플링 (_get_weekly_history) ────────────────

def _seed_weekly(temp_db, keyword, values_oldest_first, end_offset_days=0):
    """주간 시계열 시딩 — 7일 간격, values[-1]이 최신."""
    from datetime import date, timedelta
    n = len(values_oldest_first)
    base = date.today() - timedelta(days=end_offset_days)
    for i, v in enumerate(values_oldest_first):
        d = base - timedelta(weeks=(n - 1 - i))
        temp_db.add_indicator(keyword, v, d.isoformat())


def test_weekly_history_dedupes_daily_rows(temp_db):
    """같은 ISO 주의 일간 복제 행 → 주당 1점 (마지막 값)."""
    from datetime import date, timedelta
    d = date.today()
    while d.weekday() != 4:          # 가장 최근 금요일
        d -= timedelta(days=1)
    # 한 주(월~금) 일간 5행 + 그 전 주 1행
    for off, v in [(0, 105), (1, 104), (2, 103), (3, 102), (4, 101)]:
        temp_db.add_indicator("ICSA", v, (d - timedelta(days=off)).isoformat())
    temp_db.add_indicator("ICSA", 90, (d - timedelta(days=7)).isoformat())
    hist = regime._get_weekly_history("ICSA", weeks=10)
    assert len(hist) == 2
    assert hist[-1][1] == 105        # 최신 주 = 금요일(마지막) 값
    assert hist[0][1] == 90


def test_layer0_icsa_weekly_trigger(temp_db):
    """52주 최저 200K 대비 4주 MA 280K (+40%, ≥260K) → 격발."""
    _seed_weekly(temp_db, "ICSA", [200_000] * 48 + [280_000] * 4)
    out = regime._judge_layer0_icsa()
    assert out["triggered"] == 1, out
    assert out["value"] == 280_000


def test_layer0_icsa_no_trigger_low_abs(temp_db):
    """비율 +15% 충족해도 절대값 260K 미만 → 미격발."""
    _seed_weekly(temp_db, "ICSA", [180_000] * 48 + [220_000] * 4)
    out = regime._judge_layer0_icsa()
    assert out["triggered"] == 0, out


def test_layer0_nfci_weeks_not_inflated_by_daily(temp_db):
    """같은 주에 일간 복제 행이 7개 있어도 '1주'로 카운트 → 미격발."""
    from datetime import date, timedelta
    d = date.today()
    while d.weekday() != 4:
        d -= timedelta(days=1)
    for off in range(5):             # 같은 ISO 주 5행, 전부 > 0
        temp_db.add_indicator("NFCI_LEVERAGE", 0.10,
                               (d - timedelta(days=off)).isoformat())
    out = regime._judge_layer0_nfci()
    assert out["weeks_above"] == 1
    assert out["triggered"] == 0


def test_layer0_nfci_3weeks_trigger(temp_db):
    _seed_weekly(temp_db, "NFCI_LEVERAGE", [-0.1, 0.05, 0.08, 0.12])
    out = regime._judge_layer0_nfci()
    assert out["weeks_above"] == 3
    assert out["triggered"] == 1


def test_layer0_indeed_yoy_52weeks(temp_db):
    """1년 전(52주) 대비 -15% → 격발 (주간 인덱스 정합)."""
    _seed_weekly(temp_db, "INDEED_POSTINGS", [100.0] * 53 + [85.0])
    out = regime._judge_layer0_indeed()
    assert out["yoy_pct"] == -0.15, out
    assert out["triggered"] == 1


def test_layer0_indeed_insufficient_weeks(temp_db):
    """52주 이력 없으면 데이터 부족 (기존 일간 60행 ≈ 2.5개월 오판 방지)."""
    _seed_weekly(temp_db, "INDEED_POSTINGS", [100.0] * 20)
    out = regime._judge_layer0_indeed()
    assert out["triggered"] == 0
    assert "데이터 부족" in out["reason"]


# ── Layer 0 점수 불변식 (v2026.06.16: ICSA 회복 신호 폐기 — 백테 기각) ──────

def test_layer0_score_is_four_indicators_only(temp_db):
    """Layer 0 score 는 4지표(icsa/nfci/vix_term/indeed) triggered 합만 반영.
    폐기된 ICSA 회복 신호는 dict 에서도 제거됨(정보성 표시 혼동 제거)."""
    _seed_weekly(temp_db, "ICSA", [400_000] * 49 + [310_000] * 4)
    out = regime._judge_layer0_early_warning()
    assert "recovery" not in out          # 폐기 — 키 제거 확인
    assert out["score"] == sum(
        out[k]["triggered"] for k in ("icsa", "nfci", "vix_term", "indeed"))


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

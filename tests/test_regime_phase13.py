# ══════════════════════════════════════════════════════════════════════
# tests/test_regime_phase13.py — Phase 14-④
# Crisis Type / §4-2 SKEW / §4-3 VIX+MOVE / 골든 / 패닉 / 70-30 분산
# 외부 API 무관 (temp_db 시딩).
# ══════════════════════════════════════════════════════════════════════

from analyzers import regime


# ── _classify_crisis_type ──────────────────────────────────────────────

def test_crisis_type_none_when_shallow(temp_db):
    """QQQ MDD > -10% → 미격발 (None)."""
    assert regime._classify_crisis_type(-0.05)["type"] is None
    assert regime._classify_crisis_type(None)["type"] is None


def test_crisis_type1_systemic(temp_db):
    """SPY/IWM 둘 다 < -10% → Type1_Systemic."""
    temp_db.add_etf_prices("SPY", [100, 80])   # mdd -20%
    temp_db.add_etf_prices("IWM", [100, 85])   # mdd -15%
    out = regime._classify_crisis_type(-0.20)
    assert out["type"] == "Type1_Systemic", out


def test_crisis_type2_techsolo(temp_db):
    """QQQ<-15% + SPY 얕음(>-10%) + QQQ/SPY 30d < -3% → Type2_TechSolo."""
    temp_db.add_etf_prices("SPY", [100, 95])           # mdd -5% (얕음)
    temp_db.add_indicator("QQQ_SPY_30D_CHANGE", -5.0)  # /100 = -0.05 < -0.03
    out = regime._classify_crisis_type(-0.20)
    assert out["type"] == "Type2_TechSolo", out


def test_crisis_type3_mixed(temp_db):
    """Type1/Type2 둘 다 미충족 → Type3_Mixed."""
    temp_db.add_etf_prices("SPY", [100, 95])   # 얕음 → type1 실패
    temp_db.add_indicator("QQQ_SPY_30D_CHANGE", -1.0)  # -0.01 > -0.03 → type2 실패
    out = regime._classify_crisis_type(-0.12)  # > -0.15 → type2_qqq_mdd 실패
    assert out["type"] == "Type3_Mixed", out


def test_crisis_type1_with_iwm_from_market_indicators(temp_db):
    """v2026.06.13: IWM 이 portfolio_etf 에 없어도 market_indicators 폴백으로
    Type 1 판정 가능 (기존: IWM 항상 None → Type 1 구조적 불성립)."""
    temp_db.add_etf_prices("SPY", [100, 80])           # mdd -20%
    temp_db.add_series("IWM", [85, 90, 100])           # market_indicators 만 (-15%)
    out = regime._classify_crisis_type(-0.20)
    assert out["iwm_mdd"] is not None
    assert out["type"] == "Type1_Systemic", out


# ── §4-2 SKEW Divergence ───────────────────────────────────────────────

def test_skew_divergence_active(temp_db):
    """SKEW≥150(트리거, v2026.06.16 재보정) 3일 + VIX<20 3일 → 발동."""
    temp_db.add_series("SKEW", [153, 152, 151, 130])
    temp_db.add_series("VIX", [18, 19, 19, 30])
    out = regime._judge_skew_divergence(153, 18)
    assert out["active"] == 1, out
    assert out["skew_settled"] >= 3 and out["vix_settled"] >= 3


def test_skew_divergence_inactive_below_new_trigger(temp_db):
    """SKEW 144(중앙값 부근, 구 트리거 140 이상)는 새 트리거 150 미만 → 미발동.
    (구조적 상시 발동 회귀 해소 — §4-2 재보정 핵심)."""
    temp_db.add_series("SKEW", [144, 144, 144, 144])
    temp_db.add_series("VIX", [16, 16, 16, 16])
    assert regime._judge_skew_divergence(144, 16)["active"] == 0


def test_skew_divergence_inactive_high_vix(temp_db):
    """VIX 높으면 미발동."""
    temp_db.add_series("SKEW", [142, 141, 140])
    temp_db.add_series("VIX", [25, 26, 27])
    assert regime._judge_skew_divergence(142, 25)["active"] == 0


# ── §4-3 VIX + MOVE Joint ──────────────────────────────────────────────

def test_vix_move_joint_active(temp_db):
    """VIX>30 3일 + MOVE>115 3일 → 발동."""
    temp_db.add_series("VIX", [31, 32, 33, 20])
    temp_db.add_series("MOVE", [120, 118, 116, 100])
    out = regime._judge_vix_move_joint(31, 120)
    assert out["active"] == 1, out
    assert out["just_triggered"] is True


def test_vix_move_joint_inactive(temp_db):
    temp_db.add_series("VIX", [31, 32, 33])
    temp_db.add_series("MOVE", [110, 108, 105])   # < 115
    assert regime._judge_vix_move_joint(31, 110)["active"] == 0


def test_vix_move_joint_holds_until_release(temp_db):
    """v2026.06.12: 발동 후 VIX<30 으로 내려가도 조기해제 조건 미충족이면 유지."""
    temp_db.set_hysteresis("VIX_MOVE_JOINT", "ACTIVE", triggered_days_ago=10)
    temp_db.add_series("VIX", [27, 26, 28])       # 발동 조건(>30) 아님
    temp_db.add_series("MOVE", [112, 113, 114])   # 조기해제(<110) 아님
    out = regime._judge_vix_move_joint(27, 112)
    assert out["active"] == 1, out
    assert out["just_triggered"] is False
    assert out["days_active"] == 10
    assert "유지 중" in out["label"]


def test_vix_move_joint_early_release(temp_db):
    """조기 해제: VIX<25 AND MOVE<110 동시 충족."""
    temp_db.set_hysteresis("VIX_MOVE_JOINT", "ACTIVE", triggered_days_ago=10)
    temp_db.add_series("VIX", [24, 26, 28])
    temp_db.add_series("MOVE", [105, 112, 114])
    out = regime._judge_vix_move_joint(24, 105)
    assert out["active"] == 0, out
    assert "조기 해제" in (out["release_reason"] or "")


def test_vix_move_joint_auto_release_60d(temp_db):
    """60일 자동 만료: 발동 조건 해소 + 경과 60일 이상 → 해제."""
    temp_db.set_hysteresis("VIX_MOVE_JOINT", "ACTIVE", triggered_days_ago=61)
    temp_db.add_series("VIX", [27, 26, 28])       # 조기해제 아님
    temp_db.add_series("MOVE", [112, 113, 114])
    out = regime._judge_vix_move_joint(27, 112)
    assert out["active"] == 0, out
    assert "자동 만료" in (out["release_reason"] or "")


def test_vix_move_joint_rearm_when_still_settled(temp_db):
    """60일 경과해도 발동 조건이 여전히 3일 안착이면 유지(재무장)."""
    temp_db.set_hysteresis("VIX_MOVE_JOINT", "ACTIVE", triggered_days_ago=61)
    temp_db.add_series("VIX", [33, 32, 31])
    temp_db.add_series("MOVE", [120, 118, 117])
    assert regime._judge_vix_move_joint(33, 120)["active"] == 1


# ── 영업일 카운트 (v2026.06.12 주말 행 제외) ─────────────────────────────

def test_settled_days_excludes_weekend_rows(temp_db):
    """주말 행(금요일 값 복제)은 안착 일수에 포함되지 않는다."""
    from datetime import date, timedelta
    d = date.today()
    while d.weekday() != 6:          # 가장 최근 일요일
        d -= timedelta(days=1)
    # 금·토·일 3행 시딩 (달력일 3일 = 영업일 1일)
    for off in (0, 1, 2):
        temp_db.add_indicator("VIX", 20, (d - timedelta(days=off)).isoformat())
    assert regime._count_settled_days("VIX", lambda v: v < 26) == 1


def test_sma200_consec_excludes_weekend_rows(temp_db):
    """모래시계 SMA200 연속일 — 7달력일 연속 '붕괴' = 5영업일."""
    from datetime import date, timedelta
    today = date.today()
    with temp_db.conn() as c:
        for i in range(7):
            c.execute(
                "INSERT OR REPLACE INTO portfolio_etf(date,ticker,price,sma200_st) "
                "VALUES(?,?,?,?)",
                ((today - timedelta(days=i)).isoformat(), "QQQ", 100.0, "🔴 붕괴"),
            )
    assert regime._qqq_sma200_consec_below_days() == 5


# ── 패닉 해소 격발 ──────────────────────────────────────────────────────

def test_panic_release_normal(temp_db):
    """선행 패닉(과거 VIX 스파이크) + VIX<26 3일 안착 → 격발."""
    # 최신 3일 안착(25,24,23) + 과거 스파이크 30 (선행 패닉 존재)
    temp_db.add_series("VIX", [25, 24, 23, 30, 31])
    out = regime._judge_panic_release(25, -0.05)
    assert out["triggered"] == 1 and out["fast_track"] is False
    assert out["prior_panic"] is True


def test_panic_release_fast_track(temp_db):
    """MDD<-10%(선행패닉=현재낙폭) + VIX<26 → 안착 미달이어도 즉시격발."""
    temp_db.add_series("VIX", [25])   # 1일뿐 (settle 미달)
    out = regime._judge_panic_release(25, -0.15)
    assert out["triggered"] == 1 and out["fast_track"] is True


def test_panic_release_inactive(temp_db):
    """고VIX 지속 → 안착 안 됨 → 미격발."""
    temp_db.add_series("VIX", [27, 28, 29])
    assert regime._judge_panic_release(27, -0.05)["triggered"] == 0


def test_panic_release_no_prior_panic(temp_db):
    """v2026.06.10 핵심: 평시(선행 패닉 없음) → VIX 낮아도 미격발."""
    temp_db.add_series("VIX", [15, 15, 15, 15, 16])  # 스파이크 없음
    out = regime._judge_panic_release(15, -0.02)     # MDD 얕음
    assert out["triggered"] == 0
    assert out["prior_panic"] is False
    assert "패닉 없음" in out["label"]


# ── 골든 시그널 (순수: config 만) ────────────────────────────────────────

def test_golden_signal_triggered():
    out = regime._judge_golden_signal(24, -0.12, "Type1_Systemic")
    assert out["triggered"] == 1, out


def test_golden_signal_blocked_by_type():
    assert regime._judge_golden_signal(24, -0.12, "Type3_Mixed")["triggered"] == 0


def test_golden_signal_blocked_by_vix():
    assert regime._judge_golden_signal(27, -0.12, "Type1_Systemic")["triggered"] == 0


def test_golden_signal_none_input():
    assert regime._judge_golden_signal(None, -0.12, "Type1_Systemic")["triggered"] == 0


def test_golden_signal_blocked_by_boundary():
    """20-⓪ (v2026.06.13 확정): 경계 불안정 시 골든 차단 (본대 가속 금지)."""
    out = regime._judge_golden_signal(24, -0.12, "Type1_Systemic",
                                       boundary_alert=True)
    assert out["triggered"] == 0
    assert out["blocked_by_boundary"] is True


def test_skew_tightens_qld_cutloss_to_sma20_and_25pct(temp_db):
    with temp_db.conn() as c:
        c.execute(
            "INSERT OR REPLACE INTO portfolio_etf"
            "(date,ticker,price,sma20_st,sma60_st,sma120_st) VALUES(?,?,?,?,?,?)",
            ("2026-08-01", "QQQ", 100.0, "🔴 붕괴", "정상", "정상"),
        )
    normal = regime._judge_qld_cutloss(
        {"QLD": 40.0}, cutloss_mode="guarded", skew_tightened=False)
    tightened = regime._judge_qld_cutloss(
        {"QLD": 40.0}, cutloss_mode="guarded", skew_tightened=True)
    assert normal["status"] == "ok"
    assert tightened["status"] == "cutloss_1"
    assert tightened["tier1_target"] == 25.0
    assert "20일선" in tightened["label"]


# ── v2026.06.13 버그 헌팅: 주말 복제 행 윈도우 (TLT 1M / MA5) ───────────

def test_tlt_1m_excludes_weekend_rows(temp_db):
    """TLT 1M — 주말 행 섞여도 22'거래일' 전 가격과 비교."""
    from datetime import date, timedelta
    d, bd_vals = date.today(), [92.0] + [100.0] * 20 + [80.0]   # 22거래일
    i = 0
    with temp_db.conn() as c:
        cur = d
        while i < len(bd_vals):
            if cur.weekday() < 5:
                c.execute("INSERT OR REPLACE INTO market_indicators"
                          "(date,keyword,value) VALUES(?,?,?)",
                          (cur.isoformat(), "TLT", bd_vals[i]))
                i += 1
            else:
                # 주말 복제 행 (금요일 값) — 필터 없으면 윈도우를 밀어냄
                c.execute("INSERT OR REPLACE INTO market_indicators"
                          "(date,keyword,value) VALUES(?,?,?)",
                          (cur.isoformat(), "TLT", 92.0))
            cur -= timedelta(days=1)
    out = regime._get_tlt_1m()
    # 22거래일 전 = 80 → (92-80)/80 = +15% (주말 행 포함이면 100 기준 -8%)
    assert out == 15.0, out


def test_ma5_excludes_weekend_rows(temp_db):
    """PC_EQUITY MA5 — 금요일 값 3중 가중 제거."""
    from datetime import date, timedelta
    d = date.today()
    while d.weekday() != 6:          # 일요일
        d -= timedelta(days=1)
    rows = [(d, 1.0), (d - timedelta(days=1), 1.0),          # 일·토 (복제)
            (d - timedelta(days=2), 1.0),                     # 금
            (d - timedelta(days=3), 2.0),                     # 목
            (d - timedelta(days=4), 3.0)]                     # 수
    with temp_db.conn() as c:
        for dd, v in rows:
            c.execute("INSERT OR REPLACE INTO market_indicators"
                      "(date,keyword,value) VALUES(?,?,?)",
                      (dd.isoformat(), "PC_EQUITY", v))
    out = regime._get_ma5("PC_EQUITY")
    assert out == 2.0, out           # (1+2+3)/3 — 주말 포함이면 (1+1+1+2+3)/5=1.6


# ── §2-A 70/30 분산 (코어 8자산만, QQQ 제외) ────────────────────────────

def test_accumulation_split_rank1_rank2(temp_db):
    """ret_1m 1위 70% + 2위 30%."""
    temp_db.add_etf_ret1m({"QLD": 5.0, "RSSB": 3.0, "EDV": 1.0, "CTA": 0.5})
    out = regime._compute_accumulation_split(holdings={})
    assert out["available"] is True
    assert out["rank1"]["ticker"] == "QLD" and out["rank1"]["pct"] == 0.70
    assert out["rank2"]["ticker"] == "RSSB" and out["rank2"]["pct"] == 0.30


def test_accumulation_split_excludes_qqq(temp_db):
    """QQQ(weight=0)는 최고 수익률이어도 후보에서 제외돼야 한다."""
    temp_db.add_etf_ret1m({"QQQ": 99.0, "QLD": 5.0, "RSSB": 3.0})
    out = regime._compute_accumulation_split(holdings={})
    assert out["rank1"]["ticker"] != "QQQ"
    assert out["rank1"]["ticker"] == "QLD"


def test_accumulation_split_skips_max_reached(temp_db):
    """현 비중 >= Max 인 자산은 후보 제외 (QLD max=40)."""
    temp_db.add_etf_ret1m({"QLD": 5.0, "RSSB": 3.0, "EDV": 1.0})
    out = regime._compute_accumulation_split(holdings={"QLD": 40.0})
    assert out["rank1"]["ticker"] == "RSSB", out

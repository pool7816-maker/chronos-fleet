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


# ── §4-2 SKEW Divergence ───────────────────────────────────────────────

def test_skew_divergence_active(temp_db):
    """SKEW≥140 3일 + VIX<20 3일 → 발동."""
    temp_db.add_series("SKEW", [142, 141, 140, 120])
    temp_db.add_series("VIX", [18, 19, 19, 30])
    out = regime._judge_skew_divergence(142, 18)
    assert out["active"] == 1, out
    assert out["skew_settled"] >= 3 and out["vix_settled"] >= 3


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


def test_vix_move_joint_inactive(temp_db):
    temp_db.add_series("VIX", [31, 32, 33])
    temp_db.add_series("MOVE", [110, 108, 105])   # < 115
    assert regime._judge_vix_move_joint(31, 110)["active"] == 0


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

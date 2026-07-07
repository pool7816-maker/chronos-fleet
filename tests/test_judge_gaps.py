# ══════════════════════════════════════════════════════════════════════
# tests/test_judge_gaps.py — 감사 A-3: 판정 테스트 공백 5종 핀
#
# 전수 감사 v2026.07.05 적발: 역VIX/극단공포/탄약스냅샷(격발 룰 3종) +
# 연말TLH/위기알파 — 극단 국면 전용이라 실전에서 첫 검증되던 구조를 차단.
# 각 판정에 발동 + 미발동 대조 핀.
# ══════════════════════════════════════════════════════════════════════

from datetime import date

from analyzers import regime
from config import EXTREME_FEAR, MDD_LEVELS, REVERSE_VIX


def _manual(db, keyword, value):
    with db.conn() as c:
        c.execute("INSERT OR REPLACE INTO manual_indicators (date, keyword, value) "
                  "VALUES (?,?,?)", (date.today().isoformat(), keyword, value))


# ── ① 역 VIX 트리거 (§2-D — 생존밴드까지 매도 확장) ─────────────────

def test_reverse_vix_solo_fire(temp_db):
    r = regime._judge_reverse_vix(REVERSE_VIX["vix_solo"] + 2.0, None)
    assert r["active"] is True and "단독" in r["reason"]


def test_reverse_vix_combo_fire(temp_db):
    temp_db.add_series("PC_EQUITY", [0.90, 0.88, 0.87, 0.86, 0.89])   # MA5≈0.88
    r = regime._judge_reverse_vix(REVERSE_VIX["vix_combo"] + 1.0, 0.90)
    assert r["active"] is True and "PC_EQUITY" in r["reason"]


def test_reverse_vix_combo_needs_pc(temp_db):
    """VIX 36 이지만 PC MA5 낮음 → 미발동 (복합 조건 AND 핀)."""
    temp_db.add_series("PC_EQUITY", [0.60, 0.58, 0.61, 0.59, 0.60])
    r = regime._judge_reverse_vix(REVERSE_VIX["vix_combo"] + 1.0, 0.60)
    assert r["active"] is False


def test_reverse_vix_calm(temp_db):
    assert regime._judge_reverse_vix(22.0, 0.6)["active"] is False


# ── ② 극단 공포 합류 (Yellow→Green 예외) ────────────────────────────

def test_extreme_fear_fire(temp_db):
    _manual(temp_db, "Bull-Bear Spread", EXTREME_FEAR["bull_bear_max"] - 5)
    r = regime._judge_extreme_fear(EXTREME_FEAR["vix_min"] + 2,
                                   EXTREME_FEAR["fear_greed_max"] - 5)
    assert r["active"] is True
    assert all(r["conditions"].values())


def test_extreme_fear_missing_bb_no_fire(temp_db):
    """Bull-Bear 미입력 → 발동 금지 (None 은 충족 아님 핀)."""
    r = regime._judge_extreme_fear(EXTREME_FEAR["vix_min"] + 2,
                                   EXTREME_FEAR["fear_greed_max"] - 5)
    assert r["active"] is False


def test_extreme_fear_two_of_three_no_fire(temp_db):
    """F&G 만 초과(25) → 3조건 AND 핀."""
    _manual(temp_db, "Bull-Bear Spread", -40)
    r = regime._judge_extreme_fear(EXTREME_FEAR["vix_min"] + 2,
                                   EXTREME_FEAR["fear_greed_max"] + 5)
    assert r["active"] is False


# ── ③ 탄약 스냅샷 (§2-B Yellow 20:40:40 기준점) ─────────────────────

def test_ammo_snapshot_lifecycle(temp_db):
    today = date.today().isoformat()
    # (a) Yellow 진입 + 활성 없음 → 신규 생성
    r1 = regime._judge_ammo_snapshot("yellow_deep", -0.12, today, save=True)
    assert r1["just_created"] is True and r1["active"] is True
    # (b) 유지 — 재호출은 신규 생성 아님 (멱등 핀)
    r2 = regime._judge_ammo_snapshot("yellow_deep", -0.13, today, save=True)
    assert r2["active"] is True and r2["just_created"] is False
    # (c) MDD -10% 위 복귀 → 해제
    r3 = regime._judge_ammo_snapshot("yellow_deep", -0.05, today, save=True)
    assert r3["just_released"] is True and r3["active"] is False


def test_ammo_snapshot_green_no_create(temp_db):
    r = regime._judge_ammo_snapshot("green", -0.12, date.today().isoformat(),
                                    save=True)
    assert r["just_created"] is False and r["active"] is False


# ── ④ 연말 TLH (§2-C #5 — 12월 활성) ───────────────────────────────

def test_year_end_tlh_month_gate(temp_db):
    r = regime._judge_year_end_tlh(-0.05)
    if date.today().month == 12:
        assert r["active"] is True and r["phase"] in ("pre", "recommended",
                                                      "final", "closed")
    else:
        assert r["active"] is False and r["phase"] == "pre"


# ── ⑤ 위기 알파 경보 (§2-D -15% 매트릭스) ───────────────────────────

def test_crisis_alpha_stage_ladder(temp_db):
    assert regime._judge_crisis_alpha(None)["stage"] == "peace"
    assert regime._judge_crisis_alpha(-0.05)["stage"] == "peace"
    assert regime._judge_crisis_alpha(-0.12)["stage"] == "alert1"
    assert regime._judge_crisis_alpha(-0.17)["stage"] == "alert1_5"
    assert regime._judge_crisis_alpha(-0.25)["stage"] == "storm"
    assert regime._judge_crisis_alpha(
        MDD_LEVELS["level3"] - 0.05)["stage"] == "polar"


def test_crisis_alpha_asset_readiness(temp_db):
    """KMLM 1M 수익권 + 3M 강한 알파 시딩 → in_profit/strong_alpha 핀."""
    with temp_db.conn() as c:
        c.execute("INSERT OR REPLACE INTO portfolio_etf "
                  "(date, ticker, price, ret_1m, ret_3m) VALUES (?,?,?,?,?)",
                  (date.today().isoformat(), "KMLM", 30.0, 8.0, 12.0))
    r = regime._judge_crisis_alpha(-0.22)               # storm — 수확 적기
    kmlm = next(a for a in r["assets"] if a["ticker"] == "KMLM")
    assert kmlm["in_profit"] is True
    assert kmlm["strong_alpha"] is True
    # 데이터 없는 자산은 타깃 제외로 강등 (None 관대 핀)
    others = [a for a in r["assets"] if a["ticker"] != "KMLM"]
    assert all(a["in_profit"] is False for a in others)

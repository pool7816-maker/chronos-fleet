# ══════════════════════════════════════════════════════════════════════
# tests/test_scenario_replay.py — Phase 20-① Scenario Replay E2E
#
# "수익률 백테"가 아니라 "룰이 의도대로 움직이는가" — run_regime 전체를
# 관통하는 위기 시나리오 7종 핀 고정 (test_regime_golden 의 확장).
#
# 핀 원칙: 이후 어떤 리팩토링도 이 7종을 그대로 통과해야 한다.
#          핀과 방법론이 다르면 핀 수정이 아니라 버그 티켓.
# 각 시나리오는 출력 dict 의 여러 키를 **동시에** 검증 (룰 충돌 정합 목적).
# ══════════════════════════════════════════════════════════════════════

from datetime import date, timedelta

from analyzers import regime


# ──────────────────────────────────────────────────────────────────────
# 시나리오 빌더
# ──────────────────────────────────────────────────────────────────────

def _bd_ago(n: int) -> str:
    d = date.today()
    while n > 0:
        d -= timedelta(days=1)
        if d.weekday() < 5:
            n -= 1
    return d.isoformat()


def _build_scenario(db, *,
                     vix=None, move=None, skew=None, hy=3.0,
                     qqq_mdd_pct=0.0,
                     spy_prices=None, iwm_series=None, qqq_spy_30d=None,
                     qld_pct=None, sma60_broken=False,
                     tlt_1m_pct=None, sahm=0.1,
                     stale_vix_bd=None):
    """run_regime E2E 입력 일괄 시딩 (게이트 입력은 기본 fresh).

    vix/move/skew : 최신순 시리즈 (3일 안착 등은 호출부에서 구성)
    qqq_mdd_pct   : % 단위 (-28.0 = -28%)
    iwm_series    : market_indicators 경로 (90d86a3 폴백 검증 겸용), 최신순
    stale_vix_bd  : VIX 최신 행을 n영업일 전으로 (게이트 blocked 검증)
    """
    # flatline 감지(v2026.06.13) 오격발 회피 — 편의상 상수로 준 변동성
    # 시리즈에만 미세 노이즈 주입 (판정은 전부 부등호 비교라 무영향).
    def _nudge(vals):
        if vals and len(set(vals)) == 1:
            return [round(vals[0] + 0.001 * i, 4) for i in range(len(vals))]
        return vals
    vix = _nudge(vix) if vix else vix
    move = _nudge(move)
    skew = _nudge(skew)

    # ── 게이트 CRITICAL/CORE 기본 fresh ──
    if stale_vix_bd:
        # 오래된 VIX 시리즈 — 최신 행이 n영업일 전
        ds = []
        d, need = date.today(), len(vix or [30])
        skipped = 0
        while skipped < stale_vix_bd:
            d -= timedelta(days=1)
            if d.weekday() < 5:
                skipped += 1
        while len(ds) < need:
            if d.weekday() < 5:
                ds.append(d.isoformat())
            d -= timedelta(days=1)
        with db.conn() as c:
            for dt, v in zip(ds, vix or [30] * need):
                c.execute("INSERT OR REPLACE INTO market_indicators"
                          "(date,keyword,value) VALUES(?,?,?)", (dt, "VIX", v))
    else:
        db.add_series("VIX", vix or [15] * 10)
    db.add_series("MOVE", move or [90] * 10)
    db.add_series("SKEW", skew or [125] * 10)
    # v2026.06.25: VIX3M critical 게이트 편입 + PC_EQUITY flatline_watch 편입 →
    #  변동 시리즈로 시딩(게이트 기본 fresh·flatline 오격발 회피).
    db.add_series("VIX3M", _nudge([16.5] * 10))
    db.add_series("HY_SPREAD", [hy] * 5)
    db.add_series("PC_EQUITY", _nudge([0.6] * 5))
    db.add_series("SAHM_RULE", [sahm] * 5)
    db.add_series("ICSA", [210_000] * 5)
    db.add_series("GRID", [50] * 5)

    # ── QQQ 상태 (MDD + SMA) ──
    with db.conn() as c:
        c.execute(
            "INSERT OR REPLACE INTO portfolio_etf"
            "(date,ticker,price,mdd_52w,sma20_st,sma60_st,sma120_st) "
            "VALUES(?,?,?,?,?,?,?)",
            (date.today().isoformat(), "QQQ", 100.0, qqq_mdd_pct,
             "⚠️ 붕괴", "⚠️ 붕괴" if sma60_broken else "✅ 추세 유지",
             "✅ 추세 유지"))

    # ── Crisis Type 입력 ──
    if spy_prices:
        db.add_etf_prices("SPY", spy_prices)
    if iwm_series:
        db.add_series("IWM", iwm_series)
    if qqq_spy_30d is not None:
        db.add_indicator("QQQ_SPY_30D_CHANGE", qqq_spy_30d)

    # ── 보유/MOVE 밴드 입력 ──
    if qld_pct is not None:
        _h = {"QLD": qld_pct, "RSSB": 18.0, "SGOV": 5.0}
        db.set_holdings(_h)
        # Phase A: 같은 보유로 권위 스냅샷 발행 → portfolio_status usable(게이트 비활성).
        import database as _dbm
        from datetime import date as _date
        from tests.conftest import snap_rows
        _dbm.publish_portfolio_snapshot(_date.today().isoformat(), *snap_rows(_h))
    if tlt_1m_pct is not None:
        base = 100.0
        cur = base * (1 + tlt_1m_pct / 100)
        db.add_series("TLT", [cur] + [base] * 23)


# ──────────────────────────────────────────────────────────────────────
# S1 — 2020 COVID형 광범위 급락
# ──────────────────────────────────────────────────────────────────────

def test_s1_covid_systemic_crash(temp_db):
    _build_scenario(
        temp_db,
        vix=[65, 62, 58, 45, 30, 22, 18, 16, 15, 15],   # >30 3일+ 안착
        move=[140, 138, 136, 120, 100, 95, 92, 91, 90, 89],
        skew=[130] * 10,
        hy=5.5, qqq_mdd_pct=-28.0,
        spy_prices=[100, 70],            # SPY MDD -30%
        iwm_series=[68, 80, 100],        # IWM MDD -32% (market_indicators 폴백)
        qqq_spy_30d=-2.0, qld_pct=22.0,
    )
    r = regime.run_regime(save=False)
    assert r["priority"] == 1, r["label"]                  # Level 2 (-20%) 전시
    assert "Level 2" in r["label"]
    assert r["crisis_scenario"]["type"] == "Type1_Systemic", r["crisis_scenario"]
    assert r["vix_move_joint"]["active"] == 1              # §4-3 동시방어
    assert r["data_quality"]["level"] == "ok"
    assert len(r["action_items"]) > 0                      # 전시 지시 존재
    assert r["vix_weather"] in ("storm", "emergency")


# ──────────────────────────────────────────────────────────────────────
# S2 — 2022 금리상승 약세 (채권 발작 + 컷로스)
# ──────────────────────────────────────────────────────────────────────

def test_s2_rate_shock_bear(temp_db):
    _build_scenario(
        temp_db,
        vix=[28, 29, 30, 27, 25, 24, 22, 20, 19, 18],
        move=[132, 131, 130, 125, 120, 110, 100, 95, 91, 90],
        skew=[128] * 10,
        hy=5.2, qqq_mdd_pct=-22.0,
        spy_prices=[100, 81],            # SPY -19%
        iwm_series=[82, 90, 100],        # IWM -18%
        qqq_spy_30d=-1.0,
        qld_pct=35.0, sma60_broken=True, # 컷로스 1차 (35% > 30%)
        tlt_1m_pct=-8.0,                 # 채권 동반 하락
    )
    r = regime.run_regime(save=False)
    assert r["priority"] == 1, r["label"]
    assert r["crisis_scenario"]["type"] == "Type1_Systemic"
    assert r["semi_signals"]["signal3"] is True            # MOVE≥130 + HY≥5
    assert r["cutloss"]["status"] == "cutloss_1"           # 60일선 붕괴 + 35%
    sells = [a for a in r["action_items"]
             if a.get("action") == "SELL" and a.get("ticker") == "QLD"]
    assert sells, r["action_items"]                        # SELL QLD 지시 존재
    assert r["move_band"]["band"] != "stable"              # 채권 발작 감지


# ──────────────────────────────────────────────────────────────────────
# S3 — TechSolo (빅테크 단독)
# ──────────────────────────────────────────────────────────────────────

def test_s3_techsolo(temp_db):
    _build_scenario(
        temp_db,
        vix=[24] * 10, move=[95] * 10, skew=[128] * 10,
        hy=3.5, qqq_mdd_pct=-16.0,
        spy_prices=[100, 95],            # SPY -5% (얕음)
        iwm_series=[94, 97, 100],        # IWM -6%
        qqq_spy_30d=-5.0,                # 30d -5% < -3%
    )
    r = regime.run_regime(save=False)
    assert r["crisis_scenario"]["type"] == "Type2_TechSolo", r["crisis_scenario"]
    assert "가속" in r["crisis_scenario"]["label"]          # QQQ 가속 행동
    assert r["priority"] == 0                              # Level 1 (-10%)


# ──────────────────────────────────────────────────────────────────────
# S4 — Mixed (모호 — 가장 위험, 매수 보류)
# ──────────────────────────────────────────────────────────────────────

def test_s4_mixed_hold(temp_db):
    _build_scenario(
        temp_db,
        vix=[24] * 10, move=[95] * 10, skew=[128] * 10,
        hy=4.0, qqq_mdd_pct=-12.0,
        spy_prices=[100, 93],            # SPY -7%
        iwm_series=[92, 96, 100],        # IWM -8%
        qqq_spy_30d=-1.0,                # 30d 얕음 → Type2 불성립
    )
    r = regime.run_regime(save=False)
    assert r["crisis_scenario"]["type"] == "Type3_Mixed"
    assert "보류" in r["crisis_scenario"]["label"]
    assert r["golden_signal"]["triggered"] == 0            # Type3 → 골든 차단


# ──────────────────────────────────────────────────────────────────────
# S5 — stale 데이터 (게이트 blocked — 지시는 생성 유지)
# ──────────────────────────────────────────────────────────────────────

def test_s5_stale_data_gate(temp_db):
    _build_scenario(
        temp_db,
        vix=[45, 50, 55, 40, 30, 25, 20, 18, 16, 15],
        move=[120] * 10, skew=[130] * 10,
        hy=5.0, qqq_mdd_pct=-15.0,
        spy_prices=[100, 86], iwm_series=[85, 95, 100],
        stale_vix_bd=5,                  # VIX 최신 행 5영업일 전
    )
    r = regime.run_regime(save=False)
    assert r["data_quality"]["level"] == "blocked", r["data_quality"]
    assert any("VIX" in s for s in r["data_quality"]["stale_critical"])
    # 19-① 설계: 자동 차단 아님 — 지시는 생성·표시 유지 (수동 확인 강제)
    assert len(r["action_items"]) > 0


# ──────────────────────────────────────────────────────────────────────
# S6 — 기어 잔존 (구사이클 부활 방지 — 3572099 의 E2E 승격판)
# ──────────────────────────────────────────────────────────────────────

def test_s6_stale_gear_cycle(temp_db):
    _build_scenario(
        temp_db,
        vix=[18.5] * 10, move=[90] * 10, skew=[125] * 10,
        hy=3.0, qqq_mdd_pct=-3.0,
    )
    # 60일+ 전 위기 + main_qld 집행 이력 + 반격 조건 (VIX 히스테리시스)
    with temp_db.conn() as c:
        c.execute("INSERT OR REPLACE INTO regime_log(date, qqq_mdd) VALUES(?,?)",
                  (_bd_ago(45), -0.15))
        c.execute("INSERT INTO action_log(date,suggested_action,executed,memo) "
                  "VALUES(?,?,1,?)",
                  (_bd_ago(43), "BUY QLD", "본대 2차 [main_qld]"))
        c.execute("UPDATE portfolio_etf SET sma20_st='✅ 추세 유지' "
                  "WHERE ticker='QQQ'")
    temp_db.set_hysteresis("VIX", "ACTIVE", triggered_days_ago=10)
    r = regime.run_regime(save=False)
    assert r["vix_weather"] == "counterattack"             # 반격 국면 성립
    assert r["gear_state"] == "standby", r["gear_state"]   # 시효로 부활 금지
    # ※ _bd_ago(45)영업일 ≈ 63달력일 > GRACE 30일


# ──────────────────────────────────────────────────────────────────────
# S7 — Crisis Type 경계 불안정 (19-⑤b 캡션 — 분류·행동 무변경)
# ──────────────────────────────────────────────────────────────────────

def test_s8_boundary_blocks_golden_signal(temp_db):
    """S8 — 20-⓪ (v2026.06.13 사령관 확정): Type 1 성립 + 경계 불안정
    → 골든 시그널(본대 가속) 차단, 분류는 유지."""
    _build_scenario(
        temp_db,
        vix=[24] * 10, move=[95] * 10, skew=[128] * 10,
        hy=4.5, qqq_mdd_pct=-12.0,
        spy_prices=[1000, 892],          # SPY -10.8% — Type1 성립 + 경계 ±1.5%p
        iwm_series=[89, 95, 100],        # IWM -11%
        qqq_spy_30d=-1.0,
    )
    r = regime.run_regime(save=False)
    cs = r["crisis_scenario"]
    assert cs["type"] == "Type1_Systemic"
    assert cs["boundary_alert"] is True
    gs = r["golden_signal"]
    assert gs["triggered"] == 0, gs                # VIX<26+MDD<-10%+Type1 인데도
    assert gs.get("blocked_by_boundary") is True   # 20-⓪ 가 차단
    assert "보류" in gs["label"]


def test_s7_boundary_instability(temp_db):
    _build_scenario(
        temp_db,
        vix=[24] * 10, move=[95] * 10, skew=[128] * 10,
        hy=4.0, qqq_mdd_pct=-12.0,
        spy_prices=[1000, 907],          # SPY -9.3% (Type1 경계 -10% ± 1.5%p)
        iwm_series=[92, 96, 100],
        qqq_spy_30d=-1.0,
    )
    r = regime.run_regime(save=False)
    cs = r["crisis_scenario"]
    assert cs["type"] == "Type3_Mixed"                     # 분류는 하드 룰 유지
    assert cs["boundary_alert"] is True, cs
    assert any("SPY" in d for d in cs["boundary_detail"])


# ──────────────────────────────────────────────────────────────────────
# S9b — 모래시계 × -30% 오버라이드 상호작용 (P24 실증의 운영 코드 핀)
#
# P24 S9 리플레이 실증(2026-07-04): 세속 약세장에서는 200일선 6개월 조건이
# 성숙할 때쯤 MDD 가 이미 -30% 이하 → 긴급 해제가 신규 발동을 선점 →
# §4-A 는 사실상 발동하지 못한다. 이 상호작용을 운영 코드(run_regime) 수준
# 핀으로 고정 — 이후 리팩토링이 우선순위를 바꾸면 즉시 적발.
# (사령관 결정란 A: 재설계 결정 시 이 핀을 새 기대값으로 갱신하는 것이 절차.)
# ──────────────────────────────────────────────────────────────────────

def _seed_sma200_breakdown(db, n_bd: int, mdd_pct: float):
    """QQQ portfolio_etf 에 n_bd 영업일 연속 sma200_st '⚠️ 붕괴' 이력 시딩.

    _qqq_sma200_consec_below_days 가 영업일 행만 세므로 주말 제외.
    최신(오늘) 행에 mdd_52w 포함 — _build_scenario 의 오늘 행을 REPLACE.
    """
    from datetime import date as _date, timedelta
    d, rows = _date.today(), []
    while len(rows) < n_bd:
        if d.weekday() < 5:
            rows.append(d.isoformat())
        d -= timedelta(days=1)
    with db.conn() as c:
        for i, dt in enumerate(rows):
            c.execute(
                "INSERT OR REPLACE INTO portfolio_etf"
                "(date,ticker,price,mdd_52w,sma20_st,sma60_st,sma120_st,"
                "sma200_st) VALUES(?,?,?,?,?,?,?,?)",
                (dt, "QQQ", 100.0, mdd_pct if i == 0 else None,
                 "⚠️ 붕괴", "⚠️ 붕괴", "⚠️ 붕괴", "⚠️ 붕괴"))


def test_s9b_hourglass_neutralized_by_override(temp_db):
    """모래시계 조건 완성(126일+ & MDD≤-20%) + MDD -32% 동시 →
    긴급 해제가 선점, active 는 절대 True 가 되지 않는다."""
    _build_scenario(
        temp_db,
        vix=[35, 34, 33, 32, 31, 30, 29, 28, 27, 26],
        hy=5.0, qqq_mdd_pct=-32.0,
        spy_prices=[100, 70], iwm_series=[68, 80, 100],   # Type 1 계열
        qqq_spy_30d=-2.0, qld_pct=20.0,
    )
    _seed_sma200_breakdown(temp_db, n_bd=135, mdd_pct=-32.0)

    r = regime.run_regime(save=False)
    hg = r["hourglass"]
    assert hg["consec_below_days"] >= hg["required_days"], hg   # 조건은 성숙
    assert hg["emergency_release"] is True, hg                  # 오버라이드 선점
    assert hg["active"] is False, hg                            # §4-A 미발동 핀
    # 모래시계가 매수를 막지 않음 — 3단계 딥바이 지시가 살아있다
    assert not any("모래시계" in (a.get("reason") or "")
                   and a.get("action") == "SELL"
                   for a in r["action_items"] if isinstance(a, dict))


def test_s9b_hourglass_activates_without_override(temp_db):
    """대조 핀: 같은 이력에서 MDD -25% (오버라이드 미달) → 정상 신규 발동."""
    _build_scenario(
        temp_db,
        vix=[28, 27, 27, 26, 26, 25, 25, 24, 24, 23],
        hy=4.0, qqq_mdd_pct=-25.0,
        spy_prices=[100, 78], iwm_series=[75, 85, 100],
        qqq_spy_30d=-2.0, qld_pct=20.0,
    )
    _seed_sma200_breakdown(temp_db, n_bd=135, mdd_pct=-25.0)

    r = regime.run_regime(save=False)
    hg = r["hourglass"]
    assert hg["emergency_release"] is False, hg
    assert hg["active"] is True, hg                 # 유효 영역에선 정상 작동

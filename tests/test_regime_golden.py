# ══════════════════════════════════════════════════════════════════════
# tests/test_regime_golden.py — Phase 14-④
#
# run_regime() 골든 마스터(특성) 테스트.
# 고정 calm 시나리오에서의 현재 판정 결과를 핀으로 고정한다.
#
# ★ 목적: Phase 14-⑤ (run_regime → evaluate_regime + save 분리) 이후에도
#   판정 결과가 **바뀌지 않음**을 증명하는 앵커.
#   - 14-⑤ 적용 후 이 테스트가 그대로 통과해야 한다 (동치 보장).
#   - 추가로 14-⑤ 에서 run_regime(save=False) 가 DB 를 쓰지 않는지 검증 예정.
# ══════════════════════════════════════════════════════════════════════

from analyzers import regime


def _seed_calm(db):
    """calm 시장 고정 시나리오 (탐색으로 핀 값 확정)."""
    # v2026.06.25: flatline_watch 지표는 미세 변동으로 시딩(최신값=핀 보존, 값-동결
    #  오격발 회피). VIX3M 은 critical 게이트 편입분(ratio>1 → vix_term 미격발).
    _n = lambda b, k: [round(b + 0.001 * i, 4) for i in range(k)]
    db.add_series("VIX", _n(15, 10))
    db.add_series("MOVE", _n(90, 10))
    db.add_series("SKEW", _n(125, 10))
    db.add_series("VIX3M", _n(16, 10))
    db.add_series("HY_SPREAD", [3.0] * 5)
    db.add_series("FEAR_GREED", [55] * 5)
    db.add_series("PC_EQUITY", _n(0.6, 5))
    # QQQ MDD 를 0 으로 결정론적 고정 — _calc_qqq_mdd 의 yfinance 실호출
    # 폴백을 차단 (hermetic 보장: 네트워크/날짜 비의존)
    db.set_qqq_mdd(0.0)
    # v2026.06.17 Phase A: 권위 스냅샷(빈 보유) 발행 → portfolio_status usable 로
    # 보유 게이트 비활성화(게이트 자체는 test_snapshot_publish 에서 검증). 보유는
    # 폴백 없이 {} 유지 — 시장 행동 핀에 영향 없음.
    import database as _dbm
    from datetime import date as _date
    _dbm.publish_portfolio_snapshot(_date.today().isoformat(), [], [])


# 고정 핀 — calm 시나리오의 현재(=Phase 13) 판정 결과
_GOLDEN_SCALAR = {
    "priority":     4,
    "label":        "🟢 평시 순항",
    "active_rule":  "4순위 — 평시 유지 (승자독식 보급)",
    "qqq_mdd":      0.0,
    "vix":          15.0,
    "vix_weather":  "cruise",
    "move":         90.0,
    "hy_spread":    3.0,
    "skew":         125.0,
    "pc_equity":    0.6,
    "macro_light":  "green",
    "gear_state":   "standby",
    "cutloss_mode": "peacetime",
    "mdd_alert":    False,
}

_GOLDEN_NESTED = {
    ("annex_d_4tier", "tier"):           "Green",
    ("golden_signal", "triggered"):      0,
    ("panic_release", "triggered"):      0,   # v2026.06.10: 평시(선행패닉 없음) → 미격발
    ("skew_divergence", "active"):       0,
    ("vix_move_joint", "active"):        0,
    ("crisis_scenario", "type"):         None,
    ("accumulation_split", "available"): False,
    ("layer0", "active"):                0,
    ("layer1", "score"):                 0,
}


def test_run_regime_golden_scalars(temp_db):
    _seed_calm(temp_db)
    r = regime.run_regime()
    for key, expected in _GOLDEN_SCALAR.items():
        assert r.get(key) == expected, f"{key}: {r.get(key)!r} != {expected!r}"


def test_run_regime_golden_nested(temp_db):
    _seed_calm(temp_db)
    r = regime.run_regime()
    for (outer, inner), expected in _GOLDEN_NESTED.items():
        got = r.get(outer, {}).get(inner)
        assert got == expected, f"{outer}.{inner}: {got!r} != {expected!r}"


def test_run_regime_returns_required_keys(temp_db):
    """구조 계약 — 14-⑤ 리팩터링이 키를 빠뜨리지 않도록."""
    _seed_calm(temp_db)
    r = regime.run_regime()
    required = {
        "date", "priority", "label", "active_rule", "qqq_mdd", "vix",
        "vix_weather", "macro_light", "gear_state", "cutloss_mode",
        "annex_d_4tier", "golden_signal", "panic_release", "skew_divergence",
        "vix_move_joint", "crisis_scenario", "accumulation_split",
        "layer0", "layer1", "action_items", "hysteresis",
    }
    missing = required - set(r.keys())
    assert not missing, f"누락 키: {missing}"


def test_run_regime_writes_log_by_default(temp_db):
    """현재 동작 명문화: run_regime() 은 기본적으로 regime_log 를 저장한다."""
    _seed_calm(temp_db)
    assert temp_db.count("regime_log") == 0
    r = regime.run_regime()
    assert temp_db.count("regime_log") == 1
    assert r.get("save_ok") is True   # v2026.06.17 Phase A: 저장 성공 보고(비삼킴)


# ── Phase 14-⑤ 검증: save=False 동치 + 무쓰기 ──────────────────────────

def test_evaluate_regime_matches_golden_scalars(temp_db):
    """run_regime(save=False) 판정 결과 == save=True 골든 (동치 증명)."""
    _seed_calm(temp_db)
    r = regime.run_regime(save=False)
    for key, expected in _GOLDEN_SCALAR.items():
        assert r.get(key) == expected, f"{key}: {r.get(key)!r} != {expected!r}"


def test_evaluate_regime_matches_golden_nested(temp_db):
    _seed_calm(temp_db)
    r = regime.run_regime(save=False)
    for (outer, inner), expected in _GOLDEN_NESTED.items():
        got = r.get(outer, {}).get(inner)
        assert got == expected, f"{outer}.{inner}: {got!r} != {expected!r}"


def test_evaluate_regime_is_strictly_read_only(temp_db):
    """v2026.06.13: 대시보드가 evaluate_regime 으로 전환 — 매 rerun DB 쓰기가
    없어야 한다 (regime_log/hysteresis/scenario 무변동). 이 불변식이 깨지면
    UI 상호작용마다 G드라이브 SQLite write → lock 위험 회귀."""
    _seed_calm(temp_db)
    before = {t: temp_db.count(t) for t in
              ("regime_log", "hysteresis_state", "scenario_log")}
    regime.evaluate_regime()
    regime.evaluate_regime()          # 두 번(여러 rerun) 해도 무쓰기
    after = {t: temp_db.count(t) for t in before}
    assert after == before == {"regime_log": 0, "hysteresis_state": 0,
                                "scenario_log": 0}, (before, after)


def test_save_false_writes_nothing(temp_db):
    """조회성 호출은 DB 를 전혀 쓰지 않아야 한다."""
    _seed_calm(temp_db)
    regime.run_regime(save=False)
    assert temp_db.count("regime_log") == 0
    assert temp_db.count("hysteresis_state") == 0
    assert temp_db.count("early_warning_log") == 0


def test_evaluate_regime_wrapper_writes_nothing(temp_db):
    """evaluate_regime() == run_regime(save=False) — 무쓰기."""
    _seed_calm(temp_db)
    r = regime.evaluate_regime()
    assert r.get("priority") == _GOLDEN_SCALAR["priority"]
    assert temp_db.count("regime_log") == 0


def test_regime_survives_nan_holdings(temp_db):
    """v2026.06.16: yfinance nan → holdings weight nan/None 이어도 run_regime
    이 크래시 없이 regime_log 저장 (스케줄러 권위 영속이 transient 데이터
    결손에 견뎌야 함 — 06-16 수집 크래시 회귀)."""
    _seed_calm(temp_db)
    with temp_db.conn() as c:
        # nan weight + None weight 둘 다 주입 (둘 다 컷로스 등에서 크래시 유발)
        c.execute("INSERT OR REPLACE INTO portfolio_holdings(date,ticker,weight_pct) "
                  "VALUES(date('now'),'QLD',?)", (float("nan"),))
        c.execute("INSERT OR REPLACE INTO portfolio_holdings(date,ticker,weight_pct) "
                  "VALUES(date('now'),'RSSB',NULL)")
        # SPY nan 가격 (mdd 계산 오염)
        c.execute("INSERT OR REPLACE INTO portfolio_etf(date,ticker,price) "
                  "VALUES(date('now'),'SPY',?)", (float("nan"),))
    r = regime.run_regime(save=True)        # 크래시하면 여기서 예외
    assert r.get("priority") is not None
    assert temp_db.count("regime_log") == 1
    # 컷로스 판정도 정상 (None weight 가 기본값 20.0 으로 처리)
    assert r["cutloss"]["status"] in ("ok", "skip", "cutloss_1", "cutloss_2")

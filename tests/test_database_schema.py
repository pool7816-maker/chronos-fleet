# ══════════════════════════════════════════════════════════════════════
# tests/test_database_schema.py — Phase 14-④
# 새 DB 에서 init 후 필수 테이블/컬럼이 모두 생성되는지 (외부 API 무관).
# ══════════════════════════════════════════════════════════════════════


def _cols(helper, table):
    with helper.conn() as c:
        return {r[1] for r in c.execute(f"PRAGMA table_info({table})").fetchall()}


def _tables(helper):
    with helper.conn() as c:
        return {r[0] for r in c.execute(
            "SELECT name FROM sqlite_master WHERE type='table'").fetchall()}


def test_required_tables_exist(temp_db):
    tables = _tables(temp_db)
    required = [
        "regime_log", "market_indicators", "portfolio_etf", "portfolio_holdings",
        "hysteresis_state", "scenario_log", "period_snapshot", "period_document",
        "portfolio_daily_state", "early_warning_log",
    ]
    missing = [t for t in required if t not in tables]
    assert not missing, f"누락 테이블: {missing}"


def test_portfolio_etf_has_mdd_52w(temp_db):
    """Phase 14-① 회귀 방지 — 새 DB 에 mdd_52w 가 반드시 있어야 한다."""
    assert "mdd_52w" in _cols(temp_db, "portfolio_etf")


def test_regime_log_phase12_13_columns(temp_db):
    cols = _cols(temp_db, "regime_log")
    required = [
        "layer0_score", "layer1_score", "light_4tier", "cutloss_mode",  # Phase 12
        "scenario_type", "panic_release", "golden_signal",              # Phase 13
        "skew_divergence", "vix_move_joint",
    ]
    missing = [c for c in required if c not in cols]
    assert not missing, f"누락 컬럼: {missing}"


def test_scenario_log_columns(temp_db):
    cols = _cols(temp_db, "scenario_log")
    for c in ["date", "scenario_type", "qqq_mdd"]:
        assert c in cols, f"scenario_log.{c} 누락"

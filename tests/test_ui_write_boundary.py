"""Phase 31-C — Streamlit 페이지 로드의 읽기 전용 경계."""

from __future__ import annotations

import hashlib
import socket
from datetime import date
from pathlib import Path

import pytest

from collect_lease import is_primary_writer
from dashboard_status import DashboardDataStatus, read_dashboard_data_status


ROOT = Path(__file__).resolve().parents[1]
PAGES = tuple(sorted((ROOT / "pages").glob("*.py")))


def _hash(path: str) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _schema_sql(con) -> tuple[str, ...]:
    return tuple(
        row[0] for row in con.execute(
            "SELECT COALESCE(sql,'') FROM sqlite_master "
            "ORDER BY type,name"
        )
    )


def test_dashboard_status_query_is_read_only(temp_db):
    with temp_db.conn() as con:
        con.execute(
            "INSERT INTO market_indicators(date,keyword,value) "
            "VALUES('2026-07-24','VIX',18.0)"
        )
        con.execute(
            "INSERT INTO period_snapshot(date) VALUES('2026-07-23')"
        )
        con.execute(
            "INSERT INTO portfolio_daily_state(date,ticker) "
            "VALUES('2026-07-22','QLD')"
        )
        con.commit()
        before_changes = con.total_changes
        before_schema = _schema_sql(con)
        before_hash = _hash(temp_db.path)

        status = read_dashboard_data_status(con)

        assert status.market_date == "2026-07-24"
        assert status.period_snapshot_date == "2026-07-23"
        assert status.portfolio_snapshot_date == "2026-07-22"
        assert con.total_changes == before_changes
        assert _schema_sql(con) == before_schema
        assert _hash(temp_db.path) == before_hash


def test_dashboard_status_ignores_out_of_band_future_rows(temp_db):
    from datetime import timedelta

    import database as db

    today = db.kst_today().isoformat()
    future = (db.kst_today() + timedelta(days=1)).isoformat()
    with temp_db.conn() as con:
        con.executemany(
            "INSERT INTO market_indicators(date,keyword,value) VALUES(?,?,?)",
            [(today, "VIX", 18.0), (future, "VIX", 99.0)],
        )
        con.executemany(
            "INSERT INTO period_snapshot(date) VALUES(?)",
            [(today,), (future,)],
        )
        con.executemany(
            "INSERT INTO portfolio_daily_state(date,ticker) VALUES(?,?)",
            [(today, "QLD"), (future, "QQQM")],
        )
        status = read_dashboard_data_status(con)

    assert status.market_date == today
    assert status.period_snapshot_date == today
    assert status.portfolio_snapshot_date == today


def test_dashboard_status_weekend_freshness():
    status = DashboardDataStatus("2026-07-24", None, None)
    assert status.expected_business_date(date(2026, 7, 26)) == date(2026, 7, 24)
    assert status.market_business_lag(date(2026, 7, 26)) == 0
    assert status.is_market_stale(date(2026, 7, 26)) is False


def test_primary_writer_check_has_no_db_dependency(monkeypatch):
    monkeypatch.setenv("CHRONOS_WRITER_HOST", "PRIMARY-PC")
    assert is_primary_writer("PRIMARY-PC") is True
    assert is_primary_writer("SECONDARY-PC") is False


def test_readonly_regime_uses_stale_authority_without_network(
    temp_db, monkeypatch,
):
    import yfinance
    from analyzers import regime

    with temp_db.conn() as con:
        con.execute(
            "INSERT INTO portfolio_etf(date,ticker,price,mdd_52w) "
            "VALUES('2020-01-02','QQQ',100,-12.5)"
        )
        con.commit()
    monkeypatch.setattr(
        yfinance, "Ticker",
        lambda *_args, **_kwargs: pytest.fail("readonly regime used network"),
    )

    assert regime._calc_qqq_mdd(
        allow_network_fallback=False) == -0.125


def test_dashboard_has_one_explicit_collection_path_only():
    source = (ROOT / "pages" / "01_dashboard.py").read_text(encoding="utf-8")
    assert "dashboard_initialized" not in source
    assert "snapshot_backfilled" not in source
    assert "backfill_period_snapshots" not in source
    assert source.count('collect_all(source="dashboard_manual")') == 1
    assert "disabled=not _writer_enabled" in source
    assert "read_dashboard_data_status()" in source


def test_system_health_recovery_updates_runtime_status_and_checks_result():
    source = (ROOT / "pages" / "10_system_health.py").read_text(encoding="utf-8")
    assert source.count("run_in_process_collection(") == 1
    assert 'runner=lambda: collect_all(source="dashboard_manual")' in source
    assert 'result.get("collect_ok") is False' in source


def test_pages_do_not_own_runtime_ddl_or_satellite_price_network():
    all_pages = "\n".join(
        page.read_text(encoding="utf-8") for page in PAGES)
    trades = (ROOT / "pages" / "04_trades.py").read_text(encoding="utf-8")
    comparison = (
        ROOT / "pages" / "05_comparison.py").read_text(encoding="utf-8")
    assert "init_new_tables" not in all_pages
    assert "safe_last_close" not in trades
    assert "safe_last_close" not in comparison
    assert 'st.button("📥 성과·벤치마크 데이터 불러오기"' in comparison


def test_cash_input_has_one_amount_and_one_edit_route():
    panel = (ROOT / "ui" / "cash_reconciliation_panel.py").read_text(
        encoding="utf-8")
    trades = (ROOT / "pages" / "04_trades.py").read_text(encoding="utf-8")
    manual = (ROOT / "pages" / "02_manual_input.py").read_text(encoding="utf-8")
    portfolio = (ROOT / "pages" / "01_portfolio.py").read_text(encoding="utf-8")

    assert '"실제 사용 가능 USD"' in panel
    assert '"USD 현금"' not in panel
    assert '"결제완료·주문가능 USD"' not in panel
    assert "date_input(" not in panel
    assert "save_available_cash_balance_and_sync(" in panel
    assert "save_available_cash_balance(" not in panel
    assert "synchronize_portfolio_dependents(" not in panel
    assert trades.count("render_cash_reconciliation_panel(") == 1
    assert "render_cash_reconciliation_panel(" not in manual
    assert "사용 가능·포트폴리오 USD" in portfolio


def test_collection_uses_shared_cash_accounting_authority():
    source = (ROOT / "collect_all.py").read_text(encoding="utf-8")
    planner = (ROOT / "analyzers" / "execution_planner.py").read_text(
        encoding="utf-8")
    assert "build_cash_accounting_for_market_values(" in source
    assert "from analyzers.cash_reconciliation import evaluate_cash_reconciliation" not in source
    assert "build_cash_accounting_for_market_values(" in planner
    assert 'float(broker_cash["cash_usd"])' not in planner
    assert 'float(broker_cash["settled_cash_available_usd"])' not in planner


def test_collect_pipeline_owns_backfill_and_snapshots():
    source = (ROOT / "collect_all.py").read_text(encoding="utf-8")
    assert "_backfill_missing_days(" in source
    assert "generate_daily_snapshot(today" in source
    assert "auto_snapshot_portfolio_state(today" in source
    assert "rebuild_recent(" in source


def test_dashboard_update_disabled_on_secondary_writer(temp_db, monkeypatch):
    streamlit_testing = pytest.importorskip("streamlit.testing.v1")
    monkeypatch.setenv("CHRONOS_WRITER_HOST", "NOT-THIS-HOST")
    app = streamlit_testing.AppTest.from_file(
        str(ROOT / "pages" / "01_dashboard.py"), default_timeout=15)
    app.run()
    assert not app.exception
    update = next(
        button for button in app.button if button.label == "🔄 지금 업데이트")
    assert update.disabled is True


def test_dashboard_update_calls_manual_collection_once(temp_db, monkeypatch):
    streamlit_testing = pytest.importorskip("streamlit.testing.v1")
    import collect_all
    import collect_runtime

    calls = []
    runtime_calls = []
    monkeypatch.setenv("CHRONOS_WRITER_HOST", socket.gethostname())
    monkeypatch.setattr(
        collect_all, "collect_all",
        lambda *, source: calls.append(source) or {"collect_ok": True},
    )
    monkeypatch.setattr(
        collect_runtime, "run_in_process_collection",
        lambda *, source, runner: runtime_calls.append(source) or runner(),
    )
    app = streamlit_testing.AppTest.from_file(
        str(ROOT / "pages" / "01_dashboard.py"), default_timeout=15)
    app.run()
    update = next(
        button for button in app.button if button.label == "🔄 지금 업데이트")
    assert update.disabled is False

    update.click().run()

    assert not app.exception
    assert calls == ["dashboard_manual"]
    assert runtime_calls == ["dashboard_manual"]


@pytest.mark.parametrize("page", PAGES, ids=lambda path: path.stem)
def test_page_load_smoke_has_no_network_or_db_write(
    page, temp_db, monkeypatch,
):
    streamlit_testing = pytest.importorskip("streamlit.testing.v1")
    import collect_all
    import requests
    import yfinance

    calls = []

    def _forbidden(label):
        def _raise(*_args, **_kwargs):
            calls.append(label)
            raise AssertionError(f"page load invoked forbidden operation: {label}")
        return _raise

    monkeypatch.setattr(collect_all, "collect_all", _forbidden("collect_all"))
    monkeypatch.setattr(requests, "post", _forbidden("requests.post"))
    monkeypatch.setattr(yfinance, "download", _forbidden("yfinance.download"))
    monkeypatch.setattr(yfinance, "Ticker", _forbidden("yfinance.Ticker"))

    # 실제 보유 종목인데 수집 가격이 없는 조건을 넣어 04/05 페이지의 과거
    # 암묵 yfinance 폴백 경로까지 적대적으로 검증한다.
    with temp_db.conn() as con:
        con.execute(
            "INSERT INTO trades(date,action,ticker,quantity,price,memo) "
            "VALUES('2026-07-24','BUY','SATX',1,100,'UI boundary test')"
        )
        con.commit()

    before_hash = _hash(temp_db.path)
    with temp_db.conn() as con:
        before_schema = _schema_sql(con)

    app = streamlit_testing.AppTest.from_file(
        str(page), default_timeout=15)
    if page.name == "04_trades.py":
        app.session_state["active_tab"] = "⚖️ 포트폴리오 현황"
    app.run()

    assert not app.exception, [exception.value for exception in app.exception]
    assert calls == []
    assert _hash(temp_db.path) == before_hash
    with temp_db.conn() as con:
        assert _schema_sql(con) == before_schema

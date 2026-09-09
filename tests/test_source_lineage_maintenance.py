"""Phase 86: source dates, derived metadata, and month anchors; no live API."""
import ast
from datetime import date
import inspect
import json
from types import SimpleNamespace

import pytest

import collect_all as ca
from collectors import multpl
import database


def _page(value="3.81", stamp="4:00 PM EDT, Tue Sep 8", day="2026-09-08",
          chart_value=3.81448):
    epoch_day = (date.fromisoformat(day) - date(1970, 1, 1)).days
    chart = [[epoch_day - 7, epoch_day], [3.84065, chart_value], None, None, "%", 0, []]
    return (f'<table><td>7.19%</td></table><div id="current"><b>Current yield:</b>'
            f'{value}%<span>+2.14 bps</span><div id="timestamp">{stamp}</div></div>'
            f'<script>let pi = {json.dumps(chart)};</script>')


def test_multpl_current_value_and_chart_date_from_same_document():
    result = multpl.parse_earnings_yield(_page(), as_of_date=date(2026, 9, 9))
    assert result["value"] == 3.81  # not the earlier unrelated 7.19%
    assert result["_lineage"]["observation_date"] == "2026-09-08"
    assert result["_lineage"]["fetch_status"] == "ok"
    assert result["_lineage"]["inputs_json"]["date_basis"] == "matching_chart_epoch_day"


@pytest.mark.parametrize("changes", [
    {"stamp": ""}, {"stamp": "4:00 PM EDT, Mon Sep 8"},
    {"stamp": "4:00 PM EDT, Tue Sep 7"},
    {"stamp": "4:00 PM EDT, Tue Sep 8, 2025"},
    {"stamp": "99:99 PM EDT, Tue Sep 8"},
    {"day": "2027-09-08"}, {"chart_value": 4.0},
    {"chart_value": float("nan")}, {"chart_value": True},
])
def test_multpl_unverified_date_does_not_drop_value_or_invent_today(changes):
    result = multpl.parse_earnings_yield(_page(**changes), as_of_date=date(2026, 9, 9))
    assert result["value"] == 3.81
    assert result["_lineage"]["observation_date"] is None
    assert result["_lineage"]["fetch_status"] == "degraded"


@pytest.mark.parametrize("html", [
    '<table><td>7.19%</td></table>', _page() + _page(),
    _page(value="0"), _page(value="31"), _page(value="nan"),
])
def test_multpl_missing_or_invalid_current_value_never_uses_other_percent(html):
    assert multpl.parse_earnings_yield(html) is None


def test_multpl_missing_chart_keeps_unknown_date():
    result = multpl.parse_earnings_yield(_page().split("<script>")[0])
    assert result["value"] == 3.81
    assert result["_lineage"]["observation_date"] is None


def test_multpl_year_rollover_comes_from_chart_not_collection_year():
    result = multpl.parse_earnings_yield(
        _page(day="2025-12-31", stamp="4:00 PM EST, Wed Dec 31"),
        as_of_date=date(2026, 1, 2))
    assert result["_lineage"]["observation_date"] == "2025-12-31"


def test_multpl_fetch_all_uses_one_response_for_value_and_date(monkeypatch):
    calls = []
    def fetch(*args, **kwargs):
        calls.append(args)
        return SimpleNamespace(text=_page(), raise_for_status=lambda: None)
    monkeypatch.setattr(multpl.requests, "get", fetch)
    result = multpl.fetch_all()
    assert len(calls) == 1
    assert result["SP500_EARNINGS_YIELD"] == 3.81
    assert result["_lineage"]["SP500_EARNINGS_YIELD"]["observation_date"] == "2026-09-08"


def _meta(observation="2026-09-08", status="ok"):
    return {"source": "fixture", "observation_date": observation,
            "fetch_status": status, "run_id": "fixture", "retrieved_at": "2026-09-09"}


@pytest.mark.parametrize("missing", [None, "invalid", "2026-09-10", "20260908"])
def test_partial_or_invalid_derived_dates_are_not_full_observation_evidence(missing):
    result = ca._build_indicator_lineage("2026-09-09", {}, {
        "SP500_EARNINGS_YIELD": {"price": 3.81, "_lineage": _meta(missing)},
        "TNX": {"price": 4, "_lineage": _meta()},
    }, {}, {}, {"SP500_EARNINGS_YIELD", "TNX", "ERP"})
    assert result["ERP"]["observation_date"] is None
    assert result["ERP"]["fetch_status"] == "degraded"


def test_synthetic_portfolio_ratio_cannot_shadow_derived_metadata():
    result = ca._build_indicator_lineage("2026-09-09", {}, {}, {
        "RSP": {"price": 180, "price_asof": "2026-09-04"},
        "SPY": {"price": 600, "price_asof": "2026-09-08"},
        "RSP_SPY_RATIO": {"price": 30.0, "daily": None},
    }, {}, {"RSP_SPY_RATIO"})
    assert result["RSP_SPY_RATIO"]["source"] == "derived"
    assert result["RSP_SPY_RATIO"]["observation_date"] == "2026-09-04"
    assert result["RSP_SPY_RATIO"]["fetch_status"] == "ok"


def _save_ratio(day, value, *, verified=True):
    database.save_market_indicator_rows([(day, "RSP_SPY_RATIO", value)],
        run_id="fixture", retrieved_at=day, lineage={"RSP_SPY_RATIO":
            _meta(day if verified else None, "ok" if verified else "degraded")})


@pytest.mark.parametrize("current_month_value", [None, 0.31, 0.33])
def test_monthly_change_anchor_is_stable_across_same_month_recollections(temp_db, current_month_value):
    _save_ratio("2026-06-25", 0.29)
    _save_ratio("2026-06-30", 0.30)
    _save_ratio("2026-07-31", 0.31)
    _save_ratio("2026-08-31", 0.32)
    if current_month_value is not None:
        _save_ratio("2026-09-08", current_month_value)
    with temp_db.conn() as con:
        queries = []
        con.set_trace_callback(queries.append)
        result = ca._monthly_change_observation(con, "RSP_SPY_RATIO", 0.33, _meta(), 3, "2026-09-09")
    assert result["price"] == 10.0
    assert result["_lineage"]["inputs_json"]["anchor_month"] == "2026-06"
    assert result["_lineage"]["inputs_json"]["base"]["materialization_date"] == "2026-06-30"
    assert result["_lineage"]["observation_date"] == "2026-09-08"
    assert result["_lineage"]["fetch_status"] == "ok"
    assert len(queries) == 1 and queries[0].strip().startswith("SELECT")


def test_monthly_change_missing_anchor_never_substitutes_adjacent_month(temp_db):
    _save_ratio("2026-05-31", 0.30)
    _save_ratio("2026-07-31", 0.31)
    with temp_db.conn() as con:
        assert ca._monthly_change_observation(con, "RSP_SPY_RATIO", 0.33, _meta(), 3, "2026-09-09") is None


def test_monthly_change_historical_unknown_date_remains_degraded(temp_db):
    _save_ratio("2026-06-30", 0.30, verified=False)
    with temp_db.conn() as con:
        result = ca._monthly_change_observation(con, "RSP_SPY_RATIO", 0.33, _meta(), 3, "2026-09-09")
    assert result["price"] == 10.0
    assert result["_lineage"]["observation_date"] is None
    assert result["_lineage"]["fetch_status"] == "degraded"


def test_month_anchor_year_rollover(temp_db):
    _save_ratio("2025-10-31", 0.30)
    with temp_db.conn() as con:
        result = ca._monthly_change_observation(con, "RSP_SPY_RATIO", 0.33,
            _meta("2026-01-05"), 3, "2026-01-06")
    assert result["price"] == 10.0
    assert result["_lineage"]["inputs_json"]["anchor_month"] == "2025-10"


def _execute_collection_statement(fragment, scope):
    body = ast.parse(inspect.getsource(ca._collect_all_body)).body[0].body
    node = next(node for node in body if fragment in ast.unparse(node))
    exec(compile(ast.Module(body=[node], type_ignores=[]), "<collection wiring>", "exec"), scope)


def test_real_multpl_collection_statement_preserves_metadata(monkeypatch):
    observation = multpl.parse_earnings_yield(_page())
    monkeypatch.setattr(multpl, "fetch_all", lambda: {
        "SP500_EARNINGS_YIELD": observation["value"],
        "_lineage": {"SP500_EARNINGS_YIELD": observation["_lineage"]}})
    scope = {"_cr": ca.CollectResult(), "yahoo_data": {}, "tnx": 4.0}
    _execute_collection_statement("from collectors.multpl import", scope)
    result = ca._build_indicator_lineage("2026-09-09", {}, {
        **scope["yahoo_data"], "TNX": {"price": 4, "_lineage": _meta()},
    }, {}, {}, {"SP500_EARNINGS_YIELD", "ERP"})
    assert scope["yahoo_data"]["ERP"]["price"] == -0.19
    assert result["SP500_EARNINGS_YIELD"]["observation_date"] == "2026-09-08"
    assert result["ERP"]["fetch_status"] == "ok"


def test_multpl_failure_is_visible_in_collection_and_korean_source_list(monkeypatch):
    from analyzers.system_health import collection_run_details
    monkeypatch.setattr(multpl, "fetch_all", lambda: {"SP500_EARNINGS_YIELD": None})
    scope = {"_cr": ca.CollectResult(), "yahoo_data": {}, "tnx": 4.0}
    _execute_collection_statement("from collectors.multpl import", scope)
    assert scope["_cr"].status == "degraded"
    assert "ERP" not in scope["yahoo_data"]
    details = collection_run_details("fixture", list(scope["_cr"].missing_keys), [])
    assert details["missing_sources"][0]["stage_label"] == "이익수익률 원천"
    assert details["missing_sources"][0]["label"] == "S&P 500 이익수익률"


def test_real_rsp_collection_statement_uses_anchored_evidence(temp_db):
    _save_ratio("2026-06-30", 0.30)
    _save_ratio("2026-09-08", 0.32)
    scope = {"rsp_p": 198, "spy_p": 600, "yahoo_data": {}, "today": "2026-09-09",
        "portfolio_data": {"RSP": {"price": 198, "price_asof": "2026-09-08"},
                           "SPY": {"price": 600, "price_asof": "2026-09-08"},
                           "RSP_SPY_RATIO": {"price": 33, "daily": None}},
        "identity": SimpleNamespace(run_id="fixture_current"), "_retrieved_at": "2026-09-09",
        "get_connection": temp_db.conn, "_build_indicator_lineage": ca._build_indicator_lineage,
        "_monthly_change_observation": ca._monthly_change_observation}
    _execute_collection_statement("if rsp_p and spy_p:", scope)
    change = scope["yahoo_data"]["RSP_SPY_3M_CHANGE"]
    assert change["price"] == 10.0
    assert change["_lineage"]["fetch_status"] == "ok"
    assert change["_lineage"]["inputs_json"]["current"]["run_id"] == "fixture_current"

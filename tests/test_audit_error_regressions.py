"""Phase 83: production incidents reproduced without live APIs or the shared DB."""
import ast
from pathlib import Path

import pytest
import requests

from analyzers.cash_accounting import build_cash_accounting_for_market_values
from analyzers.execution_planner import parse_trade_intent

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("cash", [-100, None, float("nan"), float("inf")])
def test_invalid_cash_cannot_publish_valid_denominator(cash):
    view = build_cash_accounting_for_market_values(
        {"QLD": 900}, portfolio_date="2026-09-08", reconciliation={},
        evidence={"ledger_cash_usd": cash, "latest_cash_event": None})
    assert view["status"]["accounting_ready"] is False
    assert view["accounting"]["valid"] is False
    assert view["accounting"]["total_value_usd"] is None
    assert view["accounting"]["weights_pct"] == {}
    assert view["cash_equiv"]["valid"] is False
    assert view["cash_equiv_weight_pct"] is None


@pytest.mark.parametrize("cash", [0, 100])
def test_valid_cash_including_zero_keeps_single_authority(cash):
    view = build_cash_accounting_for_market_values(
        {"QLD": 900}, portfolio_date="2026-09-08", reconciliation={},
        evidence={"ledger_cash_usd": cash, "latest_cash_event": None})
    assert view["accounting"]["valid"]
    assert view["accounting"]["total_value_usd"] == 900 + cash


@pytest.mark.parametrize("text", [
    "M1 전환 QQQM 신규 자금 100만원 보유 현금은 사용하지 말고",
    "M1 전환 QQQM 보유 현금 포함하지 마",
    "M1 전환 QQQM 보유 현금은 안 쓸게",
    "M1 전환 QQQM 보유 현금 사용 여부는 아직 미정",
    "M1 전환 QQQM 보유 현금 사용하면 어떨까",
])
def test_cash_negation_or_uncertainty_is_not_opt_in(text):
    assert parse_trade_intent(text)["include_settled_cash"] is False


@pytest.mark.parametrize("text", [
    "딥바이 선발대는 아직 체결하지 않았고 20일선 안착 확인도 안 됐어",
    "딥바이 선발대 미체결, 20일선 미확인, 60일선 미확인",
    "딥바이 선발대 체결 여부 미정, 20일선 확인 여부 미정",
    "딥바이 선발대가 체결되면 20일선 안착하면",
    "딥바이 선발대 체결 전, 20일선 확인 전",
    "딥바이 선발대 체결 완료가 아니고 20일선 확인도 아니야",
])
def test_unconfirmed_deep_buy_conditions_do_not_become_facts(text):
    intent = parse_trade_intent(text)
    assert not intent["scout_executed"]
    assert not intent["sma20_confirmed"]
    assert not intent["sma60_confirmed"]


def test_positive_conditions_and_separate_negative_clauses():
    intent = parse_trade_intent(
        "딥바이 QQQM 선발대 이미 체결 완료. 20일선 3거래일 안착 확인. 60일선은 아직 확인 안 됐어")
    assert intent["scout_executed"] is True
    assert intent["sma20_confirmed"] is True
    assert intent["sma60_confirmed"] is False
    assert parse_trade_intent(
        "M1 전환 QQQM 신규 자금 100만원과 보유 현금 포함")["include_settled_cash"] is True


def test_ask_m1_passes_cash_selection_to_actual_calculator():
    tree = ast.parse((ROOT / "pages/09_ask.py").read_text(encoding="utf-8-sig"))
    calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
             and isinstance(node.func, ast.Name) and node.func.id == "_plan_m1_transition"]
    assert calls
    for call in calls:
        assert "include_settled_cash" in {kw.arg for kw in call.keywords}


@pytest.mark.parametrize("status", [400, 403, 429, 500])
def test_precision_api_error_never_returns_key(status):
    tree = ast.parse((ROOT / "pages/07_ai_analysis.py").read_text(encoding="utf-8-sig"))
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_call_ai")
    captured = {}
    class FakeRequests:
        exceptions = requests.exceptions
        @staticmethod
        def post(url, **kwargs):
            captured.update(url=url, kwargs=kwargs)
            response = requests.Response()
            response.status_code = status
            response.url = url
            return response
    from secret_redaction import redact_secrets
    scope = {
        "_DEFAULT_API_MODEL": "g", "_OPENAI_MODELS": [], "_GEMINI_MODELS": ["g"],
        "_GEMINI_ID_MAP": {"g": "fake"}, "GEMINI_API_KEY": "test-private-key",
        "OPENAI_API_KEY": None, "ANTHROPIC_API_KEY": None,
        "_gemini_gen_cfg": lambda _: {}, "requests": FakeRequests,
        "redact_secrets": redact_secrets,
    }
    exec(compile(ast.Module(body=[fn], type_ignores=[]), "api-probe", "exec"), scope)
    answer = scope["_call_ai"]("system", "user", "g")
    assert "test-private-key" not in answer
    assert "test-private-key" not in captured["url"]
    assert captured["kwargs"]["headers"]["x-goog-api-key"] == "test-private-key"


def test_tax_button_does_not_generate_unverified_tlh_with_ai():
    tree = ast.parse((ROOT / "pages/07_ai_analysis.py").read_text(encoding="utf-8-sig"))
    branch = next(n for n in ast.walk(tree) if isinstance(n, ast.If)
                  and isinstance(n.test, ast.Call)
                  and any(k.arg == "key" and isinstance(k.value, ast.Constant)
                          and k.value.value == "btn_tax" for k in n.test.keywords))
    called = [n.func.id for n in ast.walk(branch)
              if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)]
    assert "_call_claude" not in called
    assert "render_tax_review" in called


@pytest.mark.parametrize("mutation", ["set", "delete"])
def test_checkpoint_change_rejects_inflight_old_portfolio(temp_db, mutation):
    import database as db
    from analyzers import position_checkpoint as pc
    day = "2026-08-25"
    assert pc.set_checkpoint("QLD", day, 10, cost_usd=100)
    revision = db.get_trade_revision()
    rows = [{"ticker": "QLD", "shares": 10, "current_price": 100,
             "market_value_usd": 1000, "weight_pct": 100}]
    holdings = [{"ticker": "QLD", "weight_pct": 100}]
    assert db.publish_portfolio_snapshot(day, rows, holdings,
        source_revision=revision, expected_revision=revision)["status"] == "complete"
    if mutation == "set":
        assert pc.set_checkpoint("QLD", day, 20, cost_usd=100)
    else:
        assert pc.delete_checkpoint("QLD", day)
    assert db.get_trade_revision() == revision + 1
    result = db.publish_portfolio_snapshot(day, rows, holdings,
        source_revision=revision, expected_revision=revision)
    assert result["status"] == "trade_revision_changed"
    with temp_db.conn() as con:
        assert con.execute("SELECT dirty_since FROM portfolio_snapshot_meta").fetchone()[0]
        assert con.execute("SELECT shares FROM portfolio_daily_state").fetchone()[0] == 10


def test_negative_cash_blocks_actual_snapshot_publisher(temp_db):
    from analyzers.portfolio_state import auto_snapshot_portfolio_state
    with temp_db.conn() as con:
        con.executemany(
            "INSERT INTO trades(date,ticker,action,quantity,price,amount_krw) VALUES(?,?,?,?,?,?)",
            [("2026-08-25", "QLD", "BUY", 9, 100, 1200000),
             ("2026-08-25", "CASH", "SELL", 100, 1, 140000)])
    result = auto_snapshot_portfolio_state("2026-08-25", verbose=False,
        allow_network=False, price_overrides={"QLD": (100, "2026-08-25")})
    assert result["status"] == "partial"
    assert temp_db.count("portfolio_daily_state") == 0


@pytest.mark.parametrize("secret_text", [
    "https://host/?key=private-value&series=GDP",
    "api_key=private-value&series=GDP", "x-goog-api-key: private-value",
    "Authorization: Bearer private-value", '{"token": "private-value"}',
])
def test_display_redaction_covers_urls_and_headers(secret_text):
    from secret_redaction import redact_secrets
    assert "private-value" not in redact_secrets(secret_text)


def test_known_secret_encoded_and_bare_are_masked():
    from secret_redaction import redact_secrets
    assert "a%2Fb%2Bc" not in redact_secrets("a%2Fb%2Bc a/b+c", ("a/b+c",))
    assert "a/b+c" not in redact_secrets("a%2Fb%2Bc a/b+c", ("a/b+c",))


@pytest.mark.parametrize("estimate, expected", [
    ({}, "확인 불가"),
    ({"tax_status": "UNAVAILABLE", "known_gain_krw": 0}, "확인 불가"),
    ({"tax_status": "PARTIAL_INTERNAL_ESTIMATE", "known_gain_krw": 12500}, "12,500원"),
    ({"tax_status": "COMPLETE_INTERNAL_ESTIMATE", "known_gain_krw": float("nan")}, "확인 불가"),
])
def test_tax_review_never_promotes_missing_cost_evidence(estimate, expected):
    from advisor.tax_review import render_tax_review
    text = render_tax_review(estimate, 2026)
    assert expected in text
    assert "TLH 후보·절세액 산출 보류" in text
    assert "세무 신고용 확정 손익·세액이 아닙니다" in text

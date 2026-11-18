from streamlit.testing.v1 import AppTest


JUDGMENT = {
    "state": "READY",
    "observed_at": "2026-11-18T11:20:00+00:00",
    "policy_as_of": "2026-11-18",
    "portfolio_as_of": "2026-11-18",
    "price_as_of": "2026-11-17",
    "policy_version": "adaptive_growth_v2",
    "basis_label": "현금 포함 원장 평가액 기준 비중",
    "reason": None,
    "qld_limit_pct": 15.0,
    "risk_buys_blocked": True,
    "blocked_buy_tickers": ["QLD"],
    "control_reasons": ["QQQ 120일선 훼손"],
    "rows": [{"ticker": "QLD", "current_pct": 26.34, "limit_pct": 15.0,
              "action": "REVIEW_TRIM_TO_SOFT_MAX", "reason": "실효 상한 초과폭 확인"}],
}


def _trim_app(judgment):
    from ui.portfolio_trim_panel import render_portfolio_trim

    render_portfolio_trim(judgment)


def test_streamlit_uses_shared_trim_values_and_provenance():
    app = AppTest.from_function(_trim_app, args=(JUDGMENT,)).run()
    assert not app.exception
    assert app.dataframe[0].value.to_dict(orient="records") == [{
        "종목": "QLD", "정책 비중": "26.34%", "실효 상한": "15%",
        "판단": "즉시 축소 검토", "근거": "실효 상한 초과폭 확인",
    }]
    captions = "\n".join(item.value for item in app.caption)
    assert "2026-11-18 20:20 KST" in captions
    assert JUDGMENT["basis_label"] in captions
    assert JUDGMENT["control_reasons"][0] in captions


def test_unavailable_judgment_withholds_stale_trim_rows():
    judgment = dict(JUDGMENT, state="UNAVAILABLE", reason="완료 QQQ 세션 확인 필요")
    app = AppTest.from_function(_trim_app, args=(judgment,)).run()
    assert not app.exception
    assert not app.dataframe
    assert app.warning[0].value == judgment["reason"]

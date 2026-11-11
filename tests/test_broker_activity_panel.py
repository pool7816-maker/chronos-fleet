"""The main activity view reads verified broker rows separately from the ledger."""
from collections import Counter

from streamlit.testing.v1 import AppTest

from broker_collection_review import _snapshot_rows
from ui import broker_activity_panel as panel


def test_holding_valuation_preserves_currency_and_requires_documented_market_identity():
    meritz = {
        "ovrs_stck_symb_iscd": "BRK.B", "iscd": "BRK.B.NY", "ovrs_exch_vndr_idno": "0321",
        "crcd": "USD", "rmnd_dqty": "3", "frcr_vltn_amt": "50", "avrg_unpr": "15",
    }
    source = {"raw_pages": [{"data": {"data": [meritz, {**meritz, "iscd": "OTHER.NY"}]}}]}
    first, second = _snapshot_rows("meritz.holdings", source, include_valuation=True)
    assert first["symbol"] == "BRK.B" and first["market"] == "US"
    assert first["currency"] == "USD" and first["market_value"] == "50" and first["price"] is None
    assert second["market"] == "MZ-0321"
    assert set(_snapshot_rows("meritz.holdings", source)[0]) == {"symbol", "currency", "quantity"}

    toss = {"symbol": "005930", "currency": "KRW", "quantity": "2", "marketCountry": "KR",
            "marketValue": {"amount": "300", "purchaseAmount": "250"}, "profitLoss": {"amount": "50"}}
    row, = _snapshot_rows("toss.holdings", {"rows": [toss]}, include_valuation=True)
    assert (row["market"], row["currency"], row["cost"], row["profit_loss"]) == ("KR", "KRW", "250", "50")


def _activity():
    row = {"resource": "meritz.overseas_orders", "kind": "ORDER", "provider": "meritz",
           "source_day": "2026-11-05", "ticker": "ABC", "state": "SOURCE_ONLY",
           "action": "BUY", "quantity": "0.00031", "unit_price": "45", "currency": "USD",
           "amount": "4", "net_amount": None, "amount_krw": None, "cancellation": False}
    dividend = {**row, "resource": "toss.transactions", "kind": "DIVIDEND", "provider": "toss",
                "source_day": "2026-11-09", "state": "NON_TRADE", "net_amount": "2"}
    rp = {**row, "resource": "meritz.transactions", "kind": "RP", "state": "NON_TRADE",
          "source_day": "2026-11-10", "currency": None, "ticker": None, "quantity": None}
    source = [
        row, {**row, "quantity": "0"}, {**row, "quantity": "0", "cancellation": True, "state": "CANCELLATION"},
        {**row, "resource": "toss.closed_orders", "provider": "toss"}, dividend, rp,
        {**row, "resource": "toss.transactions", "kind": "FX", "provider": "toss"},
    ]
    metadata = {"to_date": "2026-11-10", "rollforward": {"status": "CURRENT", "collection_at": "2026-11-11T00:50:00+09:00"},
                "canonical_write": False, "financial_import_allowed": False}
    history = {**metadata, "source_rows": [{**item, "source_index": index} for index, item in enumerate(source)],
               "dividend_review": [{"provider": "toss", "status": "TOSS_NET_POSSIBLE_MATCH"},
                                   {"provider": "ledger", "status": "LEDGER_ONLY"}]}
    fx = {**metadata, "rows": [{"provider": "toss", "direction": "EXCHANGE_OUT", "currency": "KRW",
                               "day": "2026-11-02", "state": "UNPAIRED_CURRENCY_LEG",
                               "amount_fx": None, "net_amount": "100", "amount_krw": "100", "applied_rate": None}]}
    return panel._build_activity(history, fx)


def test_primary_activity_includes_november_rows_and_excludes_duplicate_archived_orders(monkeypatch):
    view = _activity()
    assert Counter(row["kind"] for row in view["rows"]) == {"TRADE": 2, "DIVIDEND": 1, "RP": 1, "FX": 1}
    monkeypatch.setattr(panel, "load_broker_activity", lambda: view)
    at = AppTest.from_string(
        "import streamlit as st\n"
        "from ui.broker_activity_panel import render_broker_activity_panel\n"
        "render_broker_activity_panel(st)\n"
    ).run()
    assert not at.exception
    display = at.dataframe[0].value
    assert list(display["기준일"]) == ["2026-11-10", "2026-11-09", "2026-11-05", "2026-11-05", "2026-11-02"]
    assert "0.00031" in list(display["수량"])
    assert "취소 관측" in list(display["자료 상태"])
    at.selectbox(key="broker_activity_provider").select("toss").run()
    assert set(at.dataframe[0].value["유형"]) == {"배당", "환전"}

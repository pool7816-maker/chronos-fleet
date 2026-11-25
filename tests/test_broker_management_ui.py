"""Verify consolidated broker controls keep their individual read boundaries."""

from pathlib import Path

from streamlit.testing.v1 import AppTest


def _app():
    from ui.broker_management_panel import render_broker_management_panel

    render_broker_management_panel()


def _cash_flow_app():
    from ui.broker_cash_flow_review_panel import render_broker_cash_flow_review_panel

    render_broker_cash_flow_review_panel()


def test_management_keeps_all_broker_controls_and_reads_only_selected_review(monkeypatch):
    from tests.test_broker_review import make_review

    reads = []

    def load_review():
        reads.append("review")
        return make_review()

    def unexpected_read():
        reads.append("other")
        raise AssertionError("Each evidence loader requires its own explicit click")

    monkeypatch.setattr("broker_review_store.load_latest_review", load_review)
    for path in (
        "broker_review_store.load_latest_trade_candidates",
        "broker_rollforward_store.load_latest_fx_review",
        "broker_rollforward_store.load_latest_history_review",
        "broker_collection_review.load_broker_collection_review",
        "server_monitor.read_broker_status",
        "broker_sync_review.load_sync_review",
        "broker_sync_snapshot.load_account_snapshot",
    ):
        monkeypatch.setattr(path, unexpected_read)

    app = AppTest.from_function(_app).run()
    assert not app.exception and not app.error
    assert {button.key for button in app.button} == {
        "broker_review_load", "broker_candidates_load", "broker_fx_review_load",
        "broker_history_reconciliation_load", "broker_collection_monitor_load",
        "broker_collection_load", "broker_sync_load",
    }
    assert reads == []

    app.button(key="broker_review_load").click().run()
    assert not app.exception and not app.error and app.dataframe
    assert reads == ["review"]
    app.run()
    assert not app.exception and not app.error and app.dataframe
    assert reads == ["review"]


def test_management_dividend_report_requires_explicit_review(temp_db, monkeypatch):
    calls = []

    def load():
        calls.append("review")
        return {"status": "READY", "read_only": True, "through_day": "2026-11-18",
                "counts": {"dividend": 0, "existing_overlap": 0, "source_only": 0,
                           "confirmed_usd_net": 0, "confirmed_tax_link": 0, "missing_native_days": 1},
                "dividends": [], "withholding": []}

    monkeypatch.setattr("broker_meritz_dividend_review.load_review", load)
    filename = Path(__file__).resolve().parents[1] / "pages/10_system_health.py"
    app = AppTest.from_file(filename, default_timeout=30).run()
    assert not app.exception
    assert not any(button.key == "meritz_dividend_review_load" for button in app.button)
    app.radio(key="management_view").set_value("broker").run()
    assert not app.exception and calls == []
    app.button(key="meritz_dividend_review_load").click().run()
    assert not app.exception and calls == ["review"]
    assert any("원문을 확인하지 못한 날짜가 1일" in warning.value for warning in app.warning)


def test_management_rp_report_shows_cash_and_reported_interest_only_after_click(temp_db, monkeypatch):
    from broker_meritz_rp_review import INTEREST_KIND_LABELS, INTEREST_STATUS_LABELS, RP_STATUS_LABELS

    ready = {
        "status": "READY", "read_only": True, "through_day": "2026-11-18",
        "counts": {"purchases": 2, "confirmed_debits": 1, "held_purchases": 1,
                   "redemptions": 2, "confirmed_credits": 1, "missing_native_days": 2},
        "rows": [
            {"day": "2026-11-18", "side": "BUY", "status": "DEBIT_CONFIRMED",
             "reported_foreign_amount": "25", "confirmed_debit_usd": "25", "confirmed_credit_usd": None},
            {"day": "2026-11-17", "side": "BUY", "status": "PREDECESSOR_UNVERIFIED",
             "reported_foreign_amount": "15", "confirmed_debit_usd": None, "confirmed_credit_usd": None},
            {"day": "2026-11-16", "side": "REDEEM", "status": "REDEMPTION_UNVERIFIED",
             "reported_foreign_amount": "30", "confirmed_debit_usd": None, "confirmed_credit_usd": None},
            {"day": "2026-11-15", "side": "REDEEM", "status": "CREDIT_CONFIRMED",
             "reported_foreign_amount": "32", "confirmed_debit_usd": None, "confirmed_credit_usd": "32"},
        ],
        "interest_rows": [
            {"day": "2026-11-16", "kind": "RP_REDEMPTION", "reported_foreign_interest": "2",
             "reported_currency": None, "status": "CURRENCY_UNVERIFIED"},
            {"day": "2026-11-15", "kind": "FOREIGN_DEPOSIT", "reported_foreign_interest": "1",
             "reported_currency": "USD", "status": "NET_UNVERIFIED"},
            {"day": "2026-11-14", "kind": "DEPOSIT", "reported_foreign_interest": None,
             "reported_currency": None, "status": "AMOUNT_UNREPORTED"},
        ],
    }
    calls = []

    def load():
        calls.append("rp")
        return ready if len(calls) == 1 else {"status": "UNAVAILABLE"}

    def unexpected_dividend_load():
        raise AssertionError("RP review must not open the dividend review")

    monkeypatch.setattr("broker_meritz_rp_review.load_review", load)
    monkeypatch.setattr("broker_meritz_dividend_review.load_review", unexpected_dividend_load)
    filename = Path(__file__).resolve().parents[1] / "pages/10_system_health.py"
    app = AppTest.from_file(filename, default_timeout=30).run()
    assert not app.exception
    assert not any(button.key == "meritz_rp_review_load" for button in app.button)

    app.session_state["meritz_rp_review"] = {"status": "READY", "counts": {"redemptions": 1}}
    app.radio(key="management_view").set_value("broker").run()
    assert not app.exception and not app.dataframe and calls == []
    app.button(key="meritz_rp_review_load").click().run()
    assert not app.exception and calls == ["rp"]
    assert len(app.dataframe) == 2
    rows = app.dataframe[0].value
    assert rows["확인된 차감액 (USD)"].notna().tolist() == [True, False, False, False]
    assert rows["확인된 환매 입금액 (USD)"].notna().tolist() == [False, False, False, True]
    assert rows["구분"].tolist() == ["매수", "매수", "환매", "환매"]
    assert rows["대사 상태"].tolist() == [
        RP_STATUS_LABELS[code]
        for code in ("DEBIT_CONFIRMED", "PREDECESSOR_UNVERIFIED", "REDEMPTION_UNVERIFIED", "CREDIT_CONFIRMED")
    ]
    interest_rows = app.dataframe[1].value
    assert interest_rows["구분"].tolist() == [
        INTEREST_KIND_LABELS[code] for code in ("RP_REDEMPTION", "FOREIGN_DEPOSIT", "DEPOSIT")
    ]
    assert interest_rows["보고 외화 이자액"].notna().tolist() == [True, True, False]
    assert interest_rows["원문 거래 통화"].tolist() == ["미확인", "USD", "미확인"]
    assert interest_rows["대사 상태"].tolist() == [
        INTEREST_STATUS_LABELS[code]
        for code in ("CURRENCY_UNVERIFIED", "NET_UNVERIFIED", "AMOUNT_UNREPORTED")
    ]
    assert any("이자 순입금과 세금은" in caption.value for caption in app.caption)
    assert any("원문을 확인하지 못한 날짜가 2일" in warning.value for warning in app.warning)

    app.run()
    assert not app.exception and app.dataframe and calls == ["rp"]
    app.button(key="meritz_rp_review_load").click().run()
    assert not app.exception and not app.dataframe and calls == ["rp", "rp"]
    assert any("완료된 메리츠 거래 이력" in warning.value for warning in app.warning)


def test_management_cash_flow_review_displays_evidence_without_automatic_load(temp_db, monkeypatch):
    from broker_cash_flow_review import CLASSIFICATION_LABELS, LEDGER_STATUS_LABELS, SOURCE_STATUS_LABELS

    ready = {
        "status": "READY", "read_only": True, "through_day": "2026-11-19",
        "coverage": [{"provider": "meritz", "through_day": "2026-11-19", "missing_days": 0},
                     {"provider": "toss", "through_day": "2026-11-19", "missing_days": 1}],
        "counts": {"deposits": 1, "withdrawals": 1, "security_transfers": 1,
                   "settled_toss_cash": 1, "meritz_krw_delta_matches": 1,
                   "possible_ledger_matches": 1, "ambiguous_ledger_matches": 0},
        "rows": [
            {"provider": "toss", "day": "2026-11-18", "kind": "WITHDRAWAL", "direction": "OUT",
             "currency": "USD", "reported_amount": "25", "source_status": "TOSS_SETTLED",
             "ledger_status": "POSSIBLE_MATCH", "ledger_candidates": 1,
             "classification": "COUNTERPART_UNVERIFIED"},
            {"provider": "meritz", "day": "2026-11-17", "kind": "DEPOSIT", "direction": "IN",
             "currency": "KRW", "reported_amount": "26000", "source_status": "MERITZ_KRW_DELTA_MATCH",
             "ledger_status": "NOT_COMPARABLE", "ledger_candidates": None,
             "classification": "COUNTERPART_UNVERIFIED"},
            {"provider": "meritz", "day": "2026-11-16", "kind": "TRANSFER", "direction": "OUT",
             "currency": None, "reported_amount": None, "source_status": "SECURITIES_REPORTED",
             "ledger_status": "NOT_COMPARABLE", "ledger_candidates": None, "classification": "SECURITIES_TRANSFER"},
        ],
    }
    calls = []

    def load():
        calls.append("cash_flow")
        return ready if len(calls) == 1 else {"status": "UNAVAILABLE"}

    def unexpected_rp_load():
        raise AssertionError("Cash flow review must not open the RP review")

    monkeypatch.setattr("broker_cash_flow_review.load_review", load)
    monkeypatch.setattr("broker_meritz_rp_review.load_review", unexpected_rp_load)

    filename = Path(__file__).resolve().parents[1] / "pages/10_system_health.py"
    app = AppTest.from_file(filename, default_timeout=30).run()
    assert not app.exception
    assert not any(button.key == "broker_cash_flow_review_load" for button in app.button)

    app.radio(key="management_view").set_value("broker").run()
    assert not app.exception and not app.dataframe and calls == []
    app.button(key="broker_cash_flow_review_load").click().run()
    assert not app.exception and calls == ["cash_flow"] and len(app.dataframe) == 2
    cash = app.dataframe[0].value
    assert cash["방향"].tolist() == ["나감", "들어옴"]
    assert cash["통화"].tolist() == ["USD", "KRW"]
    assert cash["보고 금액"].tolist() == ["25", "26000"]
    assert cash["원천 상태"].tolist() == [
        SOURCE_STATUS_LABELS["TOSS_SETTLED"], SOURCE_STATUS_LABELS["MERITZ_KRW_DELTA_MATCH"],
    ]
    assert cash["원장 대조"].tolist() == [LEDGER_STATUS_LABELS["POSSIBLE_MATCH"], LEDGER_STATUS_LABELS["NOT_COMPARABLE"]]
    assert cash["원장 후보 수"].notna().tolist() == [True, False]
    assert cash["분류 상태"].tolist() == [CLASSIFICATION_LABELS["COUNTERPART_UNVERIFIED"]] * 2
    securities = app.dataframe[1].value
    assert securities["분류 상태"].tolist() == [CLASSIFICATION_LABELS["SECURITIES_TRANSFER"]]
    assert not {"통화", "보고 금액", "원장 대조"} & set(securities.columns)
    assert any("토스 원문을 확인하지 못한 날짜가 1일" in warning.value for warning in app.warning)

    app.run()
    assert not app.exception and len(app.dataframe) == 2 and calls == ["cash_flow"]
    app.button(key="broker_cash_flow_review_load").click().run()
    assert not app.exception and not app.dataframe and calls == ["cash_flow", "cash_flow"]
    assert any("증권사 발행 이력과 기존 원장" in warning.value for warning in app.warning)


def test_cash_flow_review_requires_complete_evidence_for_securities_candidates(monkeypatch):
    from broker_security_movement_review import (
        ACQUISITION_STATUS_LABELS,
        SPLIT_BOOK_STATUS_LABELS,
        SPLIT_VALUE_STATUS_LABELS,
    )

    review = {
        "status": "READY",
        "transfer_pairs": [
            {"ticker": "TEST", "toss_day": "2026-11-17", "meritz_day": "2026-11-18", "quantity": "3.5",
             "acquisition": {"reported_buy_rows": 2, "prior_inbound_rows": 0, "prior_disposal_rows": 1,
                             "quantity_status": "COVERED_IN_OBSERVATIONS"}},
            {"ticker": "NONE", "toss_day": "2026-11-16", "meritz_day": "2026-11-17", "quantity": "2",
             "acquisition": {"reported_buy_rows": 0, "prior_inbound_rows": 1, "prior_disposal_rows": 0,
                             "quantity_status": "NO_REPORTED_BUYS"}},
            {"ticker": "OLD", "toss_day": "2026-11-15", "meritz_day": "2026-11-16", "quantity": "1"},
        ],
        "split_pairs": [
            {"ticker": "SPLT", "day": "2026-11-12", "out_quantity": "10", "in_quantity": "20",
             "source_check": {"value_status": "MATCH", "has_fractional_quantity": False},
             "book": {"before": "OUT_SIDE", "report_day": "IN_SIDE", "later_checkpoint": True}},
            {"ticker": "OLD", "day": "2026-11-11", "out_quantity": "20", "in_quantity": "10"},
            {"ticker": "NEED", "day": "2026-11-10", "out_quantity": "1.5", "in_quantity": "3",
             "source_check": {"value_status": "UNAVAILABLE", "has_fractional_quantity": True},
             "book": {"before": "UNAVAILABLE", "report_day": "NO_POSITION", "later_checkpoint": None}},
        ],
        "counts": {"transfer_candidates": 3, "unpaired_meritz": 1, "unpaired_toss": 2,
                   "split_candidates": 3, "unpaired_split_rows": 1},
    }
    common = {
        "status": "READY", "read_only": True, "through_day": "2026-11-19",
        "coverage": [{"provider": "meritz", "through_day": "2026-11-19", "missing_days": 0},
                     {"provider": "toss", "through_day": "2026-11-19", "missing_days": 0}],
        "counts": {"deposits": 0, "withdrawals": 0, "security_transfers": 0, "settled_toss_cash": 0,
                   "meritz_krw_delta_matches": 0, "possible_ledger_matches": 0, "ambiguous_ledger_matches": 0},
        "rows": [],
    }
    outcomes = iter((
        {**common, "security_review": review},
        {**common, "coverage": [common["coverage"][0], {**common["coverage"][1], "missing_days": 1}],
         "security_review": {**review, "status": "INCOMPLETE", "split_status": "READY"}},
        {**common, "security_review": {**review, "status": "INCOMPLETE"}},
    ))
    monkeypatch.setattr("broker_cash_flow_review.load_review", lambda: next(outcomes))
    app = AppTest.from_function(_cash_flow_app).run()
    assert not app.exception and not app.dataframe

    app.button(key="broker_cash_flow_review_load").click().run()
    assert not app.exception and len(app.dataframe) == 2
    assert [node.value for node in app.markdown if node.value.startswith("**")] == [
        "**증권 대체 연결 후보**", "**액면분할 후보**",
    ]
    transfer = app.dataframe[0].value
    assert transfer[["종목", "토스 기준일", "메리츠 기준일", "수량"]].to_dict(orient="records") == [
        {"종목": "TEST", "토스 기준일": "2026-11-17", "메리츠 기준일": "2026-11-18", "수량": "3.5"},
        {"종목": "NONE", "토스 기준일": "2026-11-16", "메리츠 기준일": "2026-11-17", "수량": "2"},
        {"종목": "OLD", "토스 기준일": "2026-11-15", "메리츠 기준일": "2026-11-16", "수량": "1"},
    ]
    assert transfer["이전 결제 매수"].iloc[:2].tolist() == [2, 0]
    assert transfer["이전 결제 매수"].isna().tolist() == [False, False, True]
    assert transfer["수량 대조"].tolist() == [
        ACQUISITION_STATUS_LABELS["COVERED_IN_OBSERVATIONS"],
        ACQUISITION_STATUS_LABELS["NO_REPORTED_BUYS"],
        "자료 미조회",
    ]
    splits = app.dataframe[1].value
    assert splits[["종목", "원천 기준일", "출고 수량", "입고 수량"]].to_dict(orient="records") == [
        {"종목": "SPLT", "원천 기준일": "2026-11-12", "출고 수량": "10", "입고 수량": "20"},
        {"종목": "OLD", "원천 기준일": "2026-11-11", "출고 수량": "20", "입고 수량": "10"},
        {"종목": "NEED", "원천 기준일": "2026-11-10", "출고 수량": "1.5", "입고 수량": "3"},
    ]
    assert splits["보고 단가×수량"].tolist() == [
        SPLIT_VALUE_STATUS_LABELS["MATCH"], "자료 미조회", SPLIT_VALUE_STATUS_LABELS["UNAVAILABLE"],
    ]
    assert splits["원문 소수점 수량"].tolist() == ["없음", "자료 미조회", "있음"]
    assert splits["장부 수량 (전일 → 당일)"].tolist() == [
        f"{SPLIT_BOOK_STATUS_LABELS['OUT_SIDE']} → {SPLIT_BOOK_STATUS_LABELS['IN_SIDE']}",
        "자료 미조회",
        f"{SPLIT_BOOK_STATUS_LABELS['UNAVAILABLE']} → {SPLIT_BOOK_STATUS_LABELS['NO_POSITION']}",
    ]
    assert splits["후속 보유 기준점"].tolist() == ["있음", "자료 미조회", "미확인"]
    assert any("상대 거래 미확인 메리츠 1건, 토스 2건" in node.value for node in app.caption)
    assert any("취득일·원가·통화가 있는 실제 취득 기록" in node.value for node in app.caption)
    assert any("짝 미확인 원문 1건" in node.value for node in app.caption)
    assert any("취득원가와 단주대금은 별도 증빙" in node.value for node in app.caption)

    app.button(key="broker_cash_flow_review_load").click().run()
    assert not app.exception and len(app.dataframe) == 1
    assert app.dataframe[0].value.equals(splits)
    assert any("증권 대체 후보를 확인하려면 양쪽 증권사" in node.value for node in app.warning)
    assert not any("액면분할 후보를 확인하려면 메리츠" in node.value for node in app.warning)

    app.button(key="broker_cash_flow_review_load").click().run()
    assert not app.exception and not app.dataframe
    assert not any(node.value in {"**증권 대체 연결 후보**", "**액면분할 후보**"} for node in app.markdown)
    assert any("양쪽 증권사의 원문 범위" in node.value for node in app.warning)
    assert any("액면분할 후보를 확인하려면 메리츠" in node.value for node in app.warning)

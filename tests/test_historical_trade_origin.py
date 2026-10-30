import hashlib
import json
import pytest
from analyzers import historical_trade_origin as origin
from legacy_cash_rules import RECONSTRUCTED_BUY_MEMO
from research_observations import ResearchError
from tests.test_account_ledger_review import row


def source(records=None, extra=""):
    values = records or [("2026-10-01", "나스닥", "구매", 1., 100., 1300.)]
    return ("raise RuntimeError('this source must never execute')\nTICKER_MAP = {'나스닥': 'QQQ'}\nRAW_TRADES = " + repr(values) + "\n" + extra).encode()


def parse(raw):
    return origin.parse_import_literals(raw, hashlib.sha256(raw).hexdigest())


def test_literals_only_no_legacy_execution_and_multiset_matching():
    raw = source(records=[("2026-10-01", "나스닥", "구매", 1., 100., 1300.)] * 2)
    parsed = parse(raw)
    assert len(parsed["records"]) == 2 and not parsed["legacy_code_executed"]
    result = origin.compare(raw, hashlib.sha256(raw).hexdigest(), [row(1, "QQQ", "BUY", "source", leg="ASSET")], "2026-10-02")
    assert result["historical_rows_matching_current_exactly"] == 1
    assert result["historical_rows_not_matching_current_exactly"] == 1
    assert not result["broker_original_verified"] and not result["normalization_authorized"]


def test_daily_arithmetic_relation_is_not_initial_capital_or_deposit_timing():
    raw = source()
    cash = row(2, action="BUY", memo=RECONSTRUCTED_BUY_MEMO)
    cash[4] = 100.
    result = origin.compare(raw, hashlib.sha256(raw).hexdigest(), [row(1, "QQQ", "BUY", "asset", leg="ASSET"), cash], "2026-10-02")
    assert result["daily_arithmetic_relations"]["historical"]["daily_buy_gross_equal_within_tolerance"] == 1
    assert result["reconstructed_cash_rows"] == 1
    assert not result["deposit_timing_verified"] and not result["initial_capital_verified"]
    assert not result["reconstruction_generator_identified"]


@pytest.mark.parametrize("extra", ["RAW_TRADES = []", "RAW_TRADES = list()", "TICKER_MAP = call_me()"])
def test_dynamic_or_duplicate_assignments_are_never_evaluated(extra):
    with pytest.raises(ResearchError, match="LITERAL"):
        parse(source(extra=extra))


@pytest.mark.parametrize("record", [
    ("2026-10-01", "나스닥", "알수없음", 1., 100., 1300.),
    ("2026-10-01", "나스닥", "구매", True, 100., 1300.),
    ("bad-date", "나스닥", "구매", 1., 100., 1300.),
    ("2026-10-01", "없는이름", "구매", 1., 100., 1300.),
])
def test_invalid_literal_rows_fail_closed(record):
    with pytest.raises(ResearchError):
        parse(source([record]))


def test_hash_size_and_future_scope(monkeypatch):
    raw = source()
    with pytest.raises(ResearchError, match="HASH"):
        origin.parse_import_literals(raw, "0"*64)
    result = origin.compare(raw, hashlib.sha256(raw).hexdigest(), [row(1)], "2026-09-30")
    assert result["historical_rows"] == result["reconstructed_cash_rows"] == 0
    monkeypatch.setattr(origin, "MAX_SOURCE_BYTES", 1)
    with pytest.raises(ResearchError, match="SIZE"):
        parse(raw)

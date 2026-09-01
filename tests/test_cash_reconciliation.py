from analyzers.cash_reconciliation import (
    business_days_between,
    evaluate_cash_reconciliation,
)


def _recon(date="2026-08-03", observed_at="2026-08-03 10:00:00"):
    return {
        "found": True,
        "valid": True,
        "date": date,
        "observed_at": observed_at,
        "cash_usd": 224.13,
        "cash_krw": 0.0,
        "settled_cash_available_usd": 224.13,
    }


def _evaluate(**kwargs):
    defaults = {
        "reconciliation": _recon(),
        "portfolio_date": "2026-08-04",
        "ledger_cash_usd": 224.13,
        "latest_cash_event": {
            "date": "2026-08-01", "created_at": "2026-08-01 10:00:00"},
    }
    defaults.update(kwargs)
    reconciliation = defaults.pop("reconciliation")
    return evaluate_cash_reconciliation(reconciliation, **defaults)


def test_daily_price_snapshot_carries_cash_without_reentry():
    out = _evaluate(portfolio_date="2026-08-07")
    assert out["status"] == "LEDGER_AUTHORITY"
    assert out["ready"] is True
    assert out["settlement_ready"] is True
    assert out["age_business_days"] == 4
    assert out["reference_status"] == "REFERENCE_MATCHED"


def test_same_day_reconciliation_is_exact():
    out = _evaluate(portfolio_date="2026-08-03")
    assert out["status"] == "LEDGER_AUTHORITY"
    assert out["available_cash_usd"] == 224.13
    assert out["settlement_ready"] is True


def test_cash_event_after_reference_keeps_ledger_authority():
    out = _evaluate(latest_cash_event={
        "date": "2026-08-03", "created_at": "2026-08-03 10:00:01"})
    assert out["status"] == "LEDGER_AUTHORITY"
    assert out["ready"] is True
    assert out["reference_status"] == "REFERENCE_BEFORE_LEDGER_EVENT"


def test_ledger_mismatch_demotes_only_the_old_reference():
    out = _evaluate(ledger_cash_usd=200.0)
    assert out["status"] == "LEDGER_AUTHORITY"
    assert out["available_cash_usd"] == 200.0
    assert out["reference_status"] == "REFERENCE_MISMATCH"
    assert "+24.13" in out["reference_reason"]


def test_fractional_share_rounding_within_five_cents_is_safe():
    out = _evaluate(ledger_cash_usd=224.09996071)
    assert out["status"] == "LEDGER_AUTHORITY"
    assert out["ready"] is True
    assert out["reference_status"] == "REFERENCE_MATCHED"


def test_old_reference_does_not_expire_ledger_cash():
    out = _evaluate(portfolio_date="2026-08-11")
    assert out["age_business_days"] == 6
    assert out["status"] == "LEDGER_AUTHORITY"
    assert out["accounting_ready"] is True
    assert out["settlement_ready"] is True
    assert out["ready"] is True
    assert out["reference_status"] == "REFERENCE_OLD"


def test_migrated_reference_is_audit_only_but_ledger_remains_usable():
    recon = _recon(date="2026-08-03")
    recon.update({
        "confirmation_source": "MIGRATED_REFERENCE",
        "human_confirmed": False,
    })
    out = _evaluate(reconciliation=recon, portfolio_date="2026-08-03")
    assert out["status"] == "LEDGER_AUTHORITY"
    assert out["accounting_ready"] is True
    assert out["settlement_ready"] is True
    assert out["reference_status"] == "REFERENCE_MIGRATED"


def test_invalid_ledger_fails_closed_even_with_valid_reference():
    out = _evaluate(ledger_cash_usd=-1.0)
    assert out["status"] == "INVALID_LEDGER"
    assert out["ready"] is False
    assert out["settlement_ready"] is False


def test_missing_reference_does_not_block_valid_ledger():
    out = _evaluate(reconciliation={"found": False}, ledger_cash_usd=125.5)
    assert out["status"] == "LEDGER_AUTHORITY"
    assert out["available_cash_usd"] == 125.5
    assert out["reference_status"] == "REFERENCE_MISSING"


def test_weekend_does_not_age_cash_confirmation():
    assert business_days_between("2026-08-07", "2026-08-09") == 0

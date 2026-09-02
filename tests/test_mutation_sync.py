from analyzers import mutation_sync


def test_sync_refreshes_policy_only_after_complete_portfolio(monkeypatch):
    calls = []
    monkeypatch.setattr(
        mutation_sync,
        "refresh_portfolio_after_ledger_change",
        lambda *_args, **_kwargs: {"status": "complete", "saved": 3},
    )
    monkeypatch.setattr(
        mutation_sync,
        "refresh_latest_strategy_portfolio_policy",
        lambda: calls.append("policy") or {"updated": True},
    )

    result = mutation_sync.synchronize_portfolio_dependents("2026-08-25")

    assert result["status"] == "complete"
    assert calls == ["policy"]


def test_sync_does_not_hide_incomplete_portfolio(monkeypatch):
    monkeypatch.setattr(
        mutation_sync,
        "refresh_portfolio_after_ledger_change",
        lambda *_args, **_kwargs: {"status": "partial", "saved": 0},
    )
    monkeypatch.setattr(
        mutation_sync,
        "refresh_latest_strategy_portfolio_policy",
        lambda: (_ for _ in ()).throw(AssertionError("must not run")),
    )

    result = mutation_sync.synchronize_portfolio_dependents("2026-08-25")

    assert result["status"] == "partial"
    assert result["reason"] == "PORTFOLIO_REFRESH_INCOMPLETE"


def test_atomic_cash_reweight_skips_duplicate_portfolio_rebuild(monkeypatch):
    monkeypatch.setattr(
        mutation_sync,
        "refresh_portfolio_after_ledger_change",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("must not run")),
    )
    monkeypatch.setattr(
        mutation_sync,
        "refresh_latest_strategy_portfolio_policy",
        lambda: {"updated": True},
    )

    result = mutation_sync.synchronize_portfolio_dependents(
        "2026-08-25",
        portfolio_already_current=True,
        portfolio_source="CASH_DENOMINATOR_REWEIGHTED",
    )

    assert result["status"] == "complete"
    assert result["portfolio"]["source"] == "CASH_DENOMINATOR_REWEIGHTED"


def test_policy_only_mutation_reports_refresh_failure(monkeypatch):
    monkeypatch.setattr(
        mutation_sync,
        "refresh_latest_strategy_portfolio_policy",
        lambda: {"updated": False, "reason": "POLICY_SNAPSHOT_WRITE_FAILED"},
    )

    result = mutation_sync.synchronize_policy_dependents()

    assert result["status"] == "partial"
    assert result["reason"] == "POLICY_SNAPSHOT_WRITE_FAILED"


def test_available_cash_service_syncs_the_exact_committed_date(monkeypatch):
    calls = []
    save_result = {
        "saved": True,
        "as_of_date": "2026-09-02",
        "portfolio_reweighted": True,
        "portfolio_refresh_reason": "CASH_DENOMINATOR_REWEIGHTED",
        "ledger_adjustment_usd": 25.25,
    }
    monkeypatch.setattr(
        mutation_sync,
        "save_available_cash_balance",
        lambda **kwargs: calls.append(("save", kwargs)) or save_result,
    )

    def _sync(changed_date, **kwargs):
        calls.append(("sync", changed_date, kwargs))
        return {"status": "complete", "reason": "PORTFOLIO_AND_POLICY_REFRESHED"}

    monkeypatch.setattr(mutation_sync, "synchronize_portfolio_dependents", _sync)

    result = mutation_sync.save_available_cash_balance_and_sync(
        available_cash_usd=125.25,
        adjustment_type="RECONCILIATION_EXTERNAL",
    )

    assert calls == [
        (
            "save",
            {
                "available_cash_usd": 125.25,
                "adjustment_type": "RECONCILIATION_EXTERNAL",
                "memo": "사용 가능 현금 직접 확인",
            },
        ),
        (
            "sync",
            "2026-09-02",
            {
                "portfolio_already_current": True,
                "portfolio_source": "CASH_DENOMINATOR_REWEIGHTED",
            },
        ),
    ]
    assert result["status"] == "complete"
    assert result["saved"] is True
    assert result["as_of_date"] == "2026-09-02"
    assert result["save_result"] is save_result


def test_available_cash_service_preserves_save_when_sync_is_partial(monkeypatch):
    calls = []
    monkeypatch.setattr(
        mutation_sync,
        "save_available_cash_balance",
        lambda **_kwargs: {
            "saved": True,
            "as_of_date": "2026-09-02",
            "portfolio_reweighted": False,
            "portfolio_refresh_reason": "NO_SAME_DAY_PUBLISHED_SNAPSHOT",
        },
    )

    def _sync(changed_date, **kwargs):
        calls.append((changed_date, kwargs))
        return {
            "status": "partial",
            "reason": "PORTFOLIO_REFRESH_INCOMPLETE",
        }

    monkeypatch.setattr(
        mutation_sync,
        "synchronize_portfolio_dependents",
        _sync,
    )

    result = mutation_sync.save_available_cash_balance_and_sync(
        available_cash_usd=125.25,
    )

    assert result["saved"] is True
    assert result["status"] == "partial"
    assert result["reason"] == "PORTFOLIO_REFRESH_INCOMPLETE"
    assert calls == [(
        "2026-09-02",
        {
            "portfolio_already_current": False,
            "portfolio_source": "NO_SAME_DAY_PUBLISHED_SNAPSHOT",
        },
    )]


def test_available_cash_service_recovers_reweight_failure_with_full_refresh(monkeypatch):
    calls = []
    monkeypatch.setattr(
        mutation_sync,
        "save_available_cash_balance",
        lambda **_kwargs: {
            "saved": True,
            "as_of_date": "2026-09-02",
            "portfolio_reweighted": False,
            "portfolio_refresh_reason": "CASH_DENOMINATOR_REWEIGHT_FAILED",
            "portfolio_refresh_error": "rowset mismatch",
        },
    )

    def _sync(changed_date, **kwargs):
        calls.append((changed_date, kwargs))
        return {
            "status": "complete",
            "reason": "PORTFOLIO_AND_POLICY_REFRESHED",
        }

    monkeypatch.setattr(mutation_sync, "synchronize_portfolio_dependents", _sync)

    result = mutation_sync.save_available_cash_balance_and_sync(
        available_cash_usd=125.25,
    )

    assert result["saved"] is True
    assert result["status"] == "complete"
    assert calls == [(
        "2026-09-02",
        {
            "portfolio_already_current": False,
            "portfolio_source": "CASH_DENOMINATOR_REWEIGHT_FAILED",
        },
    )]


def test_available_cash_service_structures_unexpected_sync_exception(monkeypatch):
    monkeypatch.setattr(
        mutation_sync,
        "save_available_cash_balance",
        lambda **_kwargs: {
            "saved": True,
            "as_of_date": "2026-09-02",
            "portfolio_reweighted": False,
        },
    )
    monkeypatch.setattr(
        mutation_sync,
        "synchronize_portfolio_dependents",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("boom")),
    )

    result = mutation_sync.save_available_cash_balance_and_sync(
        available_cash_usd=125.25,
    )

    assert result["saved"] is True
    assert result["status"] == "partial"
    assert result["reason"] == "DEPENDENT_SYNC_EXCEPTION"
    assert result["sync_result"]["error"] == "boom"


def test_available_cash_service_preserves_real_commit_when_sync_is_partial(
    temp_db,
    monkeypatch,
):
    from database import (
        load_cash_ledger_evidence,
        load_latest_strategy_cash_reconciliation,
    )

    monkeypatch.setattr(
        mutation_sync,
        "synchronize_portfolio_dependents",
        lambda *_args, **_kwargs: {
            "status": "partial",
            "reason": "PORTFOLIO_REFRESH_INCOMPLETE",
        },
    )

    result = mutation_sync.save_available_cash_balance_and_sync(
        available_cash_usd=125.25,
    )

    stored = load_latest_strategy_cash_reconciliation()
    assert result["saved"] is True
    assert result["status"] == "partial"
    assert stored["date"] == result["as_of_date"]
    assert stored["cash_usd"] == 125.25
    assert stored["settled_cash_available_usd"] == 125.25
    assert load_cash_ledger_evidence()["ledger_cash_usd"] == 125.25


def test_available_cash_service_reports_missing_committed_date_as_partial(monkeypatch):
    monkeypatch.setattr(
        mutation_sync,
        "save_available_cash_balance",
        lambda **_kwargs: {
            "saved": True,
            "portfolio_reweighted": False,
        },
    )
    monkeypatch.setattr(
        mutation_sync,
        "synchronize_portfolio_dependents",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("sync must not run without a committed date")),
    )

    result = mutation_sync.save_available_cash_balance_and_sync(
        available_cash_usd=125.25,
    )

    assert result["saved"] is True
    assert result["status"] == "partial"
    assert result["as_of_date"] is None
    assert result["reason"] == "DEPENDENT_SYNC_BLOCKED_MISSING_AS_OF_DATE"


def test_available_cash_service_does_not_sync_when_save_fails(monkeypatch):
    monkeypatch.setattr(
        mutation_sync,
        "save_available_cash_balance",
        lambda **_kwargs: (_ for _ in ()).throw(RuntimeError("save failed")),
    )
    monkeypatch.setattr(
        mutation_sync,
        "synchronize_portfolio_dependents",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("sync must not run")),
    )

    try:
        mutation_sync.save_available_cash_balance_and_sync(
            available_cash_usd=125.25,
        )
    except RuntimeError as exc:
        assert str(exc) == "save failed"
    else:
        raise AssertionError("save failure must propagate")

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

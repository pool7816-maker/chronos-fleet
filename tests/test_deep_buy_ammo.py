import pytest

from analyzers.deep_buy_ammo import (
    build_ammo_snapshot,
    snapshot_hash,
    tranche_budget,
    verify_ammo_snapshot,
)
from database import (
    add_deep_buy_ammo_event,
    close_deep_buy_ammo_cycle,
    get_connection,
    load_active_deep_buy_ammo_cycle,
    save_deep_buy_ammo_cycle,
)


def _snapshot():
    return build_ammo_snapshot(
        cash_equiv_usd=1_000.0,
        defensive_sale_net_usd=500.0,
        as_of_date="2026-08-27",
        portfolio_revision=42,
        cash_reconciliation_date="2026-08-27",
        source_plan_id="plan_test",
        source_plan_hash="abc123",
        evidence={"settled_cash_added_separately": False},
        cycle_id="ammo_cycle_test",
        approved_at="2026-08-27T09:00:00+09:00",
    )


def test_snapshot_fixes_one_denominator_and_requires_plan_for_sale_proceeds():
    snap = _snapshot()
    assert snap["initial_ammo_usd"] == 1_500.0
    assert snap["settled_cash_added_separately"] is False
    assert tranche_budget(snap, "SCOUT") == 600.0
    assert tranche_budget(snap, "MAIN1") == 450.0
    assert tranche_budget(snap, "MAIN2") == 450.0
    assert verify_ammo_snapshot(snap)["valid"] is True
    with pytest.raises(ValueError, match="source_plan_id"):
        build_ammo_snapshot(
            cash_equiv_usd=100, defensive_sale_net_usd=10,
            as_of_date="2026-08-27",
            portfolio_revision=42,
        )

    with pytest.raises(ValueError, match="portfolio_revision"):
        build_ammo_snapshot(
            cash_equiv_usd=100,
            as_of_date="2026-08-27",
        )

    invalid = dict(snap)
    invalid["portfolio_revision"] = None
    invalid["snapshot_hash"] = snapshot_hash(invalid)
    verification = verify_ammo_snapshot(invalid)
    assert verification["valid"] is False
    assert "missing:portfolio_revision" in verification["reasons"]


def test_cycle_persistence_supplement_and_close_keep_initial_hash(temp_db):
    snap = _snapshot()
    con = get_connection()
    try:
        save_deep_buy_ammo_cycle(con, snap)
        add_deep_buy_ammo_event(
            con, cycle_id=snap["cycle_id"],
            event_type="SUPPLEMENTAL_AMMO", amount_usd=250.0,
            evidence={"approved": True},
        )
        con.commit()
    finally:
        con.close()

    loaded = load_active_deep_buy_ammo_cycle()
    assert loaded["initial_ammo_usd"] == 1_500.0
    assert loaded["supplemental_ammo_usd"] == 250.0
    assert loaded["snapshot_hash"] == snap["snapshot_hash"]
    assert verify_ammo_snapshot(loaded)["valid"] is True

    con = get_connection()
    try:
        another = build_ammo_snapshot(
            cash_equiv_usd=100.0, as_of_date="2026-08-27",
            portfolio_revision=42,
            cycle_id="another", approved_at="2026-08-27T10:00:00+09:00",
        )
        with pytest.raises(ValueError, match="이미 활성"):
            save_deep_buy_ammo_cycle(con, another)
        assert close_deep_buy_ammo_cycle(
            con, cycle_id=snap["cycle_id"], reason="CYCLE_COMPLETED")
        con.commit()
    finally:
        con.close()
    assert load_active_deep_buy_ammo_cycle() is None

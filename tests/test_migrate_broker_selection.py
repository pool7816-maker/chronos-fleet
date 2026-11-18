import pytest

from migrate_db import selected_migrations
from schema_migrations import apply_migrations, inspect_schema, SchemaMigrationError


@pytest.fixture
def v14(temp_db):
    from broker_trade_import_schema import STATEMENTS as trade
    from broker_dividend_import_schema import STATEMENTS as dividend
    from broker_toss_trade_schema import STATEMENTS as toss
    from broker_fx_schema import STATEMENTS as fx
    with temp_db.conn() as con:
        for statement in [*reversed(fx), *reversed(toss), *reversed(trade), *reversed(dividend)]:
            parts = statement.split()
            con.execute(f"DROP {parts[1]} {parts[2]}")
        con.execute("DELETE FROM schema_migrations WHERE version IN (15,16,17,18)")
        con.execute("INSERT INTO trades(date,ticker,action,quantity,price) VALUES('2026-11-01','QQQ','BUY',1,10)")
    assert inspect_schema().current_version == 14
    return temp_db


def test_only_trade_extension_leaves_unverified_dividend_extension_pending(v14, monkeypatch):
    backups = []
    monkeypatch.setattr("backup_db.backup_db", lambda: backups.append(True) or "isolated-backup")
    chosen = selected_migrations(inspect_schema(), 16)
    assert [m.version for m in chosen] == [*range(1,15),16]
    assert apply_migrations(migrations=chosen, backup=True).compatible
    status = inspect_schema()
    assert status.compatible and status.current_version == 16 and status.pending_versions == (15,17,18)
    with v14.conn() as con:
        assert con.execute("SELECT ticker,quantity,price FROM trades").fetchall() == [("QQQ",1,10)]
        assert not con.execute("SELECT 1 FROM sqlite_master WHERE name='broker_dividend_day'").fetchone()
    assert backups == [True]


def test_optional_selection_never_weakens_backup_or_missing_financial_schema(v14, monkeypatch):
    monkeypatch.setattr("backup_db.backup_db", lambda: None)
    with pytest.raises(SchemaMigrationError, match="backup failed"):
        apply_migrations(migrations=selected_migrations(inspect_schema(),16), backup=True)
    assert inspect_schema().current_version == 14
    with v14.conn() as con:
        con.execute("DELETE FROM schema_migrations WHERE version=13")
    with pytest.raises(SchemaMigrationError, match="complete v14"):
        selected_migrations(inspect_schema(),16)


def test_unknown_or_non_broker_single_migration_is_rejected(v14):
    for value in (1,14,19,-1):
        with pytest.raises(SchemaMigrationError):
            selected_migrations(inspect_schema(),value)


def test_dividend_extension_can_follow_the_existing_trade_extension(v14,monkeypatch):
    monkeypatch.setattr('backup_db.backup_db',lambda:'isolated-backup')
    apply_migrations(migrations=selected_migrations(inspect_schema(),16),backup=True)
    apply_migrations(migrations=selected_migrations(inspect_schema(),15),backup=True)
    status=inspect_schema()
    assert status.compatible and status.current_version==16 and status.pending_versions==(17,18)
    with v14.conn() as con:
        from broker_trade_import_schema import validate as trade
        from broker_dividend_import_schema import validate as dividend
        assert not trade(con) and not dividend(con)


def test_toss_trade_extension_preserves_legacy_and_prior_migration_signatures(v14,monkeypatch):
    from schema_migrations import MIGRATIONS
    from broker_toss_trade_schema import validate
    frozen={m.version:m.checksum for m in MIGRATIONS if m.version<=16}
    with v14.conn() as con:
        old=con.execute('SELECT version,name,checksum FROM schema_migrations ORDER BY version').fetchall()
    monkeypatch.setattr('backup_db.backup_db',lambda:'isolated-backup')
    apply_migrations(migrations=selected_migrations(inspect_schema(),17),backup=True)
    assert inspect_schema().pending_versions==(15,16,18)
    with v14.conn() as con:
        assert not validate(con) and con.execute('SELECT ticker,quantity,price FROM trades').fetchall()==[('QQQ',1,10)]
        assert con.execute('SELECT version,name,checksum FROM schema_migrations WHERE version<=14 ORDER BY version').fetchall()==old
    assert {m.version:m.checksum for m in MIGRATIONS if m.version<=16}==frozen


def test_fx_extension_is_independent_and_preserves_legacy_and_old_registry(v14,monkeypatch):
    from broker_fx_schema import validate
    with v14.conn() as con:
        old=con.execute('SELECT version,name,checksum FROM schema_migrations ORDER BY version').fetchall()
    monkeypatch.setattr('backup_db.backup_db',lambda:'isolated-backup')
    apply_migrations(migrations=selected_migrations(inspect_schema(),18),backup=True)
    assert inspect_schema().pending_versions==(15,16,17)
    with v14.conn() as con:
        assert not validate(con) and con.execute('SELECT ticker,quantity,price FROM trades').fetchall()==[('QQQ',1,10)]
        assert con.execute('SELECT version,name,checksum FROM schema_migrations WHERE version<=14 ORDER BY version').fetchall()==old

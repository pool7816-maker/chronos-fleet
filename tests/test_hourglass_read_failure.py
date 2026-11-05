"""An unavailable counter must never become evidence for hourglass release."""
import sqlite3

import pytest

from analyzers import regime
from tests.test_cascade_n3_failclosed import _seed_calm


def _counter_failure():
    raise RuntimeError("HOURGLASS_COUNTER_UNAVAILABLE")


@pytest.mark.parametrize("mode", ["create", "release"])
def test_known_hourglass_failure_does_not_call_ammo_or_factor_writers(temp_db, monkeypatch, mode):
    _seed_calm(temp_db)
    temp_db.set_hysteresis("HOURGLASS", "ACTIVE")
    monkeypatch.setattr(regime, "_qqq_sma200_consec_below_days", _counter_failure)
    monkeypatch.setattr(regime, "_judge_macro_light", lambda *args: "yellow" if mode == "create" else "green")
    active = {"id": 7, "light": "yellow", "triggered_date": "2026-11-04", "snap_krw": 100., "memo": "original"}
    monkeypatch.setattr(regime, "get_active_ammo_snapshot", lambda: None if mode == "create" else active)
    writes = []
    monkeypatch.setattr(regime, "save_ammo_snapshot", lambda *a, **k: writes.append("ammo_create"))
    monkeypatch.setattr(regime, "release_ammo_snapshot", lambda *a, **k: writes.append("ammo_release"))
    monkeypatch.setattr(regime, "save_factor_position", lambda *a, **k: writes.append("factor"))
    result = regime.run_regime(save=True)
    assert result["actions_usable"] is False and result["save_ok"] is False
    assert writes == []


@pytest.mark.parametrize("mode", ["create", "release"])
def test_known_failure_preserves_existing_ammo_and_factor_rows(temp_db, monkeypatch, mode):
    import database
    _seed_calm(temp_db)
    temp_db.set_hysteresis("HOURGLASS", "ACTIVE")
    database.save_factor_position("2026-11-04", "QUAL", "2026-11-03", "original fact")
    if mode == "release":
        database.save_ammo_snapshot("yellow", "2026-11-04", "original snapshot")
    with database.db_session() as con:
        before = [con.execute(f"SELECT * FROM {table} ORDER BY rowid").fetchall()
                  for table in ("ammo_snapshot", "factor_position")]
    monkeypatch.setattr(regime, "_qqq_sma200_consec_below_days", _counter_failure)
    monkeypatch.setattr(regime, "_judge_macro_light", lambda *args: "yellow" if mode == "create" else "green")
    result = regime.run_regime(save=True)
    with database.db_session() as con:
        after = [con.execute(f"SELECT * FROM {table} ORDER BY rowid").fetchall()
                 for table in ("ammo_snapshot", "factor_position")]
    assert result["save_ok"] is False and before == after
    assert regime._get_hysteresis("HOURGLASS") == "ACTIVE" and temp_db.count("regime_log") == 0


@pytest.mark.parametrize("mode", ["create", "release"])
def test_normal_counter_keeps_existing_ammo_and_factor_writer_behavior(temp_db, monkeypatch, mode):
    _seed_calm(temp_db)
    monkeypatch.setattr(regime, "_qqq_sma200_consec_below_days", lambda: 0)
    monkeypatch.setattr(regime, "_judge_macro_light", lambda *args: "yellow" if mode == "create" else "green")
    active = {"id": 7, "light": "yellow", "triggered_date": "2026-11-04", "snap_krw": 100., "memo": "original"}
    monkeypatch.setattr(regime, "get_active_ammo_snapshot", lambda: None if mode == "create" else active)
    writes = []
    monkeypatch.setattr(regime, "save_ammo_snapshot", lambda *a, **k: writes.append("ammo_create"))
    monkeypatch.setattr(regime, "release_ammo_snapshot", lambda *a, **k: writes.append("ammo_release"))
    monkeypatch.setattr(regime, "save_factor_position", lambda *a, **k: writes.append("factor"))
    result = regime.run_regime(save=True)
    assert result["actions_usable"] is True and result["save_ok"] is True
    assert writes == ["ammo_" + mode, "factor"]


def test_counter_read_error_blocks_actions_and_preserves_active_state(temp_db, monkeypatch):
    _seed_calm(temp_db)
    temp_db.set_hysteresis("HOURGLASS", "ACTIVE")
    original = regime._qqq_sma200_consec_below_days

    def broken_connection():
        raise sqlite3.OperationalError("PRIVATE_DATABASE_PATH_SENTINEL")

    def unreadable_counter():
        with monkeypatch.context() as patch:
            patch.setattr(regime, "get_connection", broken_connection)
            return original()

    monkeypatch.setattr(regime, "_qqq_sma200_consec_below_days", unreadable_counter)
    result = regime.run_regime(save=True)
    assert result["actions_usable"] is False
    assert "hourglass" in result["degraded_judges"]
    assert result["save_ok"] is False
    assert temp_db.count("regime_log") == 0
    assert regime._get_hysteresis("HOURGLASS") == "ACTIVE"
    assert not any(item.get("action") in {"BUY", "SELL"}
                   for item in result["action_items"] if isinstance(item, dict))


def test_failed_counter_closes_connection_and_hides_error_text(monkeypatch, capsys):
    class BrokenConnection:
        closed = False

        def execute(self, *args):
            raise sqlite3.OperationalError("PRIVATE_DATABASE_PATH_SENTINEL")

        def close(self):
            self.closed = True

    connection = BrokenConnection()
    monkeypatch.setattr(regime, "get_connection", lambda: connection)
    with pytest.raises(RuntimeError, match="HOURGLASS_COUNTER_UNAVAILABLE"):
        regime._qqq_sma200_consec_below_days()
    assert connection.closed
    assert "PRIVATE_DATABASE_PATH_SENTINEL" not in capsys.readouterr().out


@pytest.mark.parametrize("statuses, expected", [
    (["붕괴", "붕괴", "안착", "붕괴"], 2),
    (["안착", "붕괴"], 0),
    ([], 0),
])
def test_successful_counter_semantics_unchanged(monkeypatch, statuses, expected):
    class Connection:
        closed = False

        def execute(self, *args):
            return self

        def fetchall(self):
            return [("2026-11-04", status) for status in statuses]

        def close(self):
            self.closed = True

    connection = Connection()
    monkeypatch.setattr(regime, "get_connection", lambda: connection)
    assert regime._qqq_sma200_consec_below_days() == expected
    assert connection.closed

from datetime import datetime, timedelta, timezone

from advisor.reliability import CODEX_CONTRACT_VERSION, codex_circuit_state


def _record(status: str, completed_at: str, *, contract: str = CODEX_CONTRACT_VERSION):
    return {
        "provider": {
            "provider": "codex_subscription",
            "contract_version": contract,
            "status": status,
        },
        "timing": {"completed_at": completed_at},
    }


def test_recent_failure_opens_circuit_and_stops_identical_automatic_call():
    now = datetime(2026, 8, 11, 12, 0, tzinfo=timezone.utc)
    state = codex_circuit_state([
        _record("TIMEOUT", (now - timedelta(minutes=5)).isoformat()),
    ], now=now)
    assert state.open is True
    assert state.status == "TIMEOUT"


def test_success_after_failure_closes_circuit():
    now = datetime(2026, 8, 11, 12, 0, tzinfo=timezone.utc)
    state = codex_circuit_state([
        _record("TIMEOUT", (now - timedelta(minutes=5)).isoformat()),
        _record("COMPLETED", (now - timedelta(minutes=1)).isoformat()),
    ], now=now)
    assert state.open is False
    assert state.status == "CLOSED_AFTER_SUCCESS"


def test_old_contract_failures_do_not_poison_new_contract():
    now = datetime(2026, 8, 11, 12, 0, tzinfo=timezone.utc)
    state = codex_circuit_state([
        _record("TIMEOUT", (now - timedelta(minutes=1)).isoformat(), contract="old_v2"),
    ], now=now)
    assert state.open is False
    assert state.status == "CLOSED_NO_FAILURE"


def test_cooldown_allows_one_new_user_initiated_trial():
    now = datetime(2026, 8, 11, 12, 0, tzinfo=timezone.utc)
    state = codex_circuit_state([
        _record("TIMEOUT", (now - timedelta(minutes=31)).isoformat()),
    ], now=now)
    assert state.open is False
    assert state.status == "HALF_OPEN_COOLDOWN_COMPLETE"

from copy import deepcopy
from datetime import datetime, timedelta
import json

import pytest

from analyzers import annex_state as annex
from analyzers.regime import _judge_annex_d_4tier
from research_observations import ResearchError, digest


def snapshot(at="2026-09-21T20:03:00+00:00"):
    measures = {"icsa": {"ma4": 220000, "w52_low": 220000},
                "nfci_leverage": {"trigger_count": 0, "release_count": 2},
                "vix_term": {"trigger_count": 0, "release_count": 3},
                "indeed": {"yoy": 0}, "sahm": {"value": .1}, "hy": {"value": 3},
                "move": {"value": 90}, "qqq_sma120": {"trigger_count": 0, "release_count": 10}}
    return {"contract": annex.SNAPSHOT_CONTRACT, "rules_sha256": annex.rules_sha256(),
            "decision_at": at, "source_sha256": digest({"fixture": measures}),
            "source_available_at": "2026-09-21T20:02:00+00:00",
            "quality": dict.fromkeys(annex.SIGNALS, "VALID"), "measurements": measures,
            "price_layer": {"quality": "VALID", "qqq_mdd": -.01}}


GOLDENS = [
    ("icsa", {"ma4": 260000, "w52_low": 220000}, (True, False)),
    ("icsa", {"ma4": 230000, "w52_low": 230000}, (False, True)),
    ("icsa", {"ma4": 240000, "w52_low": 240000}, (False, False)),
    ("icsa", {"ma4": 216000, "w52_low": 200000}, (False, False)),
    ("icsa", {"ma4": 260000, "w52_low": 250000}, (False, False)),
    ("icsa", {"ma4": 239000, "w52_low": 200000}, (False, False)),
    ("nfci_leverage", {"trigger_count": 3, "release_count": 0}, (True, False)),
    ("nfci_leverage", {"trigger_count": 2, "release_count": 0}, (False, False)),
    ("nfci_leverage", {"trigger_count": 0, "release_count": 2}, (False, True)),
    ("nfci_leverage", {"trigger_count": 0, "release_count": 1}, (False, False)),
    ("vix_term", {"trigger_count": 5, "release_count": 0}, (True, False)),
    ("vix_term", {"trigger_count": 4, "release_count": 0}, (False, False)),
    ("vix_term", {"trigger_count": 0, "release_count": 3}, (False, True)),
    ("vix_term", {"trigger_count": 0, "release_count": 2}, (False, False)),
    ("qqq_sma120", {"trigger_count": 5, "release_count": 0}, (True, False)),
    ("qqq_sma120", {"trigger_count": 4, "release_count": 0}, (False, False)),
    ("qqq_sma120", {"trigger_count": 0, "release_count": 10}, (False, True)),
    ("qqq_sma120", {"trigger_count": 0, "release_count": 9}, (False, False)),
    ("indeed", {"yoy": -.1}, (True, False)),
    ("indeed", {"yoy": -.05}, (False, False)),
    ("indeed", {"yoy": -.049}, (False, True)),
    ("sahm", {"value": .5}, (True, False)),
    ("sahm", {"value": .3}, (False, False)),
    ("sahm", {"value": .299}, (False, True)),
    ("hy", {"value": 6}, (True, False)),
    ("hy", {"value": 5}, (False, False)),
    ("hy", {"value": 4.99}, (False, True)),
    ("move", {"value": 130}, (True, False)),
    ("move", {"value": 110}, (False, False)),
    ("move", {"value": 109.99}, (False, True)),
]


@pytest.mark.parametrize("signal,measure,expected", GOLDENS)
def test_methodology_trigger_release_boundary_goldens(signal, measure, expected):
    assert annex.evaluate_predicate(signal, measure) == expected


@pytest.mark.parametrize("active0", [False, True])
@pytest.mark.parametrize("score1", range(5))
@pytest.mark.parametrize("price_breached", [False, True])
def test_all_four_tier_mappings_match_production(active0, score1, price_breached):
    value = snapshot()
    if active0:
        value["measurements"]["icsa"] = {"ma4": 260000, "w52_low": 220000}
        value["measurements"]["nfci_leverage"] = {"trigger_count": 3, "release_count": 0}
    triggered = {"sahm": {"value": .6}, "hy": {"value": 6.1}, "move": {"value": 135},
                 "qqq_sma120": {"trigger_count": 5, "release_count": 0}}
    for signal in annex.SIGNALS[4:4+score1]:
        value["measurements"][signal] = triggered[signal]
    value["price_layer"]["qqq_mdd"] = -.25 if price_breached else -.01
    body = annex.project(None, value)["payload"]
    expected = _judge_annex_d_4tier(int(active0), int(score1 >= 2), score1, price_breached)
    assert body["market_state"] == expected["tier"]
    assert body["single_confirmation_watch"] == expected["single_confirmation_watch"]["active"]
    assert body["layer0_active"] == active0
    assert body["layer1_score"] == score1
    assert body["execution_authority"] is False and body["production_connected"] is False


def test_no_inactive_seed_is_invented_in_neutral_band():
    value = snapshot()
    value["measurements"] = {"icsa": {"ma4": 250000, "w52_low": 240000},
            "nfci_leverage": {"trigger_count": 0, "release_count": 0},
            "vix_term": {"trigger_count": 0, "release_count": 0}, "indeed": {"yoy": -.07},
            "sahm": {"value": .4}, "hy": {"value": 5.5}, "move": {"value": 120},
            "qqq_sma120": {"trigger_count": 0, "release_count": 0}}
    body = annex.project(None, value)["payload"]
    assert set(body["latched"].values()) == {"UNKNOWN"}
    assert body["transitions"] == []
    assert body["market_state"] == "BLOCKED_DATA"


@pytest.mark.parametrize("signal", annex.SIGNALS)
@pytest.mark.parametrize("quality", ["MISSING", "STALE", "GAP", "FAILED"])
def test_data_quality_preserves_last_latch_but_blocks_current_judgment(signal, quality):
    value = snapshot()
    first = annex.project(None, value)
    value = snapshot("2026-09-22T20:03:00+00:00")
    value["quality"][signal], value["measurements"][signal] = quality, None
    second = annex.project(first, value)
    assert second["payload"]["latched"][signal] == "INACTIVE"
    assert second["payload"]["effective"][signal] == "UNKNOWN"
    assert second["payload"]["market_state"] == "BLOCKED_DATA"
    assert second["payload"]["transitions"] == []


def test_missing_data_cannot_release_an_active_state_and_recovery_keeps_it():
    value = snapshot()
    value["measurements"]["hy"]["value"] = 6
    value["measurements"]["move"]["value"] = 130
    first = annex.project(None, value)
    before = deepcopy(first)
    failed = snapshot("2026-09-22T20:03:00+00:00")
    failed["quality"]["hy"], failed["measurements"]["hy"] = "STALE", None
    failed["measurements"]["move"]["value"] = 120
    second = annex.project(first, failed)
    assert first == before
    assert second["payload"]["latched"]["hy"] == "ACTIVE"
    assert second["payload"]["market_state"] == "BLOCKED_DATA"
    recovered = snapshot("2026-09-23T20:03:00+00:00")
    recovered["measurements"]["hy"]["value"] = 5.5
    recovered["measurements"]["move"]["value"] = 120
    third = annex.project(second, recovered)
    assert third["payload"]["market_state"] == "Red"
    assert third["payload"]["latched"]["hy"] == "ACTIVE"


def test_same_input_same_cutoff_is_idempotent_but_revision_conflict_is_rejected():
    value = snapshot()
    first = annex.project(None, value)
    assert annex.project(first, value) == first
    changed = deepcopy(value)
    changed["measurements"]["hy"]["value"] = 6
    with pytest.raises(ResearchError, match="SAME_CUTOFF_CONFLICT"):
        annex.project(first, changed)
    backwards = snapshot("2026-09-20T20:03:00+00:00")
    backwards["source_available_at"] = "2026-09-20T20:02:00+00:00"
    with pytest.raises(ResearchError, match="OUT_OF_ORDER"):
        annex.project(first, backwards)


def test_100_recalculations_do_not_turn_two_week_evidence_into_three():
    first_input = snapshot()
    previous = annex.project(None, first_input)
    value = deepcopy(first_input)
    value["measurements"]["nfci_leverage"] = {"trigger_count": 2, "release_count": 0}
    for n in range(1, 101):
        value["decision_at"] = (datetime.fromisoformat(first_input["decision_at"]) + timedelta(minutes=n)).isoformat()
        previous = annex.project(previous, value)
        assert previous["payload"]["latched"]["nfci_leverage"] == "INACTIVE"
        assert previous["payload"]["transitions"] == []


def test_replay_chain_rejects_rehashed_forged_states():
    one = snapshot()
    one["measurements"]["hy"]["value"] = 6
    first = annex.project(None, one)
    two = snapshot("2026-09-22T20:03:00+00:00")
    two["measurements"]["hy"]["value"] = 5.5
    second = annex.project(first, two)
    entries = [{"snapshot": one, "checkpoint": first}, {"snapshot": two, "checkpoint": second}]
    assert annex.replay_chain(entries) == second
    forged = deepcopy(entries)
    forged[0]["checkpoint"]["payload"]["latched"]["hy"] = "INACTIVE"
    forged[0]["checkpoint"]["payload"]["effective"]["hy"] = "INACTIVE"
    forged[0]["checkpoint"]["sha256"] = digest(forged[0]["checkpoint"]["payload"])
    forged[1]["checkpoint"] = annex.project(forged[0]["checkpoint"], two)
    with pytest.raises(ResearchError, match="CHAIN_MISMATCH"):
        annex.replay_chain(forged)


def test_changed_rule_revision_cannot_silently_reset_checkpoint(monkeypatch):
    previous = annex.project(None, snapshot())
    monkeypatch.setitem(annex.config.LAYER1_THRESHOLDS["sahm"], "trigger", .7)
    with pytest.raises(ResearchError, match="CHECKPOINT_CONTRACT"):
        annex.project(previous, snapshot("2026-09-22T20:03:00+00:00"))


@pytest.mark.parametrize("mutate", [
    lambda s: s.update(source_available_at="2026-09-22T20:03:00+00:00"),
    lambda s: s.update(source_available_at=None),
    lambda s: s["quality"].update(hy="OK"),
    lambda s: s["measurements"].update(hy={"value": float("inf")}),
    lambda s: s["measurements"].update(qqq_sma120={"trigger_count": True, "release_count": 0}),
    lambda s: s["measurements"].update(qqq_sma120={"trigger_count": 5, "release_count": 10}),
    lambda s: s["quality"].update(hy="STALE"),
    lambda s: s["price_layer"].update(quality="GAP"),
    lambda s: s.update(source_sha256="not-a-hash"),
])
def test_malformed_or_future_snapshot_is_rejected(mutate):
    value = snapshot()
    mutate(value)
    with pytest.raises((ResearchError, ValueError)):
        annex.project(None, value)


def test_missing_price_is_blocked_even_when_all_latches_are_known():
    value = snapshot()
    value["price_layer"] = {"quality": "MISSING", "qqq_mdd": None}
    body = annex.project(None, value)["payload"]
    assert set(body["latched"].values()) == {"INACTIVE"}
    assert body["market_state"] == "BLOCKED_DATA"


def test_reducer_does_not_accept_contradictory_or_freeform_state():
    states = dict.fromkeys(annex.SIGNALS, "UNKNOWN")
    with pytest.raises(ResearchError, match="CONTRADICTORY"):
        annex.reduce_latches(states, {"hy": (True, True)})
    with pytest.raises(ResearchError):
        annex.reduce_latches({**states, "hy": "정상 같음"}, {})
    with pytest.raises(ResearchError):
        annex.reduce_latches(states, {"new_custom_signal": (True, False)})


def test_fresh_process_projection_has_no_db_network_or_write_calls():
    import subprocess
    import sys
    from pathlib import Path
    script = """import sys, json
sys.dont_write_bytecode = True
def guard(event, args):
    if event in ('sqlite3.connect', 'socket.__new__', 'socket.connect'):
        raise AssertionError(event)
    if event == 'open':
        mode, flags = args[1], args[2]
        if (isinstance(mode, str) and any(c in mode for c in 'wax+')) or (isinstance(flags, int) and flags & 3):
            raise AssertionError('write open')
sys.addaudithook(guard)
from analyzers.annex_state import project
result = project(None, json.loads(sys.argv[1]))
assert not result['payload']['production_connected']
print(result['payload']['market_state'])
"""
    process = subprocess.run([sys.executable, "-B", "-X", "utf8", "-c", script, json.dumps(snapshot())],
                             cwd=Path(annex.__file__).parent.parent, capture_output=True, text=True, timeout=30)
    assert process.returncode == 0, process.stderr
    assert process.stdout.strip() == "Green"


@pytest.mark.parametrize("today_argument", [None, "TODAY"])
def test_history_read_fallback_cannot_use_default_save_true(monkeypatch, today_argument):
    from datetime import date
    from analyzers import regime
    import database
    calls = []
    targets = []
    monkeypatch.setattr(regime, "kst_today", lambda: date(2026, 10, 2))
    def missing(target):
        targets.append(target)
        return None
    monkeypatch.setattr(database, "load_regime_at", missing)
    def read_only(**kwargs):
        assert kwargs == {"save": False}
        calls.append(kwargs)
        return {"origin": "DB_ONLY_EVALUATION"}
    monkeypatch.setattr(regime, "run_regime", read_only)
    argument = "2026-10-02" if today_argument == "TODAY" else None
    assert regime.get_regime_at(argument) == {"origin": "DB_ONLY_EVALUATION"}
    assert calls == [{"save": False}]
    assert targets == ["2026-10-02"]


def test_stored_or_missing_past_history_never_recalculates(monkeypatch):
    from analyzers import regime
    import database
    def forbidden(*args, **kwargs):
        raise AssertionError("historical read must not evaluate or persist")
    monkeypatch.setattr(regime, "run_regime", forbidden)
    monkeypatch.setattr(regime, "evaluate_regime", forbidden)
    monkeypatch.setattr(database, "load_regime_at", lambda target: None)
    assert regime.get_regime_at("2026-01-01") is None
    monkeypatch.setattr(database, "load_regime_at", lambda target: {"origin": "STORED_HISTORY"})
    assert regime.get_regime_at("2026-01-01", include_quadrant=False) == {"origin": "STORED_HISTORY"}

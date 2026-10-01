from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import io
import json
import socket
import sqlite3

import pytest

import v2_signal_replay as signals
from analyzers import regime
from analyzers.execution_lineage import _is_xnys_session
from research_observations import ResearchError, digest, encode


def record(name, at, value, *, retrieved=None, vintage="synthetic-v1"):
    frequency, unit = signals.SERIES[name]
    close = datetime.fromisoformat(at + "T16:00:00").replace(tzinfo=ZoneInfo("America/New_York")).astimezone(timezone.utc)
    observed = close.isoformat() if frequency == "DAILY" else at + "T00:00:00+00:00"
    released = (close + timedelta(minutes=1)).isoformat() if frequency == "DAILY" else at + "T00:01:00+00:00"
    return {"series": name, "unit": unit, "observation_date": at, "value": value,
            "observed_at": observed, "released_at": released,
            "retrieved_at": retrieved or ((close + timedelta(minutes=2)).isoformat() if frequency == "DAILY" else at + "T00:02:00+00:00"),
            "vintage": vintage, "source_ref": "synthetic fixture; no source authentication"}


@pytest.fixture(scope="module")
def base_records():
    out, current, i = [], date(2025, 8, 18), 0
    while current <= date(2026, 9, 28):
        if _is_xnys_session(current):
            for name, value in (("QQQ_PRICE", 100 + i * .1), ("VIX", 20), ("VIX3M", 24),
                                ("MOVE", 90), ("HY_SPREAD", 3)):
                out.append(record(name, current.isoformat(), value))
            i += 1
        current += timedelta(days=1)
    current = date(2025, 9, 13)
    while current <= date(2026, 9, 26):
        for name, value in (("ICSA", 220000), ("NFCI_LEVERAGE", -.3), ("INDEED_POSTINGS", 100)):
            out.append(record(name, current.isoformat(), value,
                              retrieved=(current + timedelta(days=2)).isoformat() + "T14:01:00+00:00"))
        current += timedelta(days=7)
    for year, months in ((2025, range(9, 13)), (2026, range(1, 10))):
        for month in months:
            out.append(record("SAHM_RULE", date(year, month, 1).isoformat(), .1))
    return out


def spec(records, dates=("2026-09-21", "2026-09-22", "2026-09-23")):
    return {"contract": signals.CONTRACT, "engine_identity": signals.engine_identity(),
            "data_kind": "SYNTHETIC", "availability_model": signals.AVAILABILITY,
            "state_initialization": signals.INITIALIZATION,
            "max_observation_age_days": {"ICSA": 14, "NFCI_LEVERAGE": 14,
                                        "INDEED_POSTINGS": 14, "SAHM_RULE": 65},
            "records": deepcopy(records),
            "decision_at": [at + "T20:03:00+00:00" for at in dates]}


def rows(value):
    return [row["payload"] for row in signals.replay(value)["payload"]["rows"]]


def set_value(value, name, at, amount):
    next(r for r in value["records"] if r["series"] == name and r["observation_date"] == at)["value"] = amount


def test_complete_inputs_green_and_same_production_kernels(base_records, monkeypatch):
    value = spec(base_records)
    before = deepcopy(value)
    result = signals.replay(value)
    assert value == before
    body = result["payload"]["rows"][-1]["payload"]
    assert body["runtime_core"]["market_state"] == "Green"
    assert body["methodology_reference"]["market_state"] == "Green"
    assert set(body["methodology_reference"]["states"].values()) == {"INACTIVE"}
    assert body["signal_differences"] == []
    assert body["runtime_core"]["sma20_confirmed"] and body["runtime_core"]["sma60_confirmed"]
    cutoff = value["decision_at"][-1]
    def weekly(keyword, weeks):
        return [(r["observation_date"], r["value"]) for r in sorted(
            (r for r in value["records"] if r["series"] == keyword and r["retrieved_at"] <= cutoff),
            key=lambda r: r["observation_date"])][-weeks:]
    monkeypatch.setattr(regime, "_get_weekly_history", weekly)
    assert regime._judge_layer0_icsa() == body["layer0"]["icsa"]
    assert regime._judge_layer0_nfci() == body["layer0"]["nfci_leverage"]
    assert regime._judge_layer0_indeed() == body["layer0"]["indeed"]
    assert signals.verify_result(value, result)


def test_release_latch_difference_is_exposed_without_changing_runtime(base_records):
    value = spec(base_records)
    set_value(value, "SAHM_RULE", "2026-09-01", .6)
    value["records"].append(record("SAHM_RULE", "2026-09-01", .4,
                                  retrieved="2026-09-22T15:00:00+00:00", vintage="revision-2"))
    value["records"][-1]["released_at"] = "2026-09-22T14:00:00+00:00"
    value["records"].append(record("SAHM_RULE", "2026-09-01", .29,
                                  retrieved="2026-09-23T15:00:00+00:00", vintage="revision-3"))
    value["records"][-1]["released_at"] = "2026-09-23T14:00:00+00:00"
    body = rows(value)
    assert [r["runtime_core"]["layer1_score"] for r in body] == [1, 0, 0]
    assert [r["methodology_reference"]["layer1_score"] for r in body] == [1, 1, 0]
    assert body[1]["signal_differences"] == ["sahm"]


def test_methodology_red_can_differ_from_runtime_green(base_records):
    value = spec(base_records)
    for name, triggered, neutral in (("HY_SPREAD", 6, 5.5), ("MOVE", 130, 120)):
        set_value(value, name, "2026-09-21", triggered)
        set_value(value, name, "2026-09-22", neutral)
    body = rows(value)
    assert body[0]["runtime_core"]["market_state"] == "Red"
    assert body[1]["runtime_core"]["market_state"] == "Green"
    assert body[1]["methodology_reference"]["market_state"] == "Red"
    assert body[1]["signal_differences"] == ["hy", "move"]


def test_revision_and_future_rows_cannot_rewrite_prefix(base_records):
    value = spec(base_records)
    before = signals.replay(value)
    revised = record("ICSA", "2026-09-19", 400000, retrieved="2026-09-23T15:00:00+00:00",
                     vintage="late-revision")
    revised["released_at"] = "2026-09-23T14:00:00+00:00"
    value["records"].append(revised)
    after = signals.replay(value)
    assert before["payload"]["rows"][:2] == after["payload"]["rows"][:2]
    assert before["payload"]["rows"][2] != after["payload"]["rows"][2]
    prefix = deepcopy(value)
    prefix["records"] = [r for r in prefix["records"] if r["retrieved_at"] <= prefix["decision_at"][0]]
    prefix["decision_at"] = prefix["decision_at"][:1]
    assert signals.replay(prefix)["payload"]["rows"] == after["payload"]["rows"][:1]


def test_public_release_alone_is_not_personal_availability(base_records):
    value = spec(base_records)
    late = next(r for r in value["records"] if r["series"] == "SAHM_RULE" and r["observation_date"] == "2026-09-01")
    late["value"], late["retrieved_at"] = .6, "2026-09-22T15:00:00+00:00"
    body = rows(value)
    assert body[0]["runtime_core"]["layer1_score"] == 0
    assert body[1]["runtime_core"]["layer1_score"] == 1


@pytest.mark.parametrize("series", ["QQQ_PRICE", "VIX", "VIX3M", "MOVE", "HY_SPREAD", "SAHM_RULE",
                                   "ICSA", "NFCI_LEVERAGE", "INDEED_POSTINGS"])
def test_missing_series_is_blocked_data_not_red(base_records, series):
    value = spec(base_records, dates=("2026-09-21",))
    value["records"] = [r for r in value["records"] if r["series"] != series]
    body = rows(value)[0]
    assert not body["runtime_core"]["data_ready"]
    assert body["runtime_core"]["market_state"] == "BLOCKED_DATA"


@pytest.mark.parametrize("series,at", [("QQQ_PRICE", "2026-09-18"), ("VIX", "2026-09-18"),
                                     ("ICSA", "2026-09-05"), ("INDEED_POSTINGS", "2026-09-05")])
def test_missing_period_cannot_certify_persistence(base_records, series, at):
    value = spec(base_records, dates=("2026-09-21",))
    value["records"] = [r for r in value["records"] if (r["series"], r["observation_date"]) != (series, at)]
    body = rows(value)[0]
    assert not body["runtime_core"]["data_ready"]
    if series == "QQQ_PRICE":
        assert not body["runtime_core"]["sma20_confirmed"]


def test_weekly_repeats_and_neutral_value_do_not_count_extra_weeks(base_records):
    value = spec(base_records, dates=("2026-09-21", "2026-09-22", "2026-09-23", "2026-09-24"))
    set_value(value, "NFCI_LEVERAGE", "2026-09-12", .2)
    set_value(value, "NFCI_LEVERAGE", "2026-09-19", .2)
    assert all(r["layer0"]["nfci_leverage"]["triggered"] == 0 for r in rows(value))
    set_value(value, "NFCI_LEVERAGE", "2026-09-05", .2)
    body = rows(value)
    assert all(r["layer0"]["nfci_leverage"]["triggered"] == 1 for r in body)


def test_qqq_methodology_requires_five_days_and_ten_to_release(base_records):
    value = spec(base_records, dates=("2026-09-21", "2026-09-22"))
    for at in ("2026-09-15", "2026-09-16", "2026-09-17", "2026-09-18", "2026-09-21"):
        set_value(value, "QQQ_PRICE", at, 110)
    set_value(value, "QQQ_PRICE", "2026-09-22", 140)
    body = rows(value)
    assert body[0]["methodology_reference"]["states"]["qqq_sma120"] == "ACTIVE"
    assert body[1]["layer1"]["qqq_sma120"]["triggered"] == 0
    assert body[1]["methodology_reference"]["states"]["qqq_sma120"] == "ACTIVE"
    assert "qqq_sma120" in body[1]["signal_differences"]


def test_holiday_is_not_counted_and_continuous_sessions_still_count():
    hist = [{"observation_date": at, "value": .9} for at in ("2026-09-04", "2026-09-08", "2026-09-09")]
    assert signals._streak(hist, lambda v: v < 1) == 3
    assert signals._streak(hist[::2], lambda v: v < 1) == 1


@pytest.mark.parametrize("field,new", [
    ("unit", "USD_ADJUSTED_CLOSE"), ("value", True), ("value", float("inf")), ("value", 0),
    ("observed_at", "2026-09-21T19:00:00+00:00"),
    ("released_at", "2026-09-21T19:59:00+00:00"), ("retrieved_at", "2026-09-21T20:00:00+00:00"),
    ("observation_date", "2026-09-20"), ("vintage", ""), ("source_ref", "")])
def test_bad_price_lineage_or_value_fails_closed(base_records, field, new):
    value = spec(base_records, dates=("2026-09-21",))
    r = next(r for r in value["records"] if r["series"] == "QQQ_PRICE" and r["observation_date"] == "2026-09-21")
    r[field] = new
    with pytest.raises((ResearchError, ValueError)):
        signals.replay(value)


def test_ambiguous_duplicate_revision_and_week_fail(base_records):
    value = spec(base_records, dates=("2026-09-21",))
    value["records"].append(deepcopy(value["records"][0]))
    with pytest.raises(ResearchError, match="DUPLICATE"):
        signals.replay(value)
    value = spec(base_records, dates=("2026-09-21",))
    value["records"].append(record("ICSA", "2026-09-18", 220000))
    with pytest.raises(ResearchError, match="MULTIPLE_PERIOD"):
        signals.replay(value)


def test_unknown_seed_and_declared_age_limits_are_visible(base_records):
    value = spec([], dates=("2026-09-21",))
    body = rows(value)[0]
    assert set(body["methodology_reference"]["states"].values()) == {"UNKNOWN"}
    value = spec(base_records, dates=("2026-09-21",))
    value["max_observation_age_days"]["ICSA"] = 0
    assert "ICSA:DECLARED_AGE_LIMIT_EXCEEDED" in rows(value)[0]["coverage_issues"]


def test_result_recompute_rejects_self_consistent_forgery(base_records):
    value = spec(base_records, dates=("2026-09-21",))
    result = signals.replay(value)
    result["payload"]["rows"][0]["payload"]["runtime_core"]["layer1_score"] = 4
    result["payload"]["rows"][0]["sha256"] = digest(result["payload"]["rows"][0]["payload"])
    result["sha256"] = digest(result["payload"])
    with pytest.raises(ResearchError, match="MISMATCH"):
        signals.verify_result(value, result)


def test_optional_path_replaces_only_core_features_and_preserves_inputs(base_records):
    import v2_replay as path_engine
    value = spec(base_records)
    frames = []
    for at, following in (("2026-09-21", "2026-09-22"), ("2026-09-22", "2026-09-23"),
                          ("2026-09-23", "2026-09-24")):
        source = {"observed_at": at + "T20:00:00+00:00", "released_at": at + "T20:01:00+00:00",
                  "retrieved_at": at + "T20:02:00+00:00", "vintage": "synthetic", "source_ref": "fixture"}
        frames.append({"decision_at": at + "T20:03:00+00:00", "execution_at": following + "T20:00:00+00:00",
                       "decision_prices": {t: {"value": 100, "source": source} for t in ("QLD", "QQQM")},
                       "execution_prices": {"QLD": 100, "QQQM": 100},
                       "signal_source": source, "contribution_usd": 0, "ammo_approval": None,
                       "signals": {"layer0_active": False, "layer1_score": 4, "qqq_mdd": -.01,
                                   "sma20_confirmed": False, "sma60_confirmed": False, "data_ready": True,
                                   "economic_quadrant": None, "qld_cap_pct": None, "risk_buys_blocked": False,
                                   "blocked_buy_tickers": ["QLD"], "contribution_park_fraction": 0}})
    path = {"contract": path_engine.CONTRACT, "engine_identity": path_engine.engine_identity(),
            "data_kind": "SYNTHETIC", "execution_model": path_engine.EXECUTION_MODEL,
            "price_semantics": path_engine.PRICE_SEMANTICS, "initial": {"cash_usd": 1000, "positions": {}},
            "costs": {"commission_bps": 7, "minimum_commission_usd": 0}, "frames": frames}
    before = deepcopy(path)
    result = signals.replay_with_path(value, path)
    assert path == before
    assert all(frame["signals"]["layer1_score"] == 0 for frame in result["derived_path_spec"]["frames"])
    assert all(frame["signals"]["blocked_buy_tickers"] == ["QLD"] for frame in result["derived_path_spec"]["frames"])
    assert len(result["path_result"]["payload"]["rows"]) == 3
    assert not result["full_v2_control_certified"]
    path["frames"][0]["signals"]["data_ready"] = False
    assert not signals.replay_with_path(value, path)["derived_path_spec"]["frames"][0]["signals"]["data_ready"]
    bad = deepcopy(value)
    bad["decision_at"] = bad["decision_at"][:1]
    with pytest.raises(ResearchError, match="CUTOFFS"):
        signals.replay_with_path(bad, path)


def test_import_and_replay_without_db_network_or_writes(base_records, monkeypatch):
    value = spec(base_records, dates=("2026-09-21",))
    def forbidden(*args, **kwargs):
        raise AssertionError("unexpected DB/network/write")
    monkeypatch.setattr(sqlite3, "connect", forbidden)
    monkeypatch.setattr(socket, "socket", forbidden)
    from pathlib import Path
    original = Path.open
    def safe_open(path, mode="r", *args, **kwargs):
        if any(token in mode for token in ("w", "a", "+", "x")):
            forbidden()
        return original(path, mode, *args, **kwargs)
    monkeypatch.setattr(Path, "open", safe_open)
    assert signals.replay(value)["payload"]["execution_authority"] is False


def test_cli_dry_run_publish_verify_and_no_overwrite(base_records, tmp_path, capsys):
    from replay_v2_signals import main
    source, output = tmp_path / "source.json", tmp_path / "bundle.json"
    source.write_bytes(encode(spec(base_records, dates=("2026-09-21",))))
    assert main(["--input", str(source), "--output", str(output)]) == 0
    assert not output.exists()
    assert json.loads(capsys.readouterr().out)["writes"] is False
    assert main(["--input", str(source), "--output", str(output), "--apply"]) == 0
    original = output.read_bytes()
    assert main(["--input", str(output), "--verify"]) == 0
    assert main(["--input", str(source), "--output", str(output), "--apply"]) == 1
    assert output.read_bytes() == original


def test_kernel_numeric_golden_and_vix_fallback_preserve_runtime(monkeypatch):
    from analyzers.regime_source_kernels import judge_icsa, judge_nfci, judge_indeed
    icsa = [("2025-01-01", 200000)] * 48 + [("2026-01-01", 280000)] * 4
    assert judge_icsa(icsa)["pct_above"] == .4
    assert judge_icsa(icsa)["value"] == 280000 and judge_icsa(icsa)["triggered"] == 1
    assert judge_nfci([("2026-01-01", .1)] * 3)["weeks_above"] == 3
    assert judge_indeed([("2025-01-01", 100)] * 52 + [("2026-01-01", 80)])["yoy_pct"] == -.2
    dates = ["2026-09-14", "2026-09-15", "2026-09-16", "2026-09-17", "2026-09-18"]
    def history(keyword, limit):
        return [] if keyword == "VIX_TERM_RATIO" else [(at, 18 if keyword == "VIX3M" else 20) for at in dates]
    monkeypatch.setattr(regime, "_get_market_history", history)
    result = regime._judge_layer0_vix_term()
    assert result["days_inv"] == 5 and result["triggered"] == 1


@pytest.mark.parametrize("kind", ["FUTURE", "REVERSED", "ENGINE_CHANGED", "AGE_BOOL"])
def test_contract_time_and_threshold_mutation_fail_closed(kind, monkeypatch):
    value = spec([])
    if kind == "FUTURE":
        value["decision_at"] = ["2099-01-01T20:03:00+00:00"]
    elif kind == "REVERSED":
        value["decision_at"].reverse()
    elif kind == "ENGINE_CHANGED":
        monkeypatch.setitem(signals.L1["sahm"], "trigger", .7)
    else:
        value["max_observation_age_days"]["ICSA"] = True
    with pytest.raises(ResearchError):
        signals.replay(value)


def test_nfci_latch_requires_two_distinct_release_weeks():
    records = [record("NFCI_LEVERAGE", at, value) for at, value in
               (("2026-08-29", .2), ("2026-09-05", .2), ("2026-09-12", .2),
                ("2026-09-19", -.3), ("2026-09-26", -.3))]
    body = rows(spec(records, dates=("2026-09-14", "2026-09-21", "2026-09-28")))
    assert [r["methodology_reference"]["states"]["nfci_leverage"] for r in body] == ["ACTIVE", "ACTIVE", "INACTIVE"]


def test_vix_term_latch_requires_three_distinct_release_sessions():
    records = []
    for at in ("2026-09-14", "2026-09-15", "2026-09-16", "2026-09-17", "2026-09-18"):
        records.extend([record("VIX", at, 20), record("VIX3M", at, 18)])
    for at in ("2026-09-21", "2026-09-22", "2026-09-23"):
        records.extend([record("VIX", at, 20), record("VIX3M", at, 22)])
    body = rows(spec(records, dates=("2026-09-18", "2026-09-21", "2026-09-22", "2026-09-23")))
    assert [r["methodology_reference"]["states"]["vix_term"] for r in body] == ["ACTIVE", "ACTIVE", "ACTIVE", "INACTIVE"]


def test_qqq_five_to_trigger_ten_to_release_full_history(base_records):
    value = spec(base_records, dates=("2026-09-04", "2026-09-08", "2026-09-21", "2026-09-22"))
    for at in ("2026-09-01", "2026-09-02", "2026-09-03", "2026-09-04", "2026-09-08"):
        set_value(value, "QQQ_PRICE", at, 110)
    for at in ("2026-09-09", "2026-09-10", "2026-09-11", "2026-09-14", "2026-09-15",
               "2026-09-16", "2026-09-17", "2026-09-18", "2026-09-21", "2026-09-22"):
        set_value(value, "QQQ_PRICE", at, 140)
    body = rows(value)
    assert [r["methodology_reference"]["states"]["qqq_sma120"] for r in body] == ["INACTIVE", "ACTIVE", "ACTIVE", "INACTIVE"]
    assert body[0]["layer1"]["qqq_sma120"]["triggered"] == 1
    assert body[2]["layer1"]["qqq_sma120"]["triggered"] == 0


def test_fresh_process_import_and_cli_block_db_network_and_writes(tmp_path):
    import subprocess
    import sys
    from pathlib import Path
    script = """import sys
sys.dont_write_bytecode = True
def guard(event, args):
    if event in ('sqlite3.connect', 'socket.__new__', 'socket.connect'):
        raise AssertionError(event)
    if event == 'open':
        mode, flags = args[1], args[2]
        if (isinstance(mode, str) and any(c in mode for c in 'wax+')) or (
                isinstance(flags, int) and flags & 3):
            raise AssertionError('write open')
sys.addaudithook(guard)
from v2_signal_replay import CONTRACT, AVAILABILITY, INITIALIZATION, engine_identity
from research_observations import encode
from replay_v2_signals import main
value = {'contract': CONTRACT, 'engine_identity': engine_identity(), 'data_kind': 'SYNTHETIC',
         'availability_model': AVAILABILITY, 'state_initialization': INITIALIZATION,
         'max_observation_age_days': {'ICSA': 14, 'NFCI_LEVERAGE': 14, 'INDEED_POSTINGS': 14, 'SAHM_RULE': 65},
         'records': [], 'decision_at': ['2026-09-21T20:03:00+00:00']}
from unittest.mock import patch
with patch('replay_v2_signals._read', return_value=value):
    assert main(['--input', 'unused', '--output', 'must-not-create.json']) == 0
"""
    process = subprocess.run([sys.executable, "-B", "-X", "utf8", "-c", script],
                             cwd=Path(signals.__file__).parent, capture_output=True, text=True, timeout=30)
    assert process.returncode == 0, process.stderr
    assert json.loads(process.stdout)["writes"] is False



def test_sma20_60_use_unrounded_average_while_collector120_uses_rounding(base_records):
    value = spec(base_records, dates=("2026-09-21",))
    for r in value["records"]:
        if r["series"] == "QQQ_PRICE":
            r["value"] = 124.998
    for at in ("2026-09-17", "2026-09-18", "2026-09-21"):
        set_value(value, "QQQ_PRICE", at, 124.999)
    body = rows(value)[0]
    assert body["runtime_core"]["sma20_confirmed"]
    assert body["runtime_core"]["sma60_confirmed"]
    assert body["layer1"]["qqq_sma120"]["triggered"] == 1


from copy import deepcopy
from datetime import datetime, timedelta, timezone
import io
import socket
import sqlite3

import pytest

import v2_replay as v2
from research_observations import ResearchError, digest, encode

DATES = ("2026-09-21", "2026-09-22", "2026-09-23", "2026-09-24", "2026-09-25", "2026-09-28")
CORE = {"RSSB": 10, "EDV": 7, "GDE": 8, "AVUV": 8, "KMLM": 6, "CTA": 5, "RSSY": 6}


def source(date):
    return {"observed_at": date + "T20:00:00+00:00", "released_at": date + "T20:01:00+00:00",
            "retrieved_at": date + "T20:02:00+00:00", "vintage": "synthetic-v1",
            "source_ref": "synthetic fixture; no public source certification"}


def spec(*, count=3, war=True):
    positions = {**CORE, "QLD": 10 if war else 29, "QQQM": 5 if war else 11, "SGOV": 0}
    frames = []
    for i in range(count):
        date = DATES[i]
        frames.append({
            "decision_at": date + "T20:03:00+00:00",
            "execution_at": DATES[i+1] + "T20:00:00+00:00",
            "decision_prices": {t: {"value": 100.0, "source": source(date)} for t in positions},
            "execution_prices": {t: 100.0 for t in positions},
            "signals": {"layer0_active": False, "layer1_score": 2 if war else 0,
                "qqq_mdd": -0.2 if war else -0.01, "sma20_confirmed": True, "sma60_confirmed": True,
                "economic_quadrant": None, "qld_cap_pct": None, "risk_buys_blocked": False,
                "blocked_buy_tickers": [], "contribution_park_fraction": 0.0, "data_ready": True},
            "signal_source": source(date), "contribution_usd": 0.0,
            "ammo_approval": {"cycle_id": "synthetic-cycle-1"} if war and i == 0 else None})
    return {"contract": v2.CONTRACT, "engine_identity": v2.engine_identity(), "data_kind": "SYNTHETIC",
            "execution_model": v2.EXECUTION_MODEL, "price_semantics": v2.PRICE_SEMANTICS,
            "initial": {"cash_usd": 3500.0 if war else 1000.0, "positions": positions},
            "costs": {"commission_bps": 7.0, "minimum_commission_usd": 0.0}, "frames": frames}


def payload(value):
    return v2.replay(value)["payload"]


def test_three_tranches_preserve_fixed_ammo_capital_and_inputs():
    value = spec()
    before = deepcopy(value)
    result = v2.replay(value)
    body = result["payload"]
    assert value == before
    assert body["initial_ammo_usd"] == 3500
    assert body["completed_tranches"] == ["SCOUT", "MAIN1", "MAIN2"]
    assert [r["payload"]["after"]["gear"] for r in body["rows"]] == ["scout_qqq", "main_qqq", "main_qld"]
    final = body["rows"][-1]["payload"]["after"]
    assert final["positions"]["QQQM"] == 18 and final["positions"]["QLD"] == 30
    assert final["nav_usd"] + body["total_commission_usd"] == pytest.approx(10000)
    assert final["cash_usd"] >= 0
    assert v2.verify_result(value, result)
    for row in body["rows"]:
        assert digest(row["payload"]) == row["sha256"]
        con = row["payload"]["conservation"]
        assert con["pre_fill_nav_usd"] == pytest.approx(con["post_fill_nav_usd"] + con["fees_usd"])


def test_later_flows_do_not_enlarge_ammo_or_reuse_it_for_contribution():
    value = spec(count=4)
    value["frames"][1]["contribution_usd"] = 1000
    value["frames"][3]["contribution_usd"] = 500
    body = payload(value)
    assert body["initial_ammo_usd"] == 3500
    assert body["total_contribution_usd"] == 1500
    assert body["completed_tranches"] == ["SCOUT", "MAIN1", "MAIN2"]
    assert body["rows"][1]["payload"]["decision"]["allocations"] is None
    assert body["rows"][-1]["payload"]["decision"]["orders"] == []
    assert body["rows"][-1]["payload"]["after"]["nav_usd"] + body["total_commission_usd"] == pytest.approx(11500)


def test_same_frame_cycle_flow_is_not_allocated_twice():
    value = spec(count=1)
    value["frames"][0]["contribution_usd"] = 100
    body = payload(value)
    assert body["initial_ammo_usd"] == 3600
    assert body["rows"][0]["payload"]["decision"]["allocations"] is None
    assert all(o["purpose"] == "DEEP_BUY" for o in body["rows"][0]["payload"]["decision"]["orders"])


def test_green_contribution_uses_v2_restore_and_keeps_momentum_cash():
    value = spec(count=1, war=False)
    value["frames"][0]["contribution_usd"] = 1000
    body = payload(value)
    row = body["rows"][0]["payload"]
    assert row["decision"]["allocations"]["mode"] == "NORMAL"
    assert row["decision"]["allocations"]["momentum_applied"] is False
    assert row["after"]["nav_usd"] + body["total_commission_usd"] == pytest.approx(11000)
    assert row["after"]["cash_usd"] >= 1300


def test_sgov_is_counted_once_but_not_implicitly_redeemed():
    value = spec(count=1)
    value["initial"]["cash_usd"] = 0
    value["initial"]["positions"]["SGOV"] = 35
    body = payload(value)
    row = body["rows"][0]["payload"]
    assert body["initial_ammo_usd"] == 3500
    assert row["fills"][0]["status"] == "BLOCKED_CASH"
    assert row["after"]["gear"] == "standby"
    assert row["after"]["positions"]["SGOV"] == 35


def test_future_fill_price_cannot_change_first_decision_quantity_or_hash():
    value = spec(count=1)
    a = payload(value)["rows"][0]["payload"]
    value["frames"][0]["execution_prices"]["QQQM"] = 101
    b = payload(value)["rows"][0]["payload"]
    assert a["decision"] == b["decision"]
    assert a["decision_sha256"] == b["decision_sha256"]
    assert b["fills"][0]["status"] == "LIMIT_NOT_FILLED"
    assert b["after"]["gear"] == "standby"
    assert b["after"]["cash_usd"] == 3500


def test_unfilled_scout_does_not_enable_main_despite_confirmation():
    value = spec(count=2)
    value["frames"][0]["execution_prices"]["QQQM"] = 101
    body = payload(value)
    assert body["rows"][1]["payload"]["decision"]["orders"][0]["tranche"] == "SCOUT"
    assert body["completed_tranches"] == ["SCOUT"]


def test_lower_fill_price_keeps_decided_quantity():
    value = spec(count=1)
    decision = payload(value)["rows"][0]["payload"]["decision"]
    value["frames"][0]["execution_prices"]["QQQM"] = 99
    row = payload(value)["rows"][0]["payload"]
    assert row["decision"] == decision
    assert row["fills"][0]["quantity"] == 13
    assert row["fills"][0]["fill_price_usd"] == 99


def test_fill_rechecks_both_growth_caps_without_resizing():
    value = spec(count=1)
    for t in value["frames"][0]["execution_prices"]:
        if t != "QQQM":
            value["frames"][0]["execution_prices"][t] = 1
    row = payload(value)["rows"][0]["payload"]
    assert row["decision"]["orders"][0]["quantity"] == 13
    assert row["fills"][0]["status"] == "BLOCKED_POST_FILL_CAP"
    assert row["after"]["gear"] == "standby"


@pytest.mark.parametrize("score,warning,mdd,expected", [
    (0,False,-.01,"Green"), (1,False,-.01,"Green"), (0,True,-.01,"Amber"),
    (1,True,-.01,"Orange"), (2,False,-.01,"Red"), (0,False,-.2,"Red")])
def test_market_tier_reuses_canonical_truth_table(score,warning,mdd,expected):
    value = spec(count=1, war=False)
    value["frames"][0]["signals"].update(layer1_score=score,layer0_active=warning,qqq_mdd=mdd)
    assert payload(value)["rows"][0]["payload"]["decision"]["market_state"] == expected


def test_data_block_is_not_red_and_flow_stays_cash():
    value = spec(count=1, war=False)
    value["frames"][0]["signals"].update(data_ready=False,qqq_mdd=None)
    value["frames"][0]["contribution_usd"] = 1000
    row = payload(value)["rows"][0]["payload"]
    assert row["decision"]["market_state"] == "BLOCKED_DATA"
    assert row["decision"]["orders"] == []
    assert row["after"]["cash_usd"] == 2000


@pytest.mark.parametrize("field,value", [("risk_buys_blocked",True),("blocked_buy_tickers",["QQQM"])])
def test_tactical_buy_blocks_hold_scout(field,value):
    value_spec = spec(count=1)
    value_spec["frames"][0]["signals"][field] = value
    row = payload(value_spec)["rows"][0]["payload"]
    assert row["fills"] == []
    assert row["after"]["gear"] == "standby"


def test_main_needs_sma_confirmation_and_respects_tighter_qld_cap():
    value = spec()
    value["frames"][1]["signals"]["sma20_confirmed"] = False
    assert payload(value)["completed_tranches"] == ["SCOUT", "MAIN1"]
    value = spec()
    value["frames"][1]["signals"]["qld_cap_pct"] = 10
    assert payload(value)["rows"][1]["payload"]["decision"]["orders"] == []


@pytest.mark.parametrize("mutation", [
    lambda s: s["frames"][0]["signal_source"].update(retrieved_at="2026-09-22T20:00:00+00:00"),
    lambda s: s["frames"][0]["decision_prices"]["QLD"]["source"].update(vintage=None),
    lambda s: s["frames"][0].update(execution_at="2026-09-23T20:00:00+00:00"),
    lambda s: s["frames"][1].update(decision_at=s["frames"][0]["execution_at"]),
    lambda s: s["initial"]["positions"].update(QLD=1.5),
    lambda s: s["initial"].update(cash_usd=-1),
    lambda s: s["frames"][0]["signals"].update(data_ready="true"),
    lambda s: s["frames"][0]["signals"].update(layer1_score=True),
    lambda s: s["frames"][0]["signals"].update(blocked_buy_tickers=[{}]),
    lambda s: s["frames"][0]["execution_prices"].pop("QLD"),
    lambda s: s["engine_identity"].update(source_sha256="0"*64),
    lambda s: s["frames"][1].update(ammo_approval={"cycle_id":"new-cycle"}),
    lambda s: s.update(price_semantics="ADJUSTED_CLOSE_RESEARCH"),
    lambda s: s["frames"][0]["decision_prices"]["QLD"]["source"].update(observed_at="2026-09-21T19:00:00+00:00"),
])
def test_invalid_inputs_fail_closed(mutation):
    value = spec(count=2)
    mutation(value)
    with pytest.raises(ResearchError):
        v2.replay(value)


def test_forged_but_self_hashed_result_fails_recomputation():
    value = spec(count=1)
    result = v2.replay(value)
    result["payload"]["rows"][0]["payload"]["after"]["cash_usd"] += 100
    result["sha256"] = digest(result["payload"])
    with pytest.raises(ResearchError,match="RESULT_MISMATCH"):
        v2.verify_result(value,result)


def test_replay_has_no_db_network_or_file_write(monkeypatch):
    value = spec()
    def forbidden(*args,**kwargs):
        raise AssertionError("forbidden IO")
    import database
    import analyzers.regime
    monkeypatch.setattr(database,"get_connection",forbidden)
    monkeypatch.setattr(analyzers.regime,"get_connection",forbidden)
    monkeypatch.setattr(sqlite3,"connect",forbidden)
    monkeypatch.setattr(socket.socket,"connect",forbidden)
    real_open = io.open
    def readonly_open(path, mode="r", *args, **kwargs):
        if any(flag in mode for flag in "wax+"):
            raise AssertionError("file write")
        return real_open(path, mode, *args, **kwargs)
    monkeypatch.setattr(io, "open", readonly_open)
    body = payload(value)
    assert body["execution_authority"] is False
    assert body["full_v2_control_certified"] is False
    assert body["historical_signal_reconstruction_certified"] is False
    assert body["account_or_tax_performance_certified"] is False


def test_cli_dryrun_atomic_publish_verify_and_no_overwrite(tmp_path,capsys):
    from replay_v2_path import main
    input_path, output = tmp_path/"spec.json", tmp_path/"bundle.json"
    input_path.write_bytes(encode(spec(count=1)))
    assert main(["--input",str(input_path),"--output",str(output)]) == 0
    assert not output.exists()
    assert '"DRY_RUN"' in capsys.readouterr().out
    assert main(["--input",str(input_path),"--output",str(output),"--apply"]) == 0
    original = output.read_bytes()
    assert main(["--input",str(output),"--verify"]) == 0
    assert main(["--input",str(input_path),"--output",str(output),"--apply"]) == 1
    assert output.read_bytes() == original
    assert not list(tmp_path.glob(".v2-path-*"))


def test_future_execution_is_rejected():
    value = spec(count=1)
    future = (datetime.now(timezone.utc) + timedelta(days=365)).isoformat()
    value["frames"][0]["execution_at"] = future
    with pytest.raises(ResearchError,match="FUTURE_EXECUTION"):
        v2.replay(value)


def test_changed_runtime_profile_invalidates_frozen_spec(monkeypatch):
    value = spec(count=1)
    monkeypatch.setitem(v2.ADAPTIVE_RUNTIME_POLICY,"planner_version","changed")
    with pytest.raises(ResearchError,match="ENGINE_CHANGED"):
        v2.replay(value)


def test_no_approval_does_not_invent_ammo_or_advance_gear():
    value = spec(count=1)
    value["frames"][0]["ammo_approval"] = None
    row = payload(value)["rows"][0]["payload"]
    assert row["decision"]["deep_plan"]["state"] == "NEEDS_AMMO_SNAPSHOT"
    assert row["fills"] == []
    assert row["after"]["gear"] == "standby"


def test_contribution_minimum_commission_and_gap_checks_preserve_budget():
    value = spec(count=1,war=False)
    value["costs"]["minimum_commission_usd"] = 10
    value["frames"][0]["contribution_usd"] = 300
    row = payload(value)["rows"][0]["payload"]
    spent = sum(f.get("notional_usd",0)+f["commission_usd"] for f in row["fills"])
    assert spent <= 300
    assert row["after"]["nav_usd"] + row["conservation"]["fees_usd"] == pytest.approx(10300)


def test_first_packet_is_unchanged_by_later_source_changes():
    value = spec(count=2)
    a = payload(value)["rows"][0]["payload"]["decision_sha256"]
    value["frames"][1]["signals"]["layer0_active"] = True
    value["frames"][1]["signal_source"]["vintage"] = "synthetic-v2"
    assert payload(value)["rows"][0]["payload"]["decision_sha256"] == a


def test_fresh_process_import_and_replay_do_not_connect_db_or_network(tmp_path):
    import subprocess
    import sys
    source_path=tmp_path/"input.json"
    source_path.write_bytes(encode(spec(count=1)))
    code = """import sqlite3, socket, sys
def forbidden(*args, **kwargs):
    raise AssertionError('unexpected DB/network IO')
sqlite3.connect = forbidden
socket.socket.connect = forbidden
from replay_v2_path import main
raise SystemExit(main(['--input', sys.argv[1]]))
"""
    proc=subprocess.run([sys.executable,"-X","utf8","-c",code,str(source_path)],
                        capture_output=True,text=True,encoding="utf-8",timeout=30)
    assert proc.returncode == 0, proc.stdout+proc.stderr
    assert '"writes": false' in proc.stdout


def test_cli_duplicate_keys_and_invalid_spec_never_publish(tmp_path):
    from replay_v2_path import main
    source_path, output = tmp_path/"bad.json",tmp_path/"never.json"
    source_path.write_bytes(b'{"contract":1,"contract":2}')
    assert main(["--input",str(source_path),"--output",str(output),"--apply"])==1
    assert not output.exists()


def test_cli_publish_success_reports_cleanup_failure_as_written(tmp_path,monkeypatch,capsys):
    import replay_v2_path as cli
    source_path, output=tmp_path/"input.json",tmp_path/"bundle.json"
    source_path.write_bytes(encode(spec(count=1)))
    unlink=cli.os.unlink
    def fail_created_temp(path,*args,**kwargs):
        if ".v2-path-" in str(path):
            raise PermissionError("synthetic cleanup denial")
        return unlink(path,*args,**kwargs)
    monkeypatch.setattr(cli.os,"unlink",fail_created_temp)
    assert cli.main(["--input",str(source_path),"--output",str(output),"--apply"])==0
    assert output.exists()
    report=capsys.readouterr().out
    assert '"writes": true' in report and "synthetic cleanup denial" in report
    monkeypatch.setattr(cli.os,"unlink",unlink)
    for temp in tmp_path.glob(".v2-path-*"):
        temp.unlink()


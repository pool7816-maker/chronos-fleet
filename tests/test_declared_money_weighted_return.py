from copy import deepcopy
from datetime import date, timedelta
import json
import socket
import sqlite3

import pytest
from research_observations import ResearchError, digest
from analyzers.declared_money_weighted_return import calculate, review_usd_replay
from analyzers.usd_account_replay import replay
from tests.test_usd_account_replay import spec, event
import replay_usd_account as cli


def flows(amounts, spacing=365):
    return [{"date":(date(2020,1,1)+timedelta(days=i*spacing)).isoformat(),"amount":amount} for i,amount in enumerate(amounts)]


@pytest.mark.parametrize("amount,expected", [(110.,10.),(100.,0.),(50.,-50.),(200.,100.)])
def test_known_one_year_two_cash_flow_solution(amount, expected):
    value=flows([-100.,amount]); original=deepcopy(value)
    result=calculate(value); p=result["payload"]
    assert value==original and result["sha256"]==digest(p)
    assert p["state"]=="CALCULATED_UNIQUE_DECLARED_IRR" and p["annualized_return_pct"]==pytest.approx(expected,abs=1e-9)
    assert p["root_uniqueness_certified"] and not p["account_return_certified"]


def test_primary_documented_excel_example_and_independent_xnpv_residual():
    # Microsoft XIRR documentation example; 365-day convention, not its Newton solver.
    # https://support.microsoft.com/en-us/excel/functions/xirr-function?nochrome=true
    value=[{"date":d,"amount":a} for d,a in zip(["2008-01-01","2008-03-01","2008-10-30","2009-02-15","2009-04-01"],[-10000.,2750.,4250.,3250.,2750.])]
    p=calculate(value)["payload"]; rate=p["annualized_return_pct"]/100
    assert rate==pytest.approx(.373362535,abs=5e-9)  # Published iterative result; independent residual below is stricter.
    npv=sum(v["amount"]/(1+rate)**((date.fromisoformat(v["date"])-date(2008,1,1)).days/365) for v in value)
    assert abs(npv)<1e-7


def test_multiple_valid_roots_are_reported_without_selecting_either_guess():
    # -100 +230/(1+r) -132/(1+r)^2 has roots at 10% and 20%.
    p=calculate(flows([-100.,230.,-132.]))["payload"]
    assert p["state"]=="UNRESOLVED_MULTIPLE_SIGN_CHANGES" and p["annualized_return_pct"] is None
    assert not p["root_uniqueness_certified"] and p["sign_changes"]==2


@pytest.mark.parametrize("value,state", [(flows([-100.,-1.]),"NO_FINITE_IRR_OPPOSITE_SIGNS_REQUIRED"),
    ([{"date":"2020-01-01","amount":-100.},{"date":"2020-01-01","amount":100.}],"INSUFFICIENT_DATED_NONZERO_FLOWS")])
def test_no_solution_or_no_elapsed_cash_flow_does_not_become_zero_return(value, state):
    p=calculate(value)["payload"]
    assert p["state"]==state and p["annualized_return_pct"] is None


def test_same_day_aggregation_and_input_order_do_not_create_false_multiple_roots():
    value=flows([-100.,110.]); value += [{"date":value[1]["date"],"amount":-40.},{"date":value[1]["date"],"amount":40.}]
    p=calculate(list(reversed(value)))["payload"]
    assert p["annualized_return_pct"]==pytest.approx(10.) and p["sign_changes"]==1


@pytest.mark.parametrize("bad", [float("nan"),float("inf"),True,None])
def test_nonfinite_or_unknown_cash_is_rejected_instead_of_normalized(bad):
    value=flows([-100.,110.]); value[0]["amount"]=bad
    with pytest.raises(ResearchError): calculate(value)


def test_extreme_short_horizon_does_not_overflow_or_claim_minus_one_or_infinity():
    for amounts in ([-1e-12,1e18],[-1e18,1e-12]):
        p=calculate(flows(amounts,spacing=1))["payload"]
        assert p["state"]=="UNIQUE_ROOT_OUTSIDE_FLOAT_RATE_RANGE" and p["annualized_return_pct"] is None
        assert p["root_uniqueness_certified"]


def test_usd_projection_preserves_eod_flows_and_existing_replay_hash(monkeypatch):
    def deny(*a,**k):raise AssertionError("offline calculation only")
    monkeypatch.setattr(sqlite3,"connect",deny); monkeypatch.setattr(socket.socket,"connect",deny)
    value=spec(count=2); value["sessions"][0]["events"]=[event("DEPOSIT",amount_usd=100.)]
    value["sessions"][1]["prices"]["QQQ"]=110.
    expected=replay(value); result=review_usd_replay(value); p=result["payload"]
    assert p["replay"]==expected and p["replay_sha256"]==expected["sha256"]
    assert p["money_weighted_return"]["payload"]["cash_flows"]==[
        {"date":"2026-09-30","amount":-200.},{"date":"2026-10-01","amount":-100.},{"date":"2026-10-02","amount":310.}]
    assert not p["production_connected"] and not p["account_return_certified"] and not p["historical_initial_capital_reconstructed"]


def test_existing_cli_new_mode_uses_new_private_report_and_never_overwrites(tmp_path,capsys):
    source=tmp_path/"declared.json"; target=tmp_path/"review.json"
    source.write_text(json.dumps(spec()),encoding="utf-8")
    assert cli.main([str(source),"--money-weighted","--write-report",str(target)])==0
    summary=json.loads(capsys.readouterr().out)
    assert summary["money_weighted_state"]=="CALCULATED_UNIQUE_DECLARED_IRR" and summary["session_count"]==2
    assert summary["annualized_money_weighted_return_pct"]==pytest.approx(0.,abs=1e-9)
    before=target.read_bytes()
    assert cli.main([str(source),"--money-weighted","--write-report",str(target)])==1 and target.read_bytes()==before
    assert cli.main([str(source),"--money-weighted","--compare-qqq"])==1

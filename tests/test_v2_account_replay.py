from copy import deepcopy
import pytest
from tests.test_v2_replay_foundation import spec as base_spec
import v2_account_replay as ar
from research_observations import ResearchError,digest

def spec(count=3,war=True):
    base=base_spec(count=count,war=war)
    base["frames"]=[{**f,"ammo_approval":None} for f in base["frames"]]
    lots=[{"id":"initial-"+t,"ticker":t,"quantity":q,"unit_usd":90.,"unit_krw":110000.,
           "acquired_at":"2026-09-01T20:00:00+00:00"} for t,q in base["initial"]["positions"].items() if q]
    return {"contract":ar.CONTRACT,"foundation":base,"initial_lots":lots,
            "settlement_sessions":1,"fx_spread_bps":7.5,
            "events":[{"action":"HOLD","fx_rate":1300.} for _ in base["frames"]]}

def refresh(v):
    import v2_replay
    v["foundation"]["engine_identity"]=v2_replay.engine_identity()
    return v

def test_sales_are_unsettled_then_released_once_fifo_and_capital_conserved():
    v=spec();v["events"][0]["approved_sales"]={"CTA":2}
    r=ar.replay(v)
    a,b=r["payload"]["rows"][:2]
    assert a["payload"]["cash_usd"]==3500
    proceeds=a["payload"]["fills"][0]["fifo"]["net_usd"]
    assert a["payload"]["unsettled"][0]["amount"]==pytest.approx(proceeds)
    assert b["payload"]["cash_usd"]==pytest.approx(3500+proceeds)
    assert not b["payload"]["unsettled"]
    assert a["payload"]["fills"][0]["fifo"]["realized_krw"] is not None
    assert ar.verify_result(v,r)
    for row in r["payload"]["rows"]:
        c=row["payload"]["conservation"]
        assert c["pre_fill_nav"]==pytest.approx(c["post_fill_nav"]+c["fill_fees"])

def test_unknown_basis_preserves_quantity_but_never_invents_tax_loss():
    v=spec(count=1)
    for l in v["initial_lots"]:l["unit_krw"]=None
    v["events"][0]["approved_sales"]={"CTA":2}
    f=ar.replay(v)["payload"]["rows"][0]["payload"]["fills"][0]
    assert f["status"]=="FILLED" and f["fifo"]["realized_krw"] is None
    assert f["fifo"]["tax_state"]=="BASIS_OR_FX_UNAVAILABLE"

def test_fixed_ammo_three_tranches_and_later_flows_not_in_denominator():
    v=spec(count=4)
    v["events"]=[{"action":"DEEP_BUY"} for _ in v["events"]]
    v["events"][0]["cycle_start"]="cycle-a"
    v["foundation"]["frames"][1]["contribution_usd"]=1000
    r=ar.replay(v)["payload"]
    assert r["rows"][0]["payload"]["ammo"]["initial_ammo_usd"]==3500
    assert r["rows"][-1]["payload"]["completed_tranches"]==["SCOUT","MAIN1","MAIN2"]
    assert r["rows"][-1]["payload"]["ammo"]["initial_ammo_usd"]==3500
    assert r["rows"][-1]["payload"]["cash_usd"]>=1000
    assert r["execution_authority"] is False

def test_cycle_close_then_new_cycle_unique_and_old_hash_unchanged():
    v=spec(count=4);v["events"][0]={"action":"DEEP_BUY","cycle_start":"one"}
    v["events"][1]={"action":"HOLD","cycle_end":"one"}
    v["events"][2]={"action":"DEEP_BUY","cycle_start":"two"}
    r=ar.replay(v)["payload"]["rows"]
    assert r[0]["payload"]["ammo"]["cycle_id"]=="one"
    assert r[1]["payload"]["ammo"] is None
    assert r[2]["payload"]["ammo"]["cycle_id"]=="two"
    assert r[0]["sha256"]==digest(r[0]["payload"])
    v["events"][2]["cycle_start"]="one"
    with pytest.raises(ResearchError,match="CYCLE_START"):ar.replay(v)

def test_sgov_redemption_never_counts_cash_twice():
    v=spec()
    v["foundation"]["initial"]["cash_usd"]=0
    v["foundation"]["initial"]["positions"]["SGOV"]=35
    v["initial_lots"].append({"id":"sgov","ticker":"SGOV","quantity":35,"unit_usd":100.,"unit_krw":130000.,
                             "acquired_at":"2026-09-01T20:00:00+00:00"})
    v["events"][0]["approved_sales"]={"SGOV":35}
    v["events"][2]={"action":"DEEP_BUY","cycle_start":"sgov-settled"}
    r=ar.replay(v)["payload"]["rows"]
    assert r[0]["payload"]["cash_usd"]==0
    assert r[0]["payload"]["positions"]["SGOV"]==0
    net=r[0]["payload"]["fills"][0]["fifo"]["net_usd"]
    assert r[1]["payload"]["ammo"] is None
    assert r[2]["payload"]["ammo"]["initial_ammo_usd"]==pytest.approx(round(net,2))

def test_future_price_changes_fill_not_decision_quantity():
    v=spec(count=1);v["events"][0]={"action":"DEEP_BUY","cycle_start":"same"}
    a=ar.replay(v)["payload"]["rows"][0]["payload"]
    v["foundation"]["frames"][0]["execution_prices"]["QQQM"]=500
    b=ar.replay(v)["payload"]["rows"][0]["payload"]
    assert a["plan"]==b["plan"]
    assert b["fills"][0]["status"]=="LIMIT_NOT_FILLED"

def test_fifo_is_acquisition_order_not_caller_list_order():
    v=spec(count=1)
    v["initial_lots"]=[l for l in v["initial_lots"] if l["ticker"]!="CTA"]
    v["initial_lots"] += [
      {"id":"new","ticker":"CTA","quantity":3,"unit_usd":200.,"unit_krw":260000.,"acquired_at":"2026-09-02T20:00:00+00:00"},
      {"id":"old","ticker":"CTA","quantity":2,"unit_usd":80.,"unit_krw":100000.,"acquired_at":"2026-09-01T20:00:00+00:00"}]
    v["events"][0]["approved_sales"]={"CTA":3}
    f=ar.replay(v)["payload"]["rows"][0]["payload"]["fills"][0]["fifo"]
    assert [l["lot_id"] for l in f["lots"]]==["old","new"]
    assert [l["quantity"] for l in f["lots"]]==[2,1]

def test_dividend_raw_prices_separate_income_payment_and_withholding():
    v=spec()
    v["events"][1]["corporate_actions"]=[{"id":"div","kind":"DIVIDEND","ticker":"CTA","date":"2026-09-22",
            "known_at":"2026-09-21T20:00:00+00:00","source_ref":"synthetic-source",
            "amount_per_share_usd":2.,"withholding_fraction":.15,"payment_date":"2026-09-24"}]
    r=ar.replay(v)["payload"]["rows"]
    assert r[1]["payload"]["dividend_gross_usd"]==10
    assert r[1]["payload"]["unsettled"][0]["amount"]==8.5
    assert r[2]["payload"]["cash_usd"]==3508.5

def test_split_changes_lots_basis_without_fictitious_return():
    v=spec()
    ca={"id":"split","kind":"SPLIT","ticker":"CTA","date":"2026-09-22",
        "known_at":"2026-09-21T20:00:00+00:00","source_ref":"synthetic",
        "numerator":2,"denominator":1,"cash_in_lieu_price":None}
    v["events"][1]["corporate_actions"]=[ca]
    for f in v["foundation"]["frames"][1:]:
        f["decision_prices"]["CTA"]["value"]=50.
        f["execution_prices"]["CTA"]=50.
    r=ar.replay(v)["payload"]
    assert r["rows"][1]["payload"]["positions"]["CTA"]==10
    assert r["rows"][1]["payload"]["return"]==pytest.approx(0)
    assert next(l for l in r["final_lots"] if l["ticker"]=="CTA")["unit_usd"]==45

@pytest.mark.parametrize("mutation",["lookahead","oversell","duplicate","missing_fx","overlapping_cycle"])
def test_invalid_events_fail_closed(mutation):
    v=spec()
    if mutation=="lookahead":
        v["events"][1]["corporate_actions"]=[{"id":"x","kind":"DIVIDEND","ticker":"CTA","date":"2026-09-22",
                "known_at":"2026-09-30T20:00:00+00:00","source_ref":"x"}]
    elif mutation=="oversell":v["events"][0]["approved_sales"]={"CTA":1000}
    elif mutation=="missing_fx":v["events"][0]={"krw_contribution":10000}
    elif mutation=="duplicate":
        v["initial_lots"].append(deepcopy(v["initial_lots"][0]))
    else:
        v["events"][0]={"cycle_start":"a"};v["events"][1]={"cycle_start":"b"}
    with pytest.raises(ResearchError):ar.replay(v)


def test_m1_paired_research_sale_waits_for_settlement_and_plan_hash_valid():
    from analyzers.execution_lineage import validate_execution_plan_identity
    v=spec(count=3,war=False);v["foundation"]["initial"]["cash_usd"]=0
    v["foundation"]["initial"]["positions"]["CTA"]=20
    v["foundation"]["initial"]["positions"]["QQQM"]=0
    v["initial_lots"]=[l for l in v["initial_lots"] if l["ticker"]!="QQQM"]
    next(l for l in v["initial_lots"] if l["ticker"]=="CTA")["quantity"]=20
    v["events"][0]["action"]="M1"
    r=ar.replay(v)["payload"]["rows"]
    assert validate_execution_plan_identity(r[0]["payload"]["plan"])["valid"]
    assert any(f["side"]=="SELL" and f["status"]=="FILLED" for f in r[0]["payload"]["fills"])
    assert all(f["status"]!="FILLED" for f in r[0]["payload"]["fills"] if f["side"]=="BUY")
    assert r[0]["payload"]["unsettled"] and r[0]["payload"]["cash_usd"]==0
    assert any(f["status"]=="FILLED" for f in r[1]["payload"]["fills"] if f["side"]=="BUY")

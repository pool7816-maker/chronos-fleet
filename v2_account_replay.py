"""Research account replay: canonical plans plus settlement/FIFO/actions/FX.

Pure in-memory calculation. Supplied tactical decisions and broker assumptions
remain declarations; source, tax accuracy and full historical V2 are not certified.
"""
from copy import deepcopy
from datetime import timedelta
import math

from research_observations import ResearchError, digest, encode, instant, day, number, keys
import v2_replay as foundation
from analyzers.adaptive_engine import plan_contribution_shadow, plan_hard_cap_sales_shadow, effective_bands
from analyzers.deep_buy_ammo import build_ammo_snapshot
from analyzers.execution_planner import plan_deep_buy_scenario, plan_m1_transition, _commission, _max_whole_shares
from analyzers.execution_lineage import _is_xnys_session, XNYS_TIMEZONE, latest_completed_xnys_session

CONTRACT="chronos.v2_account_replay.v1"
DELAY_CONTRACT="chronos.v2_account_replay.v2"
ACTIONS=("CONTRIBUTION","HARD_CAP","M1","DEEP_BUY","HOLD")
DEFAULT_EVENT={"action":"CONTRIBUTION","cycle_start":None,"cycle_end":None,
               "approved_sales":{},"corporate_actions":[],"fx_rate":None,"krw_contribution":0,
               "month_end_streaks":{},"risk_override":False}


def _session_after(session,count):
    d=day(session)
    while count:
        d+=timedelta(days=1)
        if _is_xnys_session(d):count-=1
    return d.isoformat()


def _positions(lots,tickers):
    return {t:math.fsum(l["quantity"] for l in lots if l["ticker"]==t) for t in sorted(tickers)}


def _fifo(lots,ticker,quantity,price,fee,fx):
    remaining=quantity;usd=krw=0.;usd_known=krw_known=True;refs=[]
    for lot in lots:
        if lot["ticker"]!=ticker or lot["quantity"]<=0:continue
        taken=min(remaining,lot["quantity"])
        if taken<=0:break
        refs.append({"lot_id":lot["id"],"quantity":taken,"basis_usd":lot["unit_usd"],"basis_krw":lot["unit_krw"]})
        usd_known &= lot["unit_usd"] is not None
        krw_known &= lot["unit_krw"] is not None
        if lot["unit_usd"] is not None:usd+=taken*lot["unit_usd"]
        if lot["unit_krw"] is not None:krw+=taken*lot["unit_krw"]
        lot["quantity"]-=taken;remaining-=taken
    if remaining>1e-8:raise ResearchError("ACCOUNT_FIFO_HOLDINGS")
    net=quantity*price-fee
    return {"lots":refs,"net_usd":net,"realized_usd":net-usd if usd_known else None,
            "realized_krw":net*fx-krw if krw_known and fx else None,
            "tax_state":"MODELED_BASIS_ONLY" if krw_known and fx else "BASIS_OR_FX_UNAVAILABLE"}


def _event(value):
    if not isinstance(value,dict) or set(value)-set(DEFAULT_EVENT):
        raise ResearchError("ACCOUNT_EVENT_KEYS")
    e={**deepcopy(DEFAULT_EVENT),**deepcopy(value)}
    if e["action"] not in ACTIONS or type(e["risk_override"]) is not bool:
        raise ResearchError("ACCOUNT_ACTION")
    number(e["krw_contribution"],0,1e15)
    if e["fx_rate"] is not None:number(e["fx_rate"],1e-12,1e8)
    if e["krw_contribution"] and e["fx_rate"] is None:raise ResearchError("ACCOUNT_FX_MISSING")
    for field in ("approved_sales","month_end_streaks"):
        if not isinstance(e[field],dict):raise ResearchError("ACCOUNT_EVENT_SHAPE")
        if any(type(v) is not int or v<0 or v>10**9 for v in e[field].values()):
            raise ResearchError("ACCOUNT_INTEGER")
    if not isinstance(e["corporate_actions"],list) or len(e["corporate_actions"])>50:
        raise ResearchError("ACCOUNT_CORPORATE_ACTIONS")
    return e


def _context(frame,cash,lots,tickers,pending,gear,ammo,e):
    positions=_positions(lots,tickers)
    state=foundation._market_state(frame["signals"])
    ctx=foundation._context(frame,cash,positions,state,gear,ammo)
    # Receivables affect NAV/weights, but never available cash.
    ctx["total_value_usd"]+=math.fsum(r["amount"] for r in pending)
    ctx["holdings"]={t:{"quantity":q} for t,q in positions.items()}
    ctx["quantities"]=positions
    ctx["fx_rate"]=e["fx_rate"]
    ctx["cash_reconciliation"]={"status":"RESEARCH_LEDGER","accounting_ready":True,"settlement_ready":True,
           "human_confirmed":False,"confirmation_source":"DECLARED_RESEARCH_BOOK_ONLY",
           "reconciliation_date":latest_completed_xnys_session(frame["decision_at"])["latest_completed_session_date"],
           "ledger_cash_usd":cash,"reason":"연구 원장의 결제 완료 현금; 실제 계좌 확인이 아님"}
    ctx["hard_cap_month_end_streaks"]=e["month_end_streaks"]
    return ctx


def _order(t,q,p,side,purpose,plan_sha,*,budget=None,tranche=None):
    return {"ticker":t,"quantity":q,"limit":p,"side":side,"purpose":purpose,
            "plan_sha256":plan_sha,"budget":budget,"tranche":tranche}


def _plan(frame,cash,lots,tickers,pending,gear,ammo,completed,e,costs):
    ctx=_context(frame,cash,lots,tickers,pending,gear,ammo,e)
    prices=ctx["prices"];state=ctx["market_state"];orders=[]
    if state=="BLOCKED_DATA":
        return {"state":"BLOCKED_DATA","orders":[]},orders
    positions=_positions(lots,tickers)
    mv={t:positions[t]*prices[t] for t in tickers if t!="SGOV"}
    equiv=cash+positions.get("SGOV",0)*prices.get("SGOV",0)+math.fsum(r["amount"] for r in pending)
    if e["action"]=="M1":
        plan=plan_m1_transition(ctx,include_settled_cash=True,cost_overrides=costs)
        for o in plan.get("orders",[]):
            orders.append(_order(o["ticker"],o["quantity"],o["price_usd"],o["action"],"M1",plan["plan_hash"]))
    elif e["action"]=="DEEP_BUY":
        ctx["deep_buy_ammo"]={**(ammo or {}),"completed_tranches":list(completed)}
        plan=plan_deep_buy_scenario(ctx,sma20_confirmed=frame["signals"]["sma20_confirmed"],
                 sma60_confirmed=frame["signals"]["sma60_confirmed"],cost_overrides=costs)
        for o in plan.get("orders",[]):
            orders.append(_order(o["ticker"],o["quantity"],o["price_usd"],"BUY","DEEP_BUY",
                                 plan["plan_hash"],budget=plan["tranche_budget_usd"],tranche=o.get("tranche")))
    elif e["action"]=="HARD_CAP":
        plan=plan_hard_cap_sales_shadow(market_state=state,market_values_usd=mv,cash_equiv_value_usd=equiv,
                month_end_streaks=e["month_end_streaks"],risk_override=e["risk_override"],
                economic_quadrant=frame["signals"]["economic_quadrant"],qld_effective_cap_pct=frame["signals"]["qld_cap_pct"])
        sha=digest(plan)
        for s in plan.get("sales",[]):
            t=s["ticker"]
            q=min(int(positions[t]),int(s["indicative_proceeds_usd"]/prices[t]))
            orders.append(_order(t,q,prices[t],"SELL","HARD_CAP",sha))
        total=plan.get("total_indicative_proceeds_usd",0)
        # Fix decision budgets; future sale prices never increase them.
        for d in plan.get("proceeds",{}).get("destinations",[]):
            t=d["ticker"]
            if t=="CASH_EQUIV" or t not in prices:continue
            budget=d["amount_usd"]
            orders.append(_order(t,_max_whole_shares(budget,prices[t],costs),prices[t],"BUY","HARD_CAP",sha,budget=budget))
    elif e["action"]=="CONTRIBUTION" and ammo is None:
        # USD contributions and explicitly converted KRW flow only; not the whole book.
        flow=frame["contribution_usd"]+(e["krw_contribution"]/e["fx_rate"] if e["krw_contribution"] else 0)
        plan=plan_contribution_shadow(market_state=state,market_values_usd=mv,cash_equiv_value_usd=equiv,
             contribution_usd=flow,momentum_ready=False,economic_quadrant=frame["signals"]["economic_quadrant"],
             qld_effective_cap_pct=frame["signals"]["qld_cap_pct"],blocked_buy_tickers=frame["signals"]["blocked_buy_tickers"],
             contribution_park_fraction=1.0 if frame["signals"]["risk_buys_blocked"] else frame["signals"]["contribution_park_fraction"])
        sha=digest(plan);budgets={}
        for d in plan.get("allocations",[]):
            if d["ticker"]!="CASH_EQUIV":budgets[d["ticker"]]=budgets.get(d["ticker"],0)+d["amount_usd"]
        for t,budget in sorted(budgets.items()):
            if t not in prices:raise ResearchError("ACCOUNT_ALLOCATION_PRICE")
            orders.append(_order(t,_max_whole_shares(budget,prices[t],costs),prices[t],"BUY","CONTRIBUTION",sha,budget=budget))
    else:
        plan={"state":"HOLD_OR_ACTIVE_CYCLE","orders":[]}
    # Explicit research assumptions; no automatic sale authority.
    for t,q in sorted(e["approved_sales"].items()):
        if t not in prices:raise ResearchError("ACCOUNT_SALE_TICKER")
        if any(o["ticker"]==t and o["side"]=="SELL" for o in orders):
            raise ResearchError("ACCOUNT_DUPLICATE_SALE")
        orders.insert(0,_order(t,q,prices[t],"SELL","APPROVED_RESEARCH_SALE",digest(e)))
    return plan,orders



def _validate_extended_base(base):
    from strategy_registry import destination_asset_tickers
    canonical=set(destination_asset_tickers())|{"SGOV"}
    benchmarks={"QQQ","SPY","NTSX","RPAR"}
    grid=set(base["frames"][0]["decision_prices"])
    if not grid<=canonical|benchmarks or not set(base["initial"]["positions"])<=grid:
        raise ResearchError("ACCOUNT_PRICE_GRID")
    for frame in base["frames"]:
        if set(frame["decision_prices"])!=grid or set(frame["execution_prices"])!=grid:
            raise ResearchError("ACCOUNT_PRICE_GRID")
    # Reuse strict chronology for each benchmark quote with a validation-only
    # slot mapping. The stored book and results retain the actual ETF ticker.
    groups=[grid&canonical] if grid&canonical else []
    groups += [{t} for t in sorted(grid&benchmarks)]
    for group in groups:
        value=deepcopy(base)
        benchmark=next(iter(group)) if len(group)==1 and group<=benchmarks else None
        value["initial"]["positions"]={t:q for t,q in value["initial"]["positions"].items() if t in group}
        if benchmark:
            value["initial"]["positions"]={"QQQM":base["initial"]["positions"].get(benchmark,0),"QLD":0}
        for f in value["frames"]:
            f["ammo_approval"]=None
            if benchmark:
                f["decision_prices"]={t:deepcopy(f["decision_prices"][benchmark]) for t in ("QQQM","QLD")}
                f["execution_prices"]={t:f["execution_prices"][benchmark] for t in ("QQQM","QLD")}
            else:
                f["decision_prices"]={t:q for t,q in f["decision_prices"].items() if t in group}
                f["execution_prices"]={t:q for t,q in f["execution_prices"].items() if t in group}
        foundation.validate_spec(value)
    # Set membership validates coverage; ordered iteration fixes replay hashes.
    return tuple(sorted(grid))


def _weighted_plan(frame,cash,lots,tickers,pending,weights,costs,mode):
    prices={t:p["value"] for t,p in frame["decision_prices"].items()}
    positions=_positions(lots,tickers)
    total=cash+math.fsum(r["amount"] for r in pending)+sum(positions[t]*prices[t] for t in tickers)
    orders=[];plan={"mode":mode,"targets":weights,"total_value_usd":total}
    sha=digest(plan)
    for t in sorted(tickers):
        target=int(total*weights.get(t,0)/prices[t])
        delta=target-int(positions[t])
        if mode=="BENCHMARK_BUY_AND_HOLD":
            delta=_max_whole_shares(cash,prices[t],costs) if weights.get(t)==1 else 0
        if delta>0:
            budget=min(cash,total*weights.get(t,0)-positions[t]*prices[t]) if not any(positions[k]*prices[k]>total*weights.get(k,0) for k in tickers) else delta*prices[t]
            orders.append(_order(t,_max_whole_shares(max(0,budget),prices[t],costs),prices[t],"BUY",mode,sha,budget=max(0,budget)))
        elif delta<0 and mode!="BENCHMARK_BUY_AND_HOLD":
            orders.append(_order(t,-delta,prices[t],"SELL",mode,sha))
    return plan,orders

def _run(spec, *, carry=None, seed_sha256=None):
    spec=deepcopy(spec)
    required={"contract","foundation","events","initial_lots","settlement_sessions","fx_spread_bps"}
    if not required<=set(spec) or set(spec)-required-{"strategy_mode","target_weights","execution_delay_sessions","slippage_bps"}:
        raise ResearchError("ACCOUNT_SPEC_KEYS")
    delay=spec.get("execution_delay_sessions",0)
    if (type(delay) is not int or not 0<=delay<=10 or
        spec.get("contract")==CONTRACT and "execution_delay_sessions" in spec or
        spec.get("contract")==DELAY_CONTRACT and "execution_delay_sessions" not in spec):
        raise ResearchError("ACCOUNT_DELAY_CONTRACT")
    slippage=spec.get("slippage_bps",0.)
    number(slippage,0,1000)
    if "slippage_bps" in spec and spec["contract"]!=DELAY_CONTRACT:raise ResearchError("ACCOUNT_SLIPPAGE_CONTRACT")
    mode=spec.get("strategy_mode","TACTICAL")
    if mode not in ("TACTICAL","STATIC_WEIGHTS","BENCHMARK_BUY_AND_HOLD"):
        raise ResearchError("ACCOUNT_STRATEGY_MODE")
    weights=spec.get("target_weights",{})
    if mode!="TACTICAL":
        if not isinstance(weights,dict) or not weights or set(weights)-set(spec["foundation"]["frames"][0]["decision_prices"]):
            raise ResearchError("ACCOUNT_TARGET_WEIGHTS")
        for weight in weights.values():number(weight,0,1)
        if sum(weights.values())>1+1e-10:raise ResearchError("ACCOUNT_TARGET_WEIGHTS")
        if mode=="BENCHMARK_BUY_AND_HOLD" and (len(weights)!=1 or sum(weights.values())!=1):
            raise ResearchError("ACCOUNT_BENCHMARK_WEIGHTS")
    if spec["contract"] not in (CONTRACT,DELAY_CONTRACT) or type(spec["settlement_sessions"]) is not int or spec["settlement_sessions"] not in (1,2):
        raise ResearchError("ACCOUNT_CONTRACT")
    number(spec["fx_spread_bps"],0,1000)
    base=spec["foundation"]
    # Foundation provides strict price chronology and scalar feature validation.
    validation=deepcopy(base)
    for f in validation["frames"]:f["ammo_approval"]=None
    tickers=_validate_extended_base(validation)
    if len(spec["events"])!=len(base["frames"]):raise ResearchError("ACCOUNT_EVENT_COUNT")
    lots=deepcopy(spec["initial_lots"])
    if not isinstance(lots,list) or len(lots)>10000:raise ResearchError("ACCOUNT_LOT_LIMIT")
    seen=set()
    for lot in lots:
        keys(lot,("id","ticker","quantity","unit_usd","unit_krw","acquired_at"))
        if lot["id"] in seen or lot["ticker"] not in tickers:raise ResearchError("ACCOUNT_LOT_ID")
        seen.add(lot["id"])
        foundation._integer(lot["quantity"],1)
        if instant(lot["acquired_at"])>instant(base["frames"][0]["decision_at"]):raise ResearchError("ACCOUNT_FUTURE_LOT")
        for k in ("unit_usd","unit_krw"):
            if lot[k] is not None:number(lot[k],0,1e15)
    if _positions(lots,tickers)!={t:base["initial"]["positions"].get(t,0) for t in tickers}:
        raise ResearchError("ACCOUNT_INITIAL_LOTS")
    cash=float(base["initial"]["cash_usd"]);pending=[];deferred=[];rows=[]
    ammo=None;gear="standby";completed=[];cycles=set();actions=set()
    previous=digest(spec);total_flow=total_fee=0.;previous_nav=None
    initial_nav=cash+sum(q*base["frames"][0]["decision_prices"][t]["value"] for t,q in _positions(lots,tickers).items())
    lots.sort(key=lambda l:(instant(l["acquired_at"]),l["id"]))
    offset=0
    if carry is not None:
        # Only the separate hash/prefix-bound research stream adapter uses this
        # internal continuation. The original public replay starts from its
        # declared initial book and keeps its original v1/v2 result contract.
        carry=deepcopy(carry)
        keys(carry,("next_index","cash","lots","pending","deferred","ammo","gear","completed","cycles","actions",
                    "previous_sha256","total_flow","total_fee","previous_nav","initial_nav","last_execution_at"))
        offset=carry["next_index"]
        foundation._integer(offset,1,10000)
        if instant(base["frames"][0]["decision_at"]) <= instant(carry["last_execution_at"]):
            raise ResearchError("ACCOUNT_CONTINUATION_TIMELINE")
        cash,lots,pending,deferred=(carry[k] for k in ("cash","lots","pending","deferred"))
        ammo,gear,completed=(carry[k] for k in ("ammo","gear","completed"))
        cycles,actions=set(carry["cycles"]),set(carry["actions"])
        previous,total_flow,total_fee=(carry[k] for k in ("previous_sha256","total_flow","total_fee"))
        previous_nav,initial_nav=carry["previous_nav"],carry["initial_nav"]
    elif seed_sha256 is not None:
        previous=seed_sha256
    def nav(prices):
        return cash+math.fsum(r["amount"] for r in pending)+math.fsum(q*prices[t] for t,q in _positions(lots,tickers).items())
    for index,(frame,event) in enumerate(zip(base["frames"],spec["events"]),start=offset):
        e=_event(event);prices={t:p["value"] for t,p in frame["decision_prices"].items()}
        decision_session=latest_completed_xnys_session(frame["decision_at"])["latest_completed_session_date"]
        execution_session=instant(frame["execution_at"]).astimezone(XNYS_TIMEZONE).date().isoformat()
        opening=previous_nav if previous_nav is not None else nav(prices)
        if index==0 and e["corporate_actions"]:
            raise ResearchError("ACCOUNT_INITIAL_ACTION_NEEDS_PRIOR_MARK")
        # Release receivables only when their stated settlement/payment date has arrived.
        cash+=math.fsum(r["amount"] for r in pending if r["due"]<=decision_session)
        pending=[r for r in pending if r["due"]>decision_session]
        action_log=[];dividend_income=0.;ca_fee=0.
        for ca in e["corporate_actions"]:
            required={"id","kind","ticker","date","known_at","source_ref"}
            if not required<=set(ca) or ca["id"] in actions or ca["ticker"] not in tickers:
                raise ResearchError("ACCOUNT_CA_ID")
            if instant(ca["known_at"])>instant(frame["decision_at"]) or ca["date"]!=decision_session or not ca["source_ref"]:
                raise ResearchError("ACCOUNT_CA_LOOKAHEAD_OR_DATE")
            actions.add(ca["id"]);t=ca["ticker"]
            if ca["kind"]=="SPLIT":
                if set(ca)!=required|{"numerator","denominator","cash_in_lieu_price"}:
                    raise ResearchError("ACCOUNT_SPLIT_FIELDS")
                foundation._integer(ca["numerator"],1,10000);foundation._integer(ca["denominator"],1,10000)
                ratio=ca["numerator"]/ca["denominator"]
                for l in lots:
                    if l["ticker"]==t:
                        l["quantity"]*=ratio
                        for k in ("unit_usd","unit_krw"):
                            if l[k] is not None:l[k]/=ratio
                qty=_positions(lots,tickers)[t];fraction=qty-math.floor(qty+1e-9)
                if fraction>1e-8:
                    px=ca["cash_in_lieu_price"];number(px,1e-12)
                    fifo=_fifo(lots,t,fraction,px,0,e["fx_rate"]);cash+=fifo["net_usd"]
                    action_log.append({"id":ca["id"],"cash_in_lieu":fifo})
            elif ca["kind"]=="DIVIDEND":
                if set(ca)!=required|{"amount_per_share_usd","withholding_fraction","payment_date"}:
                    raise ResearchError("ACCOUNT_DIVIDEND_FIELDS")
                number(ca["amount_per_share_usd"],0,1e8);number(ca["withholding_fraction"],0,1)
                if day(ca["payment_date"])<day(ca["date"]):raise ResearchError("ACCOUNT_PAYMENT_DATE")
                gross=_positions(lots,tickers)[t]*ca["amount_per_share_usd"]
                withheld=gross*ca["withholding_fraction"];net=gross-withheld
                dividend_income+=gross;ca_fee+=withheld
                pending.append({"amount":net,"due":ca["payment_date"],"source":ca["id"],"kind":"DIVIDEND"})
                action_log.append({"id":ca["id"],"gross_usd":gross,"withholding_usd":withheld,"net_usd":net})
            else:raise ResearchError("ACCOUNT_CA_UNSUPPORTED")
        # Initial values must use post-action unadjusted prices. Metrics reset is explicit.
        decision_nav_before_flow=nav(prices)
        flow=frame["contribution_usd"]
        fx_gross=e["krw_contribution"]/e["fx_rate"] if e["krw_contribution"] else 0.
        fx_fee=fx_gross*spec["fx_spread_bps"]/10000
        cash+=flow+fx_gross-fx_fee;total_flow+=flow+fx_gross
        if e["cycle_end"] is not None:
            if not ammo or e["cycle_end"]!=ammo["cycle_id"] or deferred:
                raise ResearchError("ACCOUNT_CYCLE_END")
            action_log.append({"cycle_end":ammo["cycle_id"],"unused_fixed_ammo_usd":max(0,ammo["initial_ammo_usd"]-ammo.get("spent_usd",0))})
            ammo=None;gear="standby";completed=[]
        if e["cycle_start"] is not None:
            if ammo or e["cycle_start"] in cycles or not isinstance(e["cycle_start"],str) or not e["cycle_start"]:
                raise ResearchError("ACCOUNT_CYCLE_START")
            if not frame["signals"]["data_ready"] or frame["signals"]["qqq_mdd"]>-.10:
                raise ResearchError("ACCOUNT_CYCLE_WITHOUT_ENGAGEMENT")
            if e["approved_sales"]:raise ResearchError("ACCOUNT_CYCLE_SALES_NOT_SETTLED")
            cycles.add(e["cycle_start"])
            pos=_positions(lots,tickers)
            # SGOV counts once, available cash separately gates fills.
            equiv=cash+pos.get("SGOV",0)*prices.get("SGOV",0)
            if equiv<=0:raise ResearchError("ACCOUNT_NO_SETTLED_AMMO")
            ammo=build_ammo_snapshot(cash_equiv_usd=equiv,as_of_date=decision_session,portfolio_revision=index,
                    cash_reconciliation_date=decision_session,cycle_id=e["cycle_start"],approved_at=frame["decision_at"],
                    evidence={"origin":"EXPLICIT_RESEARCH_ASSUMPTION","decision_input_sha256":digest({"decision_at":frame["decision_at"],"prices":frame["decision_prices"],
                      "signals":frame["signals"],"signal_source":frame["signal_source"],"positions":pos,"settled_cash":cash,"pending":pending})})
            completed=[]
        if mode=="TACTICAL":
            plan,new_orders=_plan(frame,cash,lots,tickers,pending,gear,ammo,completed,e,base["costs"])
        else:
            if e["cycle_start"] or e["cycle_end"] or e["approved_sales"]:
                raise ResearchError("ACCOUNT_WEIGHTED_EXPLICIT_ACTION")
            plan,new_orders=_weighted_plan(frame,cash,lots,tickers,pending,weights,base["costs"],mode)
            if e["action"]=="HOLD" and mode=="STATIC_WEIGHTS":new_orders=[]
        previous_deferred=deferred;deferred=[]
        pending_keys={(o["ticker"],o["side"],o["purpose"]) for o in previous_deferred}
        suppressed_pending_orders=[o for o in new_orders if (o["ticker"],o["side"],o["purpose"]) in pending_keys]
        new_orders=[o for o in new_orders if (o["ticker"],o["side"],o["purpose"]) not in pending_keys]
        if spec["contract"]==DELAY_CONTRACT:
            new_orders=[{**o,"eligible_session":_session_after(execution_session,delay) if delay else execution_session,
                         "created_at":frame["decision_at"]} for o in new_orders]
        orders=previous_deferred+new_orders
        if len({(o["ticker"],o["side"],o["purpose"]) for o in orders})!=len(orders):
            raise ResearchError("ACCOUNT_PENDING_ORDER_DUPLICATE")
        # Fix the plan at decision; execution prices may reject but never resize.
        cash+=math.fsum(r["amount"] for r in pending if r["due"]<=execution_session)
        pending=[r for r in pending if r["due"]>execution_session]
        pre_fill=nav(frame["execution_prices"]);fills=[];fees=0.;volume=0.
        for order in sorted(orders,key=lambda o:0 if o["side"]=="SELL" else 1):
            t,q=order["ticker"],order["quantity"]
            foundation._integer(q)
            mark=frame["execution_prices"][t]
            px=mark*(1+slippage/10000 if order["side"]=="BUY" else 1-slippage/10000)
            slip=abs(q*(px-mark))
            notional=q*px;fee=_commission(notional,base["costs"]) if q else 0
            fill={**order,"status":"FILLED","executed_on":execution_session,"fill_price":None}
            if order in previous_deferred and any(ca["ticker"]==t for ca in e["corporate_actions"]):
                fill["status"]="CANCELLED_CORPORATE_ACTION"
            elif q==0:fill["status"]="NO_WHOLE_SHARE"
            elif order.get("eligible_session",execution_session)>execution_session:
                fill["status"]="DELAY_PENDING"
                deferred.append(order)
            elif (order["side"]=="BUY" and px>order["limit"]+1e-9 or
                  order["side"]=="SELL" and px<order["limit"]-1e-9):fill["status"]="LIMIT_NOT_FILLED"
            elif order["side"]=="SELL" and fee>=notional:
                fill["status"]="BLOCKED_SALE_COST"
            elif order["side"]=="SELL":
                if q>_positions(lots,tickers)[t]+1e-8:raise ResearchError("ACCOUNT_OVERSELL")
                fifo=_fifo(lots,t,q,px,fee,e["fx_rate"])
                due=_session_after(execution_session,spec["settlement_sessions"])
                pending.append({"amount":fifo["net_usd"],"due":due,"source":order["plan_sha256"],"kind":"SALE"})
                fill["fifo"]=fifo
            elif notional+fee>cash+1e-9:
                fill["status"]="AWAITING_SETTLEMENT" if any(r["kind"]=="SALE" for r in pending) else "BLOCKED_CASH"
                # One bounded deferral; no fabricated future fill at end of data.
                if fill["status"]=="AWAITING_SETTLEMENT" and order not in previous_deferred:
                    deferred.append(order)
            else:
                cap_order={"ticker":t,"quantity":q,"limit_price_usd":order["limit"],"purpose":order["purpose"]}
                cap_fill={"status":"FILLED"}
                if mode=="TACTICAL":
                    controls=frame["signals"]
                    if not controls["data_ready"] or controls["risk_buys_blocked"] or t in controls["blocked_buy_tickers"]:
                        cap_fill={"status":"BLOCKED_CURRENT_INPUT"}
                    else:
                        _,_,cap_fill=foundation._fill_order(cap_order,cash=cash+math.fsum(r["amount"] for r in pending),positions=_positions(lots,tickers),
                            frame=frame,costs=base["costs"],market_state=foundation._market_state(controls),engaged=ammo is not None)
                if cap_fill["status"]=="FILLED" and slippage and mode=="TACTICAL":
                    pos=_positions(lots,tickers);pos[t]+=q
                    next_cash=cash+math.fsum(r["amount"] for r in pending)-notional-fee
                    mvs,raw,equiv=foundation._valuation(next_cash,pos,frame["execution_prices"])
                    total=foundation._nav(next_cash,pos,frame["execution_prices"])
                    weights={k:v/total*100 for k,v in raw.items()};weights["CASH_EQUIV"]=equiv/total*100
                    bands=effective_bands(foundation._market_state(frame["signals"]),economic_quadrant=frame["signals"]["economic_quadrant"],
                                          qld_effective_cap_pct=frame["signals"]["qld_cap_pct"],weights_pct=weights,deep_buy_engaged=ammo is not None)
                    cap=(bands.get(t) or {}).get("hard_cap")
                    if cap is not None and mvs[t]/total>cap+1e-10:cap_fill={"status":"BLOCKED_POST_FILL_CAP"}
                    if order["purpose"]=="DEEP_BUY":
                        context={"total_value_usd":foundation._nav(cash+math.fsum(r["amount"] for r in pending),_positions(lots,tickers),frame["execution_prices"]),
                                 "market_values":{k:v*frame["execution_prices"][k] for k,v in _positions(lots,tickers).items()},
                                 "deep_buy_qld_cap_pct":frame["signals"]["qld_cap_pct"]}
                        check=foundation._deep_buy_cap_quantity(context,t,q,px,base["costs"])
                        if check["quantity"]!=q:cap_fill={"status":"BLOCKED_POST_FILL_CAP"}
                if cap_fill["status"]!="FILLED":fill["status"]=cap_fill["status"]
                elif order["budget"] is not None and notional+fee>order["budget"]+1e-8:
                    fill["status"]="BLOCKED_FIXED_BUDGET"
                else:
                    cash-=notional+fee
                    lots.append({"id":f"buy-{index}-{len(fills)}","ticker":t,"quantity":q,
                                 "unit_usd":(notional+fee)/q,"unit_krw":(notional+fee)/q*e["fx_rate"] if e["fx_rate"] else None,
                                 "acquired_at":frame["execution_at"]})
                    if order["purpose"]=="DEEP_BUY":
                        if order["tranche"] in completed:raise ResearchError("ACCOUNT_TRANCHE_DUPLICATE")
                        completed.append(order["tranche"])
                        ammo["spent_usd"]=ammo.get("spent_usd",0)+notional+fee
                        gear={"SCOUT":"scout_qqq","MAIN1":"main_qqq","MAIN2":"main_qld"}.get(order["tranche"],gear)
            if fill["status"]=="FILLED":
                fill.update(fill_price=px,commission_usd=fee,notional_usd=notional)
                if spec["contract"]==DELAY_CONTRACT:fill["slippage_usd"]=slip
                fees+=fee+slip;volume+=notional
            fills.append(fill)
        after=nav(frame["execution_prices"])
        if cash< -1e-8 or abs(pre_fill-after-fees)>max(1e-7,pre_fill*1e-10):
            raise ResearchError("ACCOUNT_CAPITAL_CONSERVATION")
        total_fee+=fees+fx_fee+ca_fee
        body={"index":index,"decision_at":frame["decision_at"],"execution_at":frame["execution_at"],
              "previous_sha256":previous,"plan":plan,"suppressed_pending_orders":suppressed_pending_orders,"fills":fills,"actions":action_log,
              "cash_usd":cash,"unsettled":deepcopy(pending),"deferred_orders":deepcopy(deferred),
              "positions":_positions(lots,tickers),"nav_usd":after,"flow_usd":flow+fx_gross,
              "fees_usd":fees+fx_fee+ca_fee,"dividend_gross_usd":dividend_income,"traded_notional_usd":volume,
              "ammo":deepcopy(ammo),"completed_tranches":list(completed),
              "conservation":{"pre_fill_nav":pre_fill,"post_fill_nav":after,"fill_fees":fees},
              "return":(decision_nav_before_flow/opening)*(after/(decision_nav_before_flow+flow+fx_gross))-1 if opening>0 and decision_nav_before_flow+flow+fx_gross>0 else None}
        row={"payload":body,"sha256":digest(body)};rows.append(row);previous=row["sha256"];previous_nav=after
    payload={"contract":spec["contract"],"input_sha256":digest(spec),"rows":rows,"final_lots":lots,
             "initial_nav_usd":initial_nav,"total_flow_usd":total_flow,"total_cost_usd":total_fee,"cycles":sorted(cycles),
             "scope":"CANONICAL_PLAN_RESEARCH_LEDGER_WITH_DECLARED_TACTICAL_INPUTS",
             "data_kind":base["data_kind"],"strategy_mode":mode,"settlement_sessions":spec["settlement_sessions"],"price_semantics":"USD_UNADJUSTED_CLOSE",
             "fifo_supported":True,"corporate_actions_supported":["SPLIT","DIVIDEND"],
             "tax_assessment":"BASIS_AND_FX_RESEARCH_ONLY_NO_ACTUAL_TAX_CERTIFICATION",
             "momentum_source_reconstruction":"NOT_IMPLEMENTED",
             "full_v2_control_certified":False,"source_authenticity_certified":False,
             "production_connected":False,"execution_authority":False,"acceptance_criteria":"UNSET"}
    if spec["contract"]==DELAY_CONTRACT:
        payload["execution_delay_sessions"]=delay
        payload["slippage_bps"]=slippage
        payload["slippage_model"]="ADVERSE_CLOSE_MARK_LIMIT_RESPECTED_NOT_ACTUAL_INTRADAY_FILL"
        payload["delay_model"]="FIXED_ORDER_LIMIT_QUANTITY_CURRENT_CONTROL_RECHECK_ACTUAL_FILL_SETTLEMENT"
    if len(encode(payload))>4_000_000:raise ResearchError("ACCOUNT_RESULT_LIMIT")
    if base["engine_identity"]!=foundation.engine_identity():raise ResearchError("ACCOUNT_ENGINE_CHANGED")
    result={"payload":payload,"sha256":digest(payload)}
    if carry is not None or seed_sha256 is not None:
        continuation={"next_index":offset+len(rows),"cash":cash,"lots":deepcopy(lots),"pending":deepcopy(pending),
            "deferred":deepcopy(deferred),"ammo":deepcopy(ammo),"gear":gear,"completed":list(completed),
            "cycles":sorted(cycles),"actions":sorted(actions),"previous_sha256":previous,"total_flow":total_flow,
            "total_fee":total_fee,"previous_nav":previous_nav,"initial_nav":initial_nav,
            "last_execution_at":base["frames"][-1]["execution_at"]}
        return {"result":result,"carry":continuation}
    return result


def replay(spec):
    return _run(spec)


def verify_result(spec,result):
    if digest(result["payload"])!=result["sha256"] or replay(spec)!=result:
        raise ResearchError("ACCOUNT_RESULT_MISMATCH")
    return True

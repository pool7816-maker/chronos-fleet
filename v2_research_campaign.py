"""Equal-capital/accounting controls and declared OOS; never strategy promotion."""
from copy import deepcopy
import math
from research_observations import ResearchError, digest, instant, day
from analyzers.adaptive_engine import effective_bands
from analyzers.execution_lineage import trading_sessions_after
from research_replay import _metrics
import v2_account_replay as account
import v2_replay as foundation

CONTRACT="chronos.v2_research_campaign.v1"
UI_MODES={"ACCOUNT_PATH":"단일 계좌 경로", "COMMON_COMPARISON":"동일 자본 통제군 비교"}
BENCHMARKS=("QQQ","SPY","NTSX","RPAR")


def _metrics_account(result, start=None):
    rows=[r["payload"] for r in result["payload"]["rows"] if start is None or r["payload"]["execution_at"][:10]>=start]
    if not rows:return None
    adapted=[{"return":r["return"],"cost":r["fees_usd"],"traded_notional":r["traded_notional_usd"],
              "pre_trade_nav":r["conservation"]["pre_fill_nav"]} for r in rows]
    if any(r["return"] is None for r in adapted):raise ResearchError("CAMPAIGN_RETURN_UNAVAILABLE")
    m=_metrics(adapted)
    m["longest_underwater_observations"]=m.pop("longest_underwater_sessions")
    elapsed=(instant(rows[-1]["execution_at"])-instant(rows[0]["decision_at"])).total_seconds()/86400
    growth=1+m["twr_pct"]/100
    m["annualized_twr_pct"]=(growth**(365.25/elapsed)-1)*100 if elapsed>=365 and growth>0 else None
    m["average_cash_weight_pct"]=sum(r["cash_usd"]/r["nav_usd"]*100 for r in rows)/len(rows)
    m["observations"]=len(rows)
    m["terminal_nav_usd"]=rows[-1]["nav_usd"]
    # Inputs have nonnegative contributions and a single terminal liquidation,
    # so this conventional XIRR has one sign change. Short windows remain unset.
    all_rows=[r["payload"] for r in result["payload"]["rows"]]
    base_date=instant(all_rows[0]["decision_at"])
    years=(instant(all_rows[-1]["execution_at"])-base_date).total_seconds()/(365.25*86400)
    m["money_weighted_irr_pct"]=None
    if start is None and years>=1:
        # Initial capital is frozen at the first decision, before future fills.
        initial=result["payload"]["initial_nav_usd"]
        flows=[(0.,-initial)]
        flows += [((instant(r["decision_at"])-base_date).total_seconds()/(365.25*86400),-r["flow_usd"]) for r in all_rows]
        flows.append((years,all_rows[-1]["nav_usd"]))
        def npv(rate):
            total=0.
            for when,amount in flows:
                try:total+=amount/math.exp(when*math.log1p(rate))
                except OverflowError:continue
                except ZeroDivisionError:return math.copysign(math.inf,amount)
            return total
        lo,hi=-.999999,1000.
        if npv(lo)*npv(hi)<0:
            for _ in range(100):
                mid=(lo+hi)/2
                if npv(mid)>0:lo=mid
                else:hi=mid
            m["money_weighted_irr_pct"]=(lo+hi)/2*100
    m["sampling"]="DAILY_COMPLETE" if all(trading_sessions_after(a["execution_at"][:10],b["execution_at"][:10])==1
                          for a,b in zip(rows,rows[1:])) else "SPARSE_DECISIONS_ONLY"
    # Actual price history/public-release, independent episodes and broker tax
    # are not authenticated by this numerical replay.
    return m


def _standard_book(spec):
    initial=spec["foundation"]["initial"]
    if spec["initial_lots"] or any(initial["positions"].values()):
        raise ResearchError("CAMPAIGN_STANDARD_COMMON_START_REQUIRES_CASH_ONLY")
    if initial["cash_usd"]<=0:raise ResearchError("CAMPAIGN_INITIAL_CAPITAL")


def _control(spec,ticker):
    value=deepcopy(spec);value["strategy_mode"]="BENCHMARK_BUY_AND_HOLD"
    value["target_weights"]={ticker:1.}
    for e in value["events"]:
        e.pop("cycle_start",None);e.pop("cycle_end",None);e.pop("approved_sales",None)
        e["action"]="CONTRIBUTION"
    return value


def run(spec,*,oos_start=None,preregistered_at=None,episodes=(),cost_bps=()):
    _standard_book(spec)
    grid=set(spec["foundation"]["frames"][0]["decision_prices"])
    if "QQQ" not in grid:
        raise ResearchError("CAMPAIGN_PRIMARY_QQQ_PRICE_MISSING_NO_PROXY")
    if oos_start is not None:
        day(oos_start)
        if oos_start not in {f["execution_at"][:10] for f in spec["foundation"]["frames"]}:
            raise ResearchError("CAMPAIGN_OOS_NOT_IN_GRID")
    first=instant(spec["foundation"]["frames"][0]["decision_at"])
    frozen=instant(preregistered_at) if preregistered_at else None
    if frozen and frozen>first:
        qualification="RETROSPECTIVE_NOT_OOS"
    elif frozen:
        qualification="DECLARED_UNVERIFIED_PREREGISTRATION"
    else:qualification="NOT_PREREGISTERED"
    if len(episodes)>50:raise ResearchError("CAMPAIGN_EPISODE_LIMIT")
    ordered=sorted(episodes,key=lambda e:e["start"])
    last=None;ids=set()
    for e in ordered:
        if set(e)!={"id","start","end","evidence_sha256"} or e["id"] in ids or day(e["start"])>day(e["end"]):
            raise ResearchError("CAMPAIGN_EPISODE")
        if last and e["start"]<=last:raise ResearchError("CAMPAIGN_OVERLAPPING_EPISODES")
        if not isinstance(e["evidence_sha256"],str) or len(e["evidence_sha256"])!=64:
            raise ResearchError("CAMPAIGN_EPISODE_EVIDENCE")
        last=e["end"];ids.add(e["id"])
    variants={"FULL_TACTICAL_DECLARED":deepcopy(spec)}
    static=deepcopy(spec);static["strategy_mode"]="STATIC_WEIGHTS"
    bands=effective_bands("Green")
    weights={t:b["target"] for t,b in bands.items() if t!="CASH_EQUIV" and b.get("target")}
    if not set(weights)<=grid:raise ResearchError("CAMPAIGN_V2_CORE_PRICE_MISSING")
    static["target_weights"]=weights
    for e in static["events"]:
        e.pop("cycle_start",None);e.pop("cycle_end",None);e.pop("approved_sales",None)
        e["action"]="CONTRIBUTION"
    variants["STATIC_V2"]=static
    band=deepcopy(spec)
    for e in band["events"]:
        e.pop("cycle_start",None);e.pop("cycle_end",None);e.pop("approved_sales",None)
        if e.get("action") not in ("HARD_CAP","CONTRIBUTION","HOLD"):e["action"]="CONTRIBUTION"
    variants["BAND_V2"]=band
    for t in BENCHMARKS:
        if t in grid:variants[t]=_control(spec,t)
    results={}
    for name,value in variants.items():
        r=account.replay(value)
        results[name]={"input_sha256":digest(value),"ledger":r,
                       "metrics":_metrics_account(r),"oos_metrics":_metrics_account(r,oos_start) if oos_start else None}
    baseline=results["QQQ"]["metrics"]
    comparisons={}
    for name,value in results.items():
        if name=="QQQ":continue
        m=value["metrics"]
        comparisons[name]={"twr_difference_pp":m["twr_pct"]-baseline["twr_pct"],
                           "observed_mdd_reduction_pp":m["mdd_pct"]-baseline["mdd_pct"],
                           "cost_difference_usd":m["cost_usd"]-baseline["cost_usd"]}
    if len(cost_bps)>8:raise ResearchError("CAMPAIGN_SENSITIVITY_LIMIT")
    sensitivity=[]
    for bps in cost_bps:
        if not isinstance(bps,(int,float)) or isinstance(bps,bool) or not 0<=bps<=500:
            raise ResearchError("CAMPAIGN_SENSITIVITY")
        block={}
        for name,value in variants.items():
            altered=deepcopy(value);altered["foundation"]["costs"]["commission_bps"]=bps
            r=account.replay(altered);block[name]=_metrics_account(r)
        sensitivity.append({"commission_bps":bps,"metrics":block})
    flow_hashes={digest([{"usd":f["contribution_usd"],"krw":e.get("krw_contribution",0),"fx":e.get("fx_rate")}
                  for f,e in zip(v["foundation"]["frames"],v["events"])]) for v in variants.values()}
    if len(flow_hashes)!=1:raise ResearchError("CAMPAIGN_UNEQUAL_FLOWS")
    body={"contract":CONTRACT,"input_sha256":digest(spec),"engine_identity":foundation.engine_identity(),
          "results":results,"comparisons_to_qqq":comparisons,"cost_sensitivity":sensitivity,
          "common_flow_sha256":next(iter(flow_hashes)),
          "oos_start":oos_start,"oos_qualification":qualification,"declared_episodes":ordered,
          "episode_independence_certified":False,"data_kind":spec["foundation"]["data_kind"],
          "declared_valid_decision_observations":sum(f["signals"]["data_ready"] for f in spec["foundation"]["frames"]),
          "actual_authenticated_observations":None,"actual_independent_episodes":None,
          "gate_90_observations_5_episodes":"UNVERIFIED_NO_PROMOTION",
          "acceptance_criteria":"UNSET","promotion_eligible":False,
          "missing_benchmark_prices":[t for t in BENCHMARKS if t not in grid],
          "tactical_sources":"PROVIDED_FROZEN_INPUTS_NOT_FULL_SOURCE_RECONSTRUCTION",
          "source_authenticity_certified":False,"execution_authority":False,"production_connected":False}
    return {"payload":body,"sha256":digest(body)}


def verify_result(spec,result,**options):
    if digest(result["payload"])!=result["sha256"] or run(spec,**options)!=result:
        raise ResearchError("CAMPAIGN_RESULT_MISMATCH")
    return True

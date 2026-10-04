"""Offline full-path rolling metrics, declared-control ablations and actual fill delays."""
from copy import deepcopy
from datetime import date
from research_observations import ResearchError,digest,day,encode
from v2_research_campaign import run as campaign,_metrics_account,_standard_book
from analyzers.execution_lineage import trading_sessions_after,XNYS_TIMEZONE
from research_observations import instant
import v2_account_replay as account

CONTRACT="chronos.v2_research_robustness.v1"
ABLATIONS={"CORE_LAYERS":"Layer 0·1 경보 제외", "EXPOSURE_CAP":"추가 QLD 상한 제외",
           "BUY_RESTRICTIONS":"매수 제한·파킹 제외", "CYCLE_EXECUTION":"분할 매수 사이클 제외"}
UI_MODES={"ACCOUNT_PATH":"단일 계좌 경로","COMMON_COMPARISON":"동일 자본 통제군 비교","ROBUSTNESS":"기간·전술 제외·비용·체결 지연 비교"}


def _date(at):return instant(at).astimezone(XNYS_TIMEZONE).date()


def window_metrics(result,start,end):
    """Keep prior capital, lots, latches, pending orders and flows; only score a window."""
    rows=[r for r in result["payload"]["rows"] if day(start)<=_date(r["payload"]["execution_at"])<=day(end)]
    if not rows:return None
    selected={"payload":{**result["payload"],"rows":rows}}
    m=_metrics_account(selected)
    m["money_weighted_irr_pct"]=None  # Window IRR needs its own opening flows; not whole-path capital.
    m["window_start"]=start;m["window_end"]=end
    return m


def rolling(result,years=(1,3,5,10)):
    rows=result["payload"]["rows"];start=_date(rows[0]["payload"]["decision_at"])
    ends={(_date(r["payload"]["execution_at"]).year,_date(r["payload"]["execution_at"]).month):_date(r["payload"]["execution_at"]) for r in rows}
    output={}
    for years_count in years:
        if type(years_count) is not int or years_count not in (1,3,5,10):raise ResearchError("ROBUSTNESS_WINDOW")
        windows=[]
        for end in ends.values():
            try:begin=end.replace(year=end.year-years_count)
            except ValueError:begin=end.replace(year=end.year-years_count,day=28)
            if begin<start:continue
            windows.append(window_metrics(result,begin.isoformat(),end.isoformat()))
        output[str(years_count)]={"state":"CALCULATED" if windows else "INSUFFICIENT_CALENDAR_HISTORY",
                                 "windows":windows,"path_state_reset":False}
    return output


def ablate(spec,code):
    if code not in ABLATIONS:raise ResearchError("ROBUSTNESS_ABLATION_CODE")
    value=deepcopy(spec)
    for f,e in zip(value["foundation"]["frames"],value["events"]):
        s=f["signals"]
        if code=="CORE_LAYERS":s.update(layer0_active=False,layer1_score=0)
        elif code=="EXPOSURE_CAP":s["qld_cap_pct"]=None
        elif code=="BUY_RESTRICTIONS":s.update(risk_buys_blocked=False,blocked_buy_tickers=[],contribution_park_fraction=0.)
        elif code=="CYCLE_EXECUTION":
            e.pop("cycle_start",None);e.pop("cycle_end",None)
            if e.get("action")=="DEEP_BUY":e["action"]="CONTRIBUTION"
        # Never turn off data_ready, fake a market drawdown or derive individual
        # rules from aggregated caps. These are declared feature-group experiments.
    return value


def run(spec,*,ablations=(),cost_bps=(7.,15.,30.),delay_sessions=(0,1,2),slippage_bps=(),oos_start=None):
    _standard_book(spec)
    if len(set(ablations))!=len(ablations) or len(ablations)>4 or len(cost_bps)>5 or len(delay_sessions)>4 or len(slippage_bps)>5:
        raise ResearchError("ROBUSTNESS_VARIANT_LIMIT")
    complete=all(trading_sessions_after(_date(a["execution_at"]).isoformat(),_date(b["execution_at"]).isoformat())==1
                 for a,b in zip(spec["foundation"]["frames"],spec["foundation"]["frames"][1:]))
    base=campaign(spec,oos_start=oos_start)
    full=base["payload"]["results"]["FULL_TACTICAL_DECLARED"]["ledger"]
    variants={}
    def add(name,v):
        comparison=campaign(v,oos_start=oos_start)
        r=comparison["payload"]["results"]["FULL_TACTICAL_DECLARED"]["ledger"]
        variants[name]={"input_sha256":digest(v),"result_sha256":r["sha256"],"metrics":_metrics_account(r),
                        "same_assumption_control_metrics":{k:d["metrics"] for k,d in comparison["payload"]["results"].items() if k!="FULL_TACTICAL_DECLARED"},
                        "comparisons_to_qqq":comparison["payload"]["comparisons_to_qqq"]["FULL_TACTICAL_DECLARED"],
                        "unfilled_end_orders":r["payload"]["rows"][-1]["payload"]["deferred_orders"]}
    for code in ablations:add("WITHOUT_"+code,ablate(spec,code))
    for bps in cost_bps:
        from research_observations import number
        number(bps,0,1000)
        v=deepcopy(spec);v["foundation"]["costs"]["commission_bps"]=bps
        add("COST_"+str(bps),v)
    for delay in delay_sessions:
        if type(delay) is not int or not 0<=delay<=10:raise ResearchError("ROBUSTNESS_DELAY")
        if not complete and delay:raise ResearchError("ROBUSTNESS_DELAY_REQUIRES_COMPLETE_SESSION_GRID")
        v=deepcopy(spec);v["contract"]=account.DELAY_CONTRACT;v["execution_delay_sessions"]=delay
        add("DELAY_"+str(delay),v)
    for bps in slippage_bps:
        from research_observations import number
        number(bps,0,1000)
        v=deepcopy(spec);v.update(contract=account.DELAY_CONTRACT,execution_delay_sessions=0,slippage_bps=bps)
        add("SLIPPAGE_"+str(bps),v)
    body={"contract":CONTRACT,"input_sha256":digest(spec),"campaign":base,"rolling":rolling(full),"variants":variants,
          "control_scope":"DECLARED_FEATURE_GROUPS_NOT_INDIVIDUAL_SOURCE_TACTICS",
          "price_and_signal_provenance":"STRICT_AS_OF_DECLARED_INPUTS", "missing_full_tactical_sources":True,
          "actual_observations":None,"independent_episodes":None,"acceptance_criteria":"UNSET",
          "full_v2_control_certified":False,"source_authenticity_certified":False,
          "production_connected":False,"execution_authority":False}
    if len(encode(body))>16_000_000:raise ResearchError("ROBUSTNESS_RESULT_LIMIT")
    return {"payload":body,"sha256":digest(body)}

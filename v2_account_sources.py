"""Explicit source-to-account bridge, exact Fridays and stable as-of decision refs."""
from copy import deepcopy
from datetime import datetime,timezone
from research_observations import ResearchError,keys,instant,day,number,digest,encode
import v2_signal_replay as signals
import v2_account_replay as account

MODES={"METHODOLOGY_PERSISTENCE":"방법론 지속·해제 연구", "RUNTIME_CORE":"기존 생산 코어 재현 비교"}


def _project_sources(signal_spec):
    raw=deepcopy(signal_spec);projected=deepcopy(raw)
    kept=[];ignored=[]
    now=datetime.now(timezone.utc)
    if len(raw["records"])>10000 or len(encode(raw))>4_000_000:raise ResearchError("ACCOUNT_SOURCE_RECORD_LIMIT")
    for r in raw["records"]:
        keys(r,("series","unit","observation_date","value","observed_at","released_at","retrieved_at","vintage","source_ref"))
        if r["series"] not in signals.SERIES or r["unit"]!=signals.SERIES[r["series"]][1]:
            raise ResearchError("ACCOUNT_SOURCE_UNIT")
        observed=day(r["observation_date"])
        a,b,c=(instant(r[k]) for k in ("observed_at","released_at","retrieved_at"))
        number(r["value"])
        if not a<=b<=c<=now:raise ResearchError("ACCOUNT_SOURCE_CHRONOLOGY")
        if r["series"]=="INDEED_POSTINGS" and observed.weekday()!=4:
            ignored.append(digest(r));continue
        if r["series"]=="NFCI_LEVERAGE" and observed.weekday()!=4:
            raise ResearchError("ACCOUNT_NFCI_EXACT_FRIDAY")
        kept.append(r)
    projected["records"]=kept
    return raw,projected,kept,ignored


def _apply_frame(frame,row,kept,mode):
    p=row["payload"];core=p["runtime_core"];method=p["methodology_reference"]
    chosen=core if mode=="RUNTIME_CORE" else method
    ready=core["data_ready"] and (mode=="RUNTIME_CORE" or method["fully_initialized"])
    original=frame["signals"]["data_ready"]
    if type(original) is not bool:raise ResearchError("ACCOUNT_SOURCE_GATE_BOOLEAN")
    for k in ("qqq_mdd","sma20_confirmed","sma60_confirmed"):
        frame["signals"][k]=core[k]
    frame["signals"]["layer0_active"]=bool(chosen["layer0_active"])
    frame["signals"]["layer1_score"]=chosen["layer1_score"] if chosen["layer1_score"] is not None else 0
    frame["signals"]["data_ready"]=original and ready
    used=[r for r in kept if instant(r["retrieved_at"])<=instant(frame["decision_at"])]
    if not used:raise ResearchError("ACCOUNT_SOURCE_UNAVAILABLE")
    # As-of identity excludes the whole file hash/chain root, which contains
    # future records. Such records can alter final receipts, never this plan.
    ref=digest({"decision_at":frame["decision_at"],"mode":mode,"core":core,
                "methodology":method,"selected_sources":p["selected_sources"]})
    frame["signal_source"]={"observed_at":min(used,key=lambda r:instant(r["observed_at"]))["observed_at"],
          "released_at":max(used,key=lambda r:instant(r["released_at"]))["released_at"],
          "retrieved_at":max(used,key=lambda r:instant(r["retrieved_at"]))["retrieved_at"],
          "vintage":ref,"source_ref":"as-of-source-reference:"+ref}


def replay(signal_spec,account_spec,mode="METHODOLOGY_PERSISTENCE"):
    if mode not in MODES:raise ResearchError("ACCOUNT_SOURCE_MODE")
    raw,projected,kept,ignored=_project_sources(signal_spec)
    signal_result=signals.replay(projected)
    book=deepcopy(account_spec)
    frames=book["foundation"]["frames"]
    if (book["foundation"]["data_kind"]!=raw["data_kind"]
            or [f["decision_at"] for f in frames]!=raw["decision_at"]):
        raise ResearchError("ACCOUNT_SOURCE_GRID_OR_KIND")
    for frame,row in zip(frames,signal_result["payload"]["rows"]):
        _apply_frame(frame,row,kept,mode)
    result=account.replay(book)
    p={"contract":"chronos.v2_source_account_bridge.v1","mode":mode,"raw_signal_input_sha256":digest(raw),
       "signal_result":signal_result,"derived_account_spec":book,"account_result":result,
       "ignored_non_friday_indeed_record_hashes":ignored,
       "derived_core_features":["layer0_active","layer1_score","qqq_mdd","sma20_confirmed","sma60_confirmed","data_ready"],
       "remaining_tactical_controls":"PROVIDED_FROZEN_INPUTS",
       "source_authenticity_certified":False,"full_v2_control_certified":False,
       "production_connected":False,"execution_authority":False}
    return {"payload":p,"sha256":digest(p)}

"""Bounded, resumable research book using the unchanged account step arithmetic.

Carries cash, FIFO lots, receivables, deferred orders, fixed ammo and gear. Signal
features remain supplied declarations; upstream tactical/latch reconstruction is
not claimed. No database, downloads, production wiring or automatic promotion.
"""
from copy import deepcopy
import hashlib
from importlib import metadata
from pathlib import Path
import platform
import re
import sys

import v2_account_replay as account
import v2_replay as foundation
from research_observations import ResearchError, digest, encode, instant, keys
from analyzers.execution_lineage import latest_completed_xnys_session

CONTRACT="chronos.v2_account_stream.v1"
CHECKPOINT="chronos.v2_account_stream_checkpoint.v1"
RESULT="chronos.v2_account_stream_result.v1"
MAX_CHUNK=256
MAX_FRAMES=10000
MAX_BYTES=4_000_000


def environment_identity():
    raw=(Path(__file__).resolve().parent/"requirements.txt").read_bytes().replace(b"\r\n",b"\n")
    versions={}
    for line in raw.decode("utf-8-sig").splitlines():
        text=line.split("#",1)[0].strip()
        if not text:continue
        if not re.fullmatch(r"[A-Za-z0-9_.-]+==[^\s;]+",text):
            raise ResearchError("ACCOUNT_STREAM_UNPINNED_DEPENDENCY")
        name=text.split("==",1)[0]
        try:versions[name]=metadata.version(name)
        except metadata.PackageNotFoundError:
            raise ResearchError("ACCOUNT_STREAM_DEPENDENCY_UNAVAILABLE") from None
    return {"python":sys.version,"implementation":sys.implementation.name,"os":platform.platform(),
            "machine":platform.machine(),"requirements_sha256":hashlib.sha256(raw).hexdigest(),"versions":versions}


def _sha(value):
    if not isinstance(value,str) or not re.fullmatch(r"[0-9a-f]{64}",value):
        raise ResearchError("ACCOUNT_STREAM_SHA_REQUIRED")
    return value


def header_from_spec(spec):
    value=deepcopy(spec)
    frames=value["foundation"].pop("frames")
    value.pop("events")
    return {"contract":CONTRACT,"account":value,"price_grid":sorted(frames[0]["decision_prices"]),"environment":environment_identity()}


def _header(header):
    keys(header,("contract","account","price_grid","environment"))
    if header["contract"] != CONTRACT or len(encode(header))>MAX_BYTES//2:
        raise ResearchError("ACCOUNT_STREAM_HEADER")
    if header["environment"] != environment_identity():
        raise ResearchError("ACCOUNT_STREAM_ENVIRONMENT_CHANGED")
    value=header["account"]
    keys(value,("contract","foundation","initial_lots","settlement_sessions","fx_spread_bps"),
         ("strategy_mode","target_weights","execution_delay_sessions","slippage_bps"))
    if value["contract"] not in {account.CONTRACT,account.DELAY_CONTRACT}:
        raise ResearchError("ACCOUNT_STREAM_ACCOUNT_CONTRACT")
    base=value["foundation"]
    keys(base,("contract","engine_identity","data_kind","execution_model","price_semantics","initial","costs"))
    if base["engine_identity"] != foundation.engine_identity():
        raise ResearchError("ACCOUNT_STREAM_ENGINE_CHANGED")
    grid=header["price_grid"]
    if not isinstance(grid,list) or not grid or len(grid)>100 or any(not isinstance(t,str) for t in grid) or grid != sorted(set(grid)):
        raise ResearchError("ACCOUNT_STREAM_PRICE_GRID")
    return header


def begin(header):
    header=deepcopy(_header(header))
    seed=digest(header)
    payload={"contract":CHECKPOINT,"header":header,"header_sha256":seed,"count":0,"carry":None,
        "input_prefix_sha256":seed,"row_head_sha256":seed,
        "metrics":{"linked_index":100.,"peak_index":100.,"mdd_decimal":0.,"returns_complete":True,
                   "traded_notional_usd":0.,"first_decision_at":None,"first_execution_at":None,"last_execution_at":None,
                   "consecutive_execution_sessions":True},
        "production_connected":False,"execution_authority":False,"source_authenticity_certified":False}
    return {"payload":payload,"sha256":digest(payload)}


def validate_checkpoint(checkpoint,expected_sha256):
    _sha(expected_sha256)
    keys(checkpoint,("payload","sha256"))
    p=checkpoint["payload"]
    keys(p,("contract","header","header_sha256","count","carry","input_prefix_sha256","row_head_sha256","metrics",
            "production_connected","execution_authority","source_authenticity_certified"))
    if (checkpoint["sha256"] != expected_sha256 or digest(p) != expected_sha256 or p["contract"] != CHECKPOINT
            or p["header_sha256"] != digest(p["header"]) or len(encode(checkpoint))>MAX_BYTES
            or any(p[k] is not False for k in ("production_connected","execution_authority","source_authenticity_certified"))):
        raise ResearchError("ACCOUNT_STREAM_CHECKPOINT_CHANGED")
    _header(p["header"])
    foundation._integer(p["count"],0,MAX_FRAMES)
    _sha(p["row_head_sha256"]); _sha(p["input_prefix_sha256"])
    if p["count"]==0:
        if p["carry"] is not None or p["input_prefix_sha256"] != p["header_sha256"] or p["row_head_sha256"] != p["header_sha256"]:
            raise ResearchError("ACCOUNT_STREAM_EMPTY_STATE")
    elif (not isinstance(p["carry"],dict) or p["carry"].get("next_index") != p["count"]
          or p["carry"].get("previous_sha256") != p["row_head_sha256"]
          or p["carry"].get("last_execution_at") != p["metrics"]["last_execution_at"]):
        raise ResearchError("ACCOUNT_STREAM_STATE_BINDING")
    return p


def advance(checkpoint,chunk,*,expected_checkpoint_sha256):
    p=deepcopy(validate_checkpoint(checkpoint,expected_checkpoint_sha256))
    keys(chunk,("start_index","frames","events"))
    frames,events=chunk["frames"],chunk["events"]
    if (type(chunk["start_index"]) is not int or chunk["start_index"] != p["count"]
            or not isinstance(frames,list) or not 1 <= len(frames) <= MAX_CHUNK
            or not isinstance(events,list) or len(events) != len(frames)
            or p["count"]+len(frames)>MAX_FRAMES or len(encode(chunk))>MAX_BYTES):
        raise ResearchError("ACCOUNT_STREAM_CHUNK_SEQUENCE_OR_SIZE")
    grid=p["header"]["price_grid"]
    if any(sorted(f.get("decision_prices",{})) != grid or sorted(f.get("execution_prices",{})) != grid for f in frames):
        raise ResearchError("ACCOUNT_STREAM_PRICE_GRID_CHANGED")
    if p["count"] and instant(frames[0]["decision_at"]) <= instant(p["metrics"]["last_execution_at"]):
        raise ResearchError("ACCOUNT_STREAM_PREFIX_TIMELINE")
    value=deepcopy(p["header"]["account"])
    value["foundation"]["frames"]=deepcopy(frames)
    value["events"]=deepcopy(events)
    # Each bounded chunk retains the existing chronology, as-of, cost, capital,
    # current-control, FIFO and fixed-ammo checks. No limit is raised in v1/v2.
    execution=account._run(value,carry=p["carry"],seed_sha256=p["header_sha256"])
    rows=execution["result"]["payload"]["rows"]
    metrics=p["metrics"]
    for frame,event,row in zip(frames,events,rows):
        p["input_prefix_sha256"]=digest({"previous":p["input_prefix_sha256"],"frame":frame,"event":event})
        body=row["payload"]
        if metrics["last_execution_at"]:
            previous_session=latest_completed_xnys_session(metrics["last_execution_at"])["latest_completed_session_date"]
            decision_session=latest_completed_xnys_session(frame["decision_at"])["latest_completed_session_date"]
            if previous_session != decision_session: metrics["consecutive_execution_sessions"]=False
        else:
            metrics["first_decision_at"]=frame["decision_at"]
            metrics["first_execution_at"]=frame["execution_at"]
        metrics["last_execution_at"]=frame["execution_at"]
        r=body["return"]
        if r is None:
            metrics.update(returns_complete=False,linked_index=None,peak_index=None,mdd_decimal=None)
        elif metrics["returns_complete"]:
            index=metrics["linked_index"]*(1+r)
            peak=max(metrics["peak_index"],index)
            metrics.update(linked_index=index,peak_index=peak,mdd_decimal=min(metrics["mdd_decimal"],index/peak-1))
        metrics["traded_notional_usd"] += body["traded_notional_usd"]
    p.update(count=p["count"]+len(rows),carry=execution["carry"],row_head_sha256=rows[-1]["sha256"])
    result={"payload":p,"sha256":digest(p)}
    if len(encode(result))>MAX_BYTES:
        raise ResearchError("ACCOUNT_STREAM_CHECKPOINT_LIMIT")
    return {"checkpoint":result,"rows":rows,"chunk_input_sha256":digest(chunk)}


def finish(checkpoint,*,expected_checkpoint_sha256):
    p=validate_checkpoint(checkpoint,expected_checkpoint_sha256)
    if not p["count"]:
        raise ResearchError("ACCOUNT_STREAM_NO_FRAMES")
    carry=p["carry"]; metrics=p["metrics"]
    payload={"contract":RESULT,"header_sha256":p["header_sha256"],"input_prefix_sha256":p["input_prefix_sha256"],
        "checkpoint_sha256":checkpoint["sha256"],"row_head_sha256":p["row_head_sha256"],"frame_count":p["count"],
        "initial_nav_usd":carry["initial_nav"],"ending_nav_usd":carry["previous_nav"],"final_lots":deepcopy(carry["lots"]),
        "ending_cash_usd":carry["cash"],"ending_unsettled":deepcopy(carry["pending"]),"ending_deferred_orders":deepcopy(carry["deferred"]),
        "ending_ammo":deepcopy(carry["ammo"]),"ending_gear":carry["gear"],"completed_tranches":list(carry["completed"]),
        "total_flow_usd":carry["total_flow"],"total_cost_usd":carry["total_fee"],"metrics":deepcopy(metrics),
        "scope":"CHUNKED_DECLARED_FEATURE_ACCOUNT_RESEARCH","signal_latch_reconstruction":"NOT_IMPLEMENTED_SUPPLIED_FEATURES",
        "individual_tactical_source_attribution":"NOT_INFERRED_FROM_COMPOSITE_CONTROLS",
        "daily_path_coverage":"CONSECUTIVE_PROVIDED_SESSIONS" if metrics["consecutive_execution_sessions"] else "SPARSE_PROVIDED_SESSIONS",
        "source_authenticity_certified":False,"historical_public_availability_certified":False,
        "full_v2_control_certified":False,"account_return_certified":False,"acceptance_criteria":"UNSET",
        "production_connected":False,"execution_authority":False,"db_writes":False,"external_network_used":False}
    return {"payload":payload,"sha256":digest(payload)}


def replay(spec,*,chunk_size=64):
    """Convenience for supplied in-memory inputs; JSONL CLI remains bounded."""
    foundation._integer(chunk_size,1,MAX_CHUNK)
    header=header_from_spec(spec); checkpoint=begin(header); rows=[]
    frames=spec["foundation"]["frames"]; events=spec["events"]
    if len(frames) != len(events):
        raise ResearchError("ACCOUNT_STREAM_EVENT_COUNT")
    for index in range(0,len(frames),chunk_size):
        chunk={"start_index":index,"frames":frames[index:index+chunk_size],"events":events[index:index+chunk_size]}
        output=advance(checkpoint,chunk,expected_checkpoint_sha256=checkpoint["sha256"])
        checkpoint=output["checkpoint"]; rows.extend(output["rows"])
    return {"result":finish(checkpoint,expected_checkpoint_sha256=checkpoint["sha256"]),"checkpoint":checkpoint,"rows":rows}

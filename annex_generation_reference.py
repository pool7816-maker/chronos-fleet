"""Same-owner read-only operating-generation reference. Never enables a policy."""
from copy import deepcopy
import sqlite3
import time
from research_observations import ResearchError, digest, instant, keys, read_json
from analyzers.annex_state import _hash
import annex_generation_history as history
import annex_generation_schema as schema
import annex_generation_runtime as runtime
import annex_sources as sources

CONTRACT = "chronos.annex_generation_reference.v1"
STATES = ("EMPTY", "MATCH", "BLOCKED_DATA", "SOURCE_CHANGED", "UNAVAILABLE")
FIELDS = ("contract", "scope", "state", "read_at", "generation", "runtime_sha256",
          "event_sha256", "checkpoint_sha256", "sequence", "checkpoint_at", "market_state",
          "source_sha256", "audit_sha256", "history_authenticated", "production_connected",
          "execution_authority", "reason_code")


def validate_reference(value):
    keys(value,FIELDS)
    if (value["contract"]!=CONTRACT or value["scope"]!="SAME_SNAPSHOT_SHADOW_REFERENCE_ONLY"
            or value["state"] not in STATES or any(value[k] is not False for k in
            ("history_authenticated","production_connected","execution_authority"))):
        raise ResearchError("AGOP_REFERENCE_CONTRACT")
    instant(value["read_at"])
    if not isinstance(value["reason_code"],str) or len(value["reason_code"])>160:
        raise ResearchError("AGOP_REFERENCE_REASON")
    hashes=("generation","runtime_sha256","event_sha256","checkpoint_sha256","source_sha256","audit_sha256")
    for k in hashes:
        if value[k] is not None:_hash(value[k])
    if value["state"] in ("MATCH","BLOCKED_DATA","SOURCE_CHANGED"):
        if any(value[k] is None for k in hashes) or type(value["sequence"]) is not int or value["sequence"]<1:
            raise ResearchError("AGOP_REFERENCE_INCOMPLETE")
        if instant(value["checkpoint_at"])>instant(value["read_at"]):raise ResearchError("AGOP_REFERENCE_FUTURE")
        if value["market_state"] not in ("Green","Amber","Orange","Red","BLOCKED_DATA"):
            raise ResearchError("AGOP_REFERENCE_STATE")
        if value["state"]=="MATCH" and value["market_state"]=="BLOCKED_DATA" or value["state"]=="BLOCKED_DATA" and value["market_state"]!="BLOCKED_DATA":
            raise ResearchError("AGOP_REFERENCE_STATE")
    elif any(value[k] is not None for k in ("event_sha256","checkpoint_sha256","sequence","checkpoint_at","market_state","source_sha256","audit_sha256")):
        raise ResearchError("AGOP_REFERENCE_EMPTY_FIELDS")
    return deepcopy(value)


def unavailable(read_at,reason,generation=None,runtime_sha256=None):
    value=dict.fromkeys(FIELDS)
    value.update(contract=CONTRACT,scope="SAME_SNAPSHOT_SHADOW_REFERENCE_ONLY",state="UNAVAILABLE",read_at=read_at,
                 generation=generation,runtime_sha256=runtime_sha256,history_authenticated=False,
                 production_connected=False,execution_authority=False,reason_code=reason)
    return validate_reference(value)


def capture_reference(con,read_at,*,generation=None,runtime_sha256=None,pin=None,budget_seconds=2.):
    if not con.in_transaction:raise ResearchError("AGOP_REFERENCE_OWNER_TRANSACTION_REQUIRED")
    instant(read_at)
    deadline=time.monotonic()+min(8.,max(.001,float(budget_seconds)))
    gid=rt=None
    try:
        if not schema.installed(con):return unavailable(read_at,"OPTIONAL_V11_NOT_INSTALLED")
        if generation is None:
            # Never silently choose among policies. Historical engines remain in
            # their frozen capsule; current references require exact current code.
            rows=con.execute("SELECT payload FROM agop_generation ORDER BY id LIMIT 33").fetchall()
            if len(rows)>32:return unavailable(read_at,"GENERATION_SELECTION_LIMIT")
            choices=[]
            for row in rows:
                g={"payload":read_json(row[0].encode()),"sha256":digest(read_json(row[0].encode()))}
                try:history._identity(g)
                except ResearchError:continue
                choices.append(g)
            if not choices:return unavailable(read_at,"NO_CURRENT_GENERATION")
            if len(choices)!=1:return unavailable(read_at,"EXPLICIT_GENERATION_SELECTION_REQUIRED")
            generation=choices[0]
        history._identity(generation);gid=generation["sha256"]
        expected,_=runtime.manifest(generation);rt=expected["sha256"]
        if runtime_sha256 is not None and rt!=runtime_sha256:raise ResearchError("AGOP_REFERENCE_RUNTIME_MISMATCH")
        from decision_snapshot import verified_history_reader,record_verified_generation
        with verified_history_reader(con) as reader:
            audited=history.audit(reader,generation,rt,pin,deadline=deadline)
        cp=audited["checkpoint"]
        if cp is None:
            value=unavailable(read_at,"GENERATION_EMPTY",gid,rt);value["state"]="EMPTY"
            return validate_reference(value)
        if instant(cp["payload"]["decision_at"])>instant(read_at):raise ResearchError("AGOP_REFERENCE_FUTURE_HEAD")
        raw=sources.capture_raw(con,read_at)
        now=history._batch(raw,read_at,generation)
        old=audited["batch"]["payload"]["snapshot"]
        new=now["payload"]["snapshot"]
        aligned=audited["batch"]["payload"]["raw_sha256"]==digest(raw) and all(
            old[k]==new[k] for k in ("quality","measurements","price_layer"))
        state=("BLOCKED_DATA" if cp["payload"]["market_state"]=="BLOCKED_DATA" else "MATCH") if aligned else "SOURCE_CHANGED"
        result=unavailable(read_at,"SAME_SNAPSHOT_REPLAY" if aligned else "SOURCE_OR_FRESHNESS_CHANGED",gid,rt)
        result.update(state=state,event_sha256=audited["event"]["sha256"],checkpoint_sha256=cp["sha256"],
                      sequence=cp["payload"]["sequence"],checkpoint_at=cp["payload"]["decision_at"],market_state=cp["payload"]["market_state"],
                      source_sha256=digest(raw),audit_sha256=audited["receipt"]["sha256"])
        history._identity(generation)
        history._budget(deadline)
        record_verified_generation(con,audited["receipt"])
        return validate_reference(result)
    except (ResearchError,ValueError,TypeError,KeyError,sqlite3.Error) as exc:
        return unavailable(read_at,str(exc).split(":")[0][:160],gid,rt)


def attach_to_planning(planning,reference):
    result=deepcopy(planning);result["annex_generation"]=validate_reference(reference)
    return result

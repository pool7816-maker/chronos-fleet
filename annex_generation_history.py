"""Normalized operating-generation journal, whole replay and short atomic writes.

Selected generations start UNKNOWN. V1 tables/pins are never rewritten. Every
restart must replay every event; process-local cursors are never disk trust.
No connection, migration, collection, network or publication on import.
"""
from copy import deepcopy
from pathlib import Path
import sqlite3
import time
import annex_generation as calculation
import annex_sources as sources
import annex_generation_schema as schema
from analyzers.annex_state import project, _hash
from research_observations import ResearchError, digest, encode, instant, keys, read_json

CONTRACT = "chronos.annex_operating_generation.v1"
STORAGE = "chronos.annex_generation_storage.v1"
AUDIT = "chronos.annex_generation_audit.v1"
PUBLICATION = "chronos.annex_generation_publication.v1"
READ_SECONDS = 8.0
WRITE_SECONDS = 3.0
FILES = ("annex_generation_history.py", "annex_generation_schema.py", "annex_generation_writer.py",
         "annex_generation_runtime.py", "annex_generation_runner.py")
_ISSUER = object()


def descriptor(weekly_age_limits=None, v1_anchor=None):
    root=Path(__file__).resolve().parent
    body={"contract":CONTRACT, "calculation_generation":calculation.descriptor(weekly_age_limits,v1_anchor),
          "storage_code":{f:digest((root/f).read_text(encoding="utf-8").replace("\r\n","\n")) for f in FILES},
          "initialization":"UNKNOWN_NOT_V1_STATE_COPY", "scope":"SHADOW_HISTORY_ONLY",
          "production_connected":False,"execution_authority":False}
    return {"payload":body,"sha256":digest(body)}


def _identity(g):
    keys(g,("payload","sha256"))
    try:base=g["payload"]["calculation_generation"]["payload"]
    except (KeyError,TypeError):raise ResearchError("AGOP_GENERATION_CONTRACT") from None
    if not isinstance(base,dict) or not {"weekly_age_limits","v1_anchor"}<=set(base):
        raise ResearchError("AGOP_GENERATION_CONTRACT")
    if g!=descriptor(base["weekly_age_limits"],base["v1_anchor"]):
        raise ResearchError("AGOP_GENERATION_CHANGED")


def _budget(deadline):
    if time.monotonic()>=deadline:raise ResearchError("AGOP_BUDGET_EXCEEDED")


def _schema(con):
    if not con.in_transaction:raise ResearchError("AGOP_OWNER_TRANSACTION_REQUIRED")
    if not schema.installed(con) or schema.validate(con):raise ResearchError("AGOP_SCHEMA_UNAVAILABLE")


def _json(text):
    if len(text)>4_000_000:raise ResearchError("AGOP_PAYLOAD_LIMIT")
    return read_json(text.encode("utf-8"))


def _batch(raw,at,g):
    b=calculation._batch_verified(raw,at,g["payload"]["calculation_generation"])
    # Independent operating identities can share a calculator. Batch keys must
    # still isolate their generation; only immutable raw records are reused.
    b["payload"]["generation"]=g["sha256"]
    b["sha256"]=digest(b["payload"])
    return b


def pack(b):
    body=deepcopy(b["payload"]);del body["raw"]
    return {"contract":STORAGE,"batch":body}


def _unpack(con,sha,g):
    row=con.execute("SELECT generation,decision_at,raw_sha,payload FROM agop_batch WHERE sha=?",(sha,)).fetchone()
    if not row or row[0]!=g["sha256"]:raise ResearchError("AGOP_BATCH_MISSING")
    saved=_json(row[3]);keys(saved,("contract","batch"))
    if saved["contract"]!=STORAGE or "raw" in saved["batch"]:raise ResearchError("AGOP_STORAGE_CONTRACT")
    p=saved["batch"];refs=p["records"]
    if not isinstance(refs,list) or not 1<=len(refs)<=19002:raise ResearchError("AGOP_RECORD_LIMIT")
    kinds=("SCHEMA",*sources.COLUMNS);rank=-1;size=0
    raw={"schemas":None,"rows":{t:[] for t in sources.COLUMNS}}
    rows=con.execute("SELECT refs.value,r.kind,r.payload FROM json_each(?) AS refs LEFT JOIN agop_record AS r "
                     "ON r.sha=refs.value ORDER BY CAST(refs.key AS INTEGER)",(encode(refs).decode(),))
    for rs,kind,text in rows:
        _hash(rs)
        if kind not in kinds or text is None:raise ResearchError("AGOP_RECORD_MISSING")
        index=kinds.index(kind)
        if index<rank:raise ResearchError("AGOP_RECORD_ORDER")
        rank=index;size+=len(text.encode("utf-8"))
        if size>sources.MAX_BYTES:raise ResearchError("AGOP_SOURCE_SIZE")
        value=_json(text)
        if digest({"kind":kind,"payload":value})!=rs:raise ResearchError("AGOP_RECORD_HASH")
        if kind=="SCHEMA":
            if raw["schemas"] is not None:raise ResearchError("AGOP_RECORD_ORDER")
            raw["schemas"]=value
        else:
            if not isinstance(value,list) or len(value)!=len(sources.COLUMNS[kind]):raise ResearchError("AGOP_RECORD_SHAPE")
            raw["rows"][kind].append(value)
    if raw["schemas"] is None:raise ResearchError("AGOP_RECORD_ORDER")
    rebuilt=_batch(raw,p["decision_at"],g)
    if (rebuilt["sha256"]!=sha or pack(rebuilt)!=saved or row[1]!=p["decision_at"] or row[2]!=digest(raw)):
        raise ResearchError("AGOP_BATCH_REPLAY")
    return rebuilt


def _event(g,b,cp,previous):
    p={"generation":g["sha256"],"checkpoint":cp,"sequence":cp["payload"]["sequence"],
       "previous_event":previous,"batch":b["sha256"]}
    return {"payload":p,"sha256":digest(p)}


def _publication(con,event,b):
    row=con.execute("SELECT sha,generation,payload FROM agop_publication WHERE event=?",(event["sha256"],)).fetchone()
    if not row or row[1]!=event["payload"]["generation"]:raise ResearchError("AGOP_PUBLICATION_MISSING")
    p=_json(row[2]);keys(p,("contract","generation","event","batch","writer","published_at","production_connected","execution_authority"))
    if (digest(p)!=row[0] or p["contract"]!=PUBLICATION or p["generation"]!=row[1]
        or p["event"]!=event["sha256"] or p["batch"]!=b["sha256"] or p["production_connected"] is not False
        or p["execution_authority"] is not False or instant(p["published_at"])<instant(b["payload"]["decision_at"])):
        raise ResearchError("AGOP_PUBLICATION_CONTRACT")
    w=p["writer"];fields=("mode","owner_id","run_id","source","hostname","pid","acquired_at")
    keys(w,fields)
    if w["mode"]=="TEMP_TEST":
        if any(w[k] is not None for k in fields if k!="mode"):raise ResearchError("AGOP_WRITER_CONTRACT")
    elif w["mode"]=="LEASE_GUARDED_SHADOW":
        runs=b["payload"]["raw"]["rows"]["collection_run"]
        if (any(not isinstance(w[k],str) or not w[k] for k in ("owner_id","run_id","source","hostname"))
            or type(w["pid"]) is not int or w["pid"]<=0 or w["source"] not in ("scheduler","dashboard_manual","cli_manual","test")
            or not runs or runs[0][0]!=w["run_id"] or runs[0][4] not in ("ok","degraded")
            or not instant(runs[0][2])<=instant(w["acquired_at"])<=instant(runs[0][3])
                <=instant(b["payload"]["decision_at"])<=instant(p["published_at"])):
            raise ResearchError("AGOP_WRITER_CONTRACT")
    else:raise ResearchError("AGOP_WRITER_CONTRACT")
    return row[0],len(row[2].encode("utf-8"))


def _receipt(g,runtime,event,b,publication,publication_bytes,old=None):
    o=old["payload"] if old else {}
    prefix=o.get("prefix_sha256",digest({"contract":AUDIT,"generation":g["sha256"],"runtime_sha256":runtime}))
    p={"contract":AUDIT,"generation":g["sha256"],"runtime_sha256":runtime,
       "sequence":event["payload"]["sequence"],"event_sha256":event["sha256"],"batch_sha256":b["sha256"],
       "prefix_sha256":digest({"previous":prefix,"event":event["sha256"],"batch":b["sha256"],"publication":publication}),
       "replayed_batch_bytes":o.get("replayed_batch_bytes",0)+len(encode(b["payload"])),
       "stored_event_bytes":o.get("stored_event_bytes",0)+len(encode(pack(b)))+len(encode(event["payload"]))+publication_bytes,
       "scope":"FULL_GENERATION_REPLAY_ONLY","production_connected":False,"execution_authority":False}
    return {"payload":p,"sha256":digest(p)}


def audit(con,g,runtime_sha256,pin=None,*,deadline=None):
    """Selected version only; replay ALL its records/events, starting UNKNOWN."""
    deadline=deadline if deadline is not None else time.monotonic()+READ_SECONDS
    _budget(deadline);_schema(con);_identity(g);_hash(runtime_sha256)
    if pin is not None:
        keys(pin,("sequence","sha256"));_hash(pin["sha256"])
        if type(pin["sequence"]) is not int or not 1<=pin["sequence"]<=schema.MAX_EVENTS:raise ResearchError("AGOP_PIN_CONTRACT")
    gid=g["sha256"]
    saved=con.execute("SELECT runtime_sha,payload FROM agop_generation WHERE id=?",(gid,)).fetchone()
    head=con.execute("SELECT sha,sequence FROM agop_head WHERE generation=?",(gid,)).fetchone()
    empty={"event":None,"checkpoint":None,"batch":None,"receipt":None}
    if not saved:
        if head or pin or any(con.execute(f"SELECT 1 FROM {t} WHERE generation=? LIMIT 1",(gid,)).fetchone()
                              for t in ("agop_batch","agop_event","agop_publication")):
            raise ResearchError("AGOP_TRUNCATED")
        _identity(g);_budget(deadline);return empty
    if tuple(saved)!=(runtime_sha256,encode(g["payload"]).decode()):raise ResearchError("AGOP_DESCRIPTOR_MISMATCH")
    if not head or type(head[1]) is not int or not 1<=head[1]<=schema.MAX_EVENTS or pin and pin["sequence"]>head[1]:
        raise ResearchError("AGOP_TRUNCATED")
    result=empty;count=0;matched=pin is None
    rows=con.execute("SELECT sha,sequence,previous,batch,payload FROM agop_event WHERE generation=? ORDER BY sequence LIMIT ?",(gid,schema.MAX_EVENTS+1))
    for row in rows:
        _budget(deadline);count+=1
        if count>schema.MAX_EVENTS:raise ResearchError("AGOP_EVENT_LIMIT")
        b=_unpack(con,row[3],g)
        cp=project(result["checkpoint"],b["payload"]["snapshot"])
        event=_event(g,b,cp,result["event"]["sha256"] if result["event"] else None)
        if tuple(row)!=(event["sha256"],count,event["payload"]["previous_event"],b["sha256"],encode(event["payload"]).decode()):
            raise ResearchError("AGOP_EVENT_REPLAY")
        ps,pbytes=_publication(con,event,b)
        receipt=_receipt(g,runtime_sha256,event,b,ps,pbytes,result["receipt"])
        if pin and count==pin["sequence"]:
            if receipt["sha256"]!=pin["sha256"]:raise ResearchError("AGOP_PIN_MISMATCH")
            matched=True
        result={"event":event,"checkpoint":cp,"batch":b,"receipt":receipt}
    if not count or count!=head[1] or result["event"]["sha256"]!=head[0] or not matched:
        raise ResearchError("AGOP_HEAD_MISMATCH")
    if con.execute("SELECT count(*) FROM agop_publication WHERE generation=?",(gid,)).fetchone()[0]!=count:
        raise ResearchError("AGOP_PUBLICATION_COUNT")
    _identity(g);_budget(deadline)
    return result


def _stamp(con):
    if not isinstance(con,sqlite3.Connection) or len(con.execute("PRAGMA database_list").fetchall())!=1:
        raise ResearchError("AGOP_CURSOR_CONNECTION")
    return con.total_changes,con.execute("PRAGMA data_version").fetchone()[0],con.execute("PRAGMA schema_version").fetchone()[0]


class VerifiedCursor:
    __slots__=("_con","_stamp","_g","_runtime","_result","_pin")
    def __init__(self,issuer,con,g,runtime,result,pin=None):
        if issuer is not _ISSUER:raise ResearchError("AGOP_CURSOR_ISSUER")
        self._con,self._stamp=con,_stamp(con)
        self._g,self._runtime,self._result=deepcopy(g),runtime,deepcopy(result)
        self._pin=deepcopy(pin)
    @property
    def receipt(self):return deepcopy(self._result["receipt"])
    def _read(self,con,g,runtime,pin):
        _schema(con);_identity(g)
        if con is not self._con or _stamp(con)!=self._stamp or g!=self._g or runtime!=self._runtime:
            raise ResearchError("AGOP_CURSOR_STALE")
        if pin is not None:
            r=self._result["receipt"]
            # The full audit certified its supplied prefix pin. Owned appends
            # preserve that prefix; retain one external pin plus the latest
            # receipt instead of incorrectly requiring the pin to be the head.
            latest={"sequence":r["payload"]["sequence"],"sha256":r["sha256"]} if r else None
            if pin!=self._pin and pin!=latest:raise ResearchError("AGOP_CURSOR_PIN_REAUDIT")
            self._pin=deepcopy(pin)
        head=con.execute("SELECT sha,sequence FROM agop_head WHERE generation=?",(g["sha256"],)).fetchone()
        e=self._result["event"]
        if (tuple(head) if head else None)!=((e["sha256"],e["payload"]["sequence"]) if e else None):
            raise ResearchError("AGOP_CURSOR_STALE")
        return deepcopy(self._result)
    def _accept(self,con,result):
        try:stamp=_stamp(con)
        except (ResearchError,sqlite3.Error):return
        if stamp[1:]==self._stamp[1:]:self._result,self._stamp=result,stamp


def verified_cursor(con,g,runtime_sha256,pin=None,*,deadline=None):
    before=_stamp(con);result=audit(con,g,runtime_sha256,pin,deadline=deadline)
    if before!=_stamp(con):raise ResearchError("AGOP_CURSOR_STALE")
    return VerifiedCursor(_ISSUER,con,g,runtime_sha256,result,pin)


def prepare(con,decision_at,g,runtime_sha256,pin=None,verified=None):
    if verified is None:old=audit(con,g,runtime_sha256,pin)
    elif type(verified) is VerifiedCursor:old=verified._read(con,g,runtime_sha256,pin)
    else:raise ResearchError("AGOP_CURSOR_ISSUER")
    b=_batch(sources.capture_raw(con,decision_at),decision_at,g)
    return {"generation":deepcopy(g),"runtime_sha256":runtime_sha256,
            "expected_head":old["event"]["sha256"] if old["event"] else None,"batch":b,
            "checkpoint":project(old["checkpoint"],b["payload"]["snapshot"])}


def _put(con,table,values,key="sha"):
    row=con.execute(f"SELECT * FROM {table} WHERE {key}=?",(values[0],)).fetchone()
    if row:
        if tuple(row)!=tuple(values):raise ResearchError("AGOP_HASH_COLLISION")
        return
    con.execute(f"INSERT INTO {table} VALUES({','.join('?' for _ in values)})",values)


def _publish(con,candidate,guard,pin=None,verified=None,*,deadline=None):
    if con.in_transaction:raise ResearchError("AGOP_WRITER_OWNS_TRANSACTION")
    keys(candidate,("generation","runtime_sha256","expected_head","batch","checkpoint"))
    c=deepcopy(candidate);g=c["generation"];runtime=c["runtime_sha256"]
    _identity(g);_hash(runtime)
    b=_batch(c["batch"]["payload"]["raw"],c["batch"]["payload"]["decision_at"],g)
    if b!=c["batch"]:raise ResearchError("AGOP_BATCH_REPLAY")
    # Initial/restart replay finishes before the write lock, never inside it.
    if verified is None:
        con.execute("BEGIN")
        try:verified=verified_cursor(con,g,runtime,pin)
        finally:con.rollback()
    if type(verified) is not VerifiedCursor:raise ResearchError("AGOP_CURSOR_ISSUER")
    deadline=deadline if deadline is not None else time.monotonic()+WRITE_SECONDS
    _budget(deadline);con.execute("BEGIN IMMEDIATE")
    try:
        writer,published_at=guard(con,b,deadline)
        old=verified._read(con,g,runtime,pin)
        if digest(sources.capture_raw(con,b["payload"]["decision_at"]))!=b["payload"]["raw_sha256"]:
            raise ResearchError("AGOP_SOURCE_CHANGED")
        if old["batch"] and instant(b["payload"]["decision_at"])<instant(old["batch"]["payload"]["decision_at"]):
            raise ResearchError("AGOP_TIME_REVERSED")
        semantic=lambda s:{k:v for k,v in s.items() if k not in ("decision_at","source_sha256","source_available_at")}
        if old["batch"] and old["batch"]["payload"]["raw_sha256"]==b["payload"]["raw_sha256"] and semantic(old["batch"]["payload"]["snapshot"])==semantic(b["payload"]["snapshot"]):
            guard(con,b,deadline);_budget(deadline);con.rollback();return old
        if (old["event"]["sha256"] if old["event"] else None)!=c["expected_head"]:raise ResearchError("AGOP_HEAD_CHANGED")
        cp=project(old["checkpoint"],b["payload"]["snapshot"])
        if cp!=c["checkpoint"]:raise ResearchError("AGOP_CANDIDATE_MISMATCH")
        e=_event(g,b,cp,c["expected_head"]);seq=e["payload"]["sequence"]
        if seq>schema.MAX_EVENTS:raise ResearchError("AGOP_EVENT_LIMIT")
        _put(con,"agop_generation",(g["sha256"],runtime,encode(g["payload"]).decode()),"id")
        for r in b["records"]:_put(con,"agop_record",(r["sha256"],r["kind"],encode(r["payload"]).decode()))
        _put(con,"agop_batch",(b["sha256"],g["sha256"],b["payload"]["decision_at"],b["payload"]["raw_sha256"],encode(pack(b)).decode()))
        _put(con,"agop_event",(e["sha256"],g["sha256"],seq,c["expected_head"],b["sha256"],encode(e["payload"]).decode()))
        pub={"contract":PUBLICATION,"generation":g["sha256"],"event":e["sha256"],"batch":b["sha256"],
             "writer":writer,"published_at":published_at,"production_connected":False,"execution_authority":False}
        ps=digest(pub);_put(con,"agop_publication",(ps,e["sha256"],g["sha256"],encode(pub).decode()))
        if old["event"]:
            n=con.execute("UPDATE agop_head SET sha=?,sequence=? WHERE generation=? AND sha=? AND sequence=?",
                          (e["sha256"],seq,g["sha256"],c["expected_head"],seq-1)).rowcount
            if n!=1:raise ResearchError("AGOP_HEAD_CHANGED")
        else:con.execute("INSERT INTO agop_head VALUES(?,?,?)",(g["sha256"],e["sha256"],seq))
        _publication(con,e,b)
        result={"event":e,"checkpoint":cp,"batch":b,"receipt":_receipt(g,runtime,e,b,ps,len(encode(pub)),old["receipt"])}
        guard(con,b,deadline);_identity(g);_budget(deadline)
        cache_result=deepcopy(result);_budget(deadline);con.commit()
    except Exception:
        con.rollback();raise
    verified._accept(con,cache_result)
    return result


def publish_temporary(con,candidate,pin=None,verified=None,*,deadline=None):
    schema.require_temporary(con)
    def guard(active,b,limit):
        _budget(limit);schema.require_temporary(active)
        return {"mode":"TEMP_TEST",**dict.fromkeys(("owner_id","run_id","source","hostname","pid","acquired_at"))},b["payload"]["decision_at"]
    return _publish(con,candidate,guard,pin,verified,deadline=deadline)

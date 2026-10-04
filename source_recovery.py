"""Bounded local price evidence reader: original-row candidates vs new history.

Never infers an unknown session by price similarity, applies SQL corrections,
downloads sources or certifies declarations as authentic public evidence.
"""
import csv
import hashlib
import io
from pathlib import Path
from research_observations import ResearchError, digest, day, instant, number, read_json
from analyzers.execution_lineage import _is_xnys_session

CONTRACT="chronos.research_price_artifact.v1"
MAX_BYTES=32_000_000


def read_price_artifact(manifest_path, read_at):
    path=Path(manifest_path).resolve(strict=True)
    raw=path.read_bytes()
    if len(raw)>64000:
        raise ResearchError("RECOVERY_MANIFEST_LIMIT")
    m=read_json(raw)
    required={"contract","data_model","price_semantics","retrieved_at","source_ref","csv_name","csv_sha256"}
    if set(m)!=required or m["contract"]!=CONTRACT or m["data_model"]!="RETROSPECTIVE_RESEARCH":
        raise ResearchError("RECOVERY_MANIFEST_CONTRACT")
    if m["price_semantics"]!="USD_UNADJUSTED_CLOSE":
        raise ResearchError("RECOVERY_PRICE_SEMANTICS")
    if not isinstance(m["source_ref"],str) or not 1<=len(m["source_ref"])<=2000:
        raise ResearchError("RECOVERY_SOURCE_REF")
    retrieved=instant(m["retrieved_at"])
    if retrieved>instant(read_at):
        raise ResearchError("RECOVERY_FUTURE_RETRIEVAL")
    name=m["csv_name"]
    if not isinstance(name,str) or Path(name).name!=name or not name.endswith(".csv"):
        raise ResearchError("RECOVERY_CSV_PATH")
    csv_path=path.parent/name
    if csv_path.is_symlink() or csv_path.resolve().parent!=path.parent:
        raise ResearchError("RECOVERY_CSV_PATH")
    before=csv_path.stat()
    if before.st_size>MAX_BYTES:
        raise ResearchError("RECOVERY_CSV_LIMIT")
    data=csv_path.read_bytes()
    if len(data)>MAX_BYTES or before.st_size!=len(data) or before.st_mtime_ns!=csv_path.stat().st_mtime_ns:
        raise ResearchError("RECOVERY_CSV_CHANGED")
    if hashlib.sha256(data).hexdigest()!=m["csv_sha256"]:
        raise ResearchError("RECOVERY_CSV_HASH")
    reader=csv.DictReader(io.StringIO(data.decode("utf-8-sig")))
    if reader.fieldnames!=["session","ticker","close"]:
        raise ResearchError("RECOVERY_CSV_COLUMNS")
    points={}
    for i,row in enumerate(reader):
        if i>=60000 or None in row:
            raise ResearchError("RECOVERY_ROW_LIMIT_OR_SHAPE")
        session=day(row["session"])
        if not _is_xnys_session(session) or session>retrieved.date():
            raise ResearchError("RECOVERY_SESSION")
        ticker=row["ticker"]
        if not ticker or not ticker.isascii() or len(ticker)>16 or ticker!=ticker.upper():
            raise ResearchError("RECOVERY_TICKER")
        try:value=float(row["close"])
        except ValueError:raise ResearchError("RECOVERY_CLOSE")
        number(value,1e-12,1e12)
        key=(ticker,session.isoformat())
        if key in points:
            raise ResearchError("RECOVERY_DUPLICATE_SESSION")
        points[key]=value
    if not points:
        raise ResearchError("RECOVERY_EMPTY")
    body={"manifest":m,"manifest_sha256":hashlib.sha256(raw).hexdigest(),
          "points":[{"ticker":t,"session":d,"close":v} for (t,d),v in sorted(points.items())],
          "known_at":m["retrieved_at"],"historical_released_at":None,
          "original_row_repair_certified":False,"source_authenticity_certified":False,
          "production_connected":False,"execution_authority":False}
    return {"payload":body,"sha256":digest(body)}


def recovery_scope(inventory, artifacts):
    p=inventory["payload"]
    if digest(p)!=inventory["sha256"] or len(artifacts)>16:
        raise ResearchError("RECOVERY_INVENTORY")
    candidates={}
    for artifact in artifacts:
        if digest(artifact["payload"])!=artifact["sha256"]:
            raise ResearchError("RECOVERY_ARTIFACT_HASH")
        for point in artifact["payload"]["points"]:
            if point["ticker"]!=p["ticker"]:
                continue
            candidates.setdefault(point["session"],[]).append({"artifact_sha256":artifact["sha256"],"close":point["close"]})
    missing=p["missing_stored_date_sessions"]
    rows=[{"session":d,"research_candidates":candidates.get(d,[]),
           "state":"CONFLICTING_RESEARCH_PRICES" if len({r["close"] for r in candidates.get(d,[])})>1 else
                   "NEW_RETROSPECTIVE_RESEARCH_ONLY" if candidates.get(d) else "MISSING",
           "original_row_repair_certified":False} for d in missing]
    body={"contract":"chronos.price_recovery_scope.v1","inventory_sha256":inventory["sha256"],
          "rows":rows,"unknown_original_rows":[r["row_id"] for r in p["rows"]
                  if r["review_state"]=="UNKNOWN_OR_INVALID_PRICE_ASOF"],
          "unmatched_original_dates_remain_unknown":True,
          "repair_authority":False,"db_writes":False,"execution_authority":False}
    return {"payload":body,"sha256":digest(body)}

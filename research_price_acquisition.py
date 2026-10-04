"""Explicit one-ETF research acquisition. Dry-run default; never repairs DB rows.

The existing collector is not called. Yahoo is an additional declared research
provider, not exchange-certified original history or an archived public vintage.
"""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import csv
import hashlib
import io
import os
import tempfile

from analyzers.execution_lineage import _is_xnys_session, latest_completed_xnys_session
from research_observations import ResearchError, day, digest, encode, instant, keys, number
from source_recovery import CONTRACT as PRICE_CONTRACT, read_price_artifact

CONTRACT = "chronos.qqq_research_acquisition_plan.v1"
ROOT = Path(__file__).resolve().parent / "logs" / "research_sources"
MAX_ROWS = 500


def plan(start, end, read_at):
    a, b = day(start), day(end)
    instant(read_at)
    if not a <= b or b != day(latest_completed_xnys_session(read_at)["latest_completed_session_date"]) or (b-a).days > 600:
        raise ResearchError("ACQUISITION_PERIOD")
    expected=[]; current=a
    while current<=b:
        if _is_xnys_session(current): expected.append(current.isoformat())
        current+=timedelta(days=1)
    if not expected or len(expected)>MAX_ROWS:
        raise ResearchError("ACQUISITION_SESSION_LIMIT")
    body={"contract":CONTRACT,"provider":"YAHOO_FINANCE_VIA_YFINANCE", "tickers":["QQQ"],
          "start":start,"end":end,"reviewed_at":read_at,"expected_sessions":expected,
          "auto_adjust":False,"back_adjust":False,"repair":False,
          "scope":"SEPARATE_RETROSPECTIVE_RESEARCH_FILES", "db_writes":False,
          "old_date_repair":False,"production_connected":False,"paid_api":False,
          "historical_public_availability_certified":False}
    return {"payload":body,"sha256":digest(body)}


def _validate(proposal):
    keys(proposal,("payload","sha256"))
    p=proposal["payload"]
    if not isinstance(p,dict) or proposal!=plan(p.get("start"),p.get("end"),p.get("reviewed_at")):
        raise ResearchError("ACQUISITION_PLAN_CHANGED")
    return p


def normalize(frame, metadata, proposal):
    """Provider-normalized evidence, never the original HTTP bytes or as-of vintage."""
    p=_validate(proposal)
    if metadata.get("currency")!="USD" or metadata.get("instrumentType")!="ETF" or metadata.get("symbol")!="QQQ":
        raise ResearchError("ACQUISITION_CURRENCY_OR_INSTRUMENT")
    required={"Close","Adj Close","Dividends","Stock Splits"}
    if not required<=set(frame.columns) or len(frame)>MAX_ROWS or frame.index.tz is None:
        raise ResearchError("ACQUISITION_FRAME_CONTRACT")
    rows=[];seen=set()
    for stamp, r in frame.iterrows():
        session=stamp.tz_convert("America/New_York").date().isoformat()
        close,adjusted,dividend,split=(number(float(r[k]),0.) for k in ("Close","Adj Close","Dividends","Stock Splits"))
        if close<=0 or adjusted<=0 or session not in p["expected_sessions"] or session in seen:
            raise ResearchError("ACQUISITION_SESSION_OR_PRICE")
        # Yahoo's Close may already reflect splits. Until a separate split-price
        # semantics adapter is certified, refuse such a period instead of applying
        # a split event twice to a supposedly unadjusted accounting price.
        if split!=0:
            raise ResearchError("ACQUISITION_SPLIT_SEMANTICS_UNSUPPORTED")
        seen.add(session);rows.append({"session":session,"ticker":"QQQ","close":close,
                                     "provider_adjusted_close":adjusted,"dividend_usd":dividend,"stock_split":split})
    rows.sort(key=lambda r:r["session"])
    if seen!=set(p["expected_sessions"]):
        raise ResearchError("ACQUISITION_INCOMPLETE_NO_FORWARD_FILL")
    return rows


def _now():
    return datetime.now(timezone.utc)


def _fetch(p):
    import yfinance as yf
    # Keep any yfinance cache in the already explicit research filesystem scope.
    cache=Path(tempfile.mkdtemp(prefix="chronos-price-cache-"))
    yf.set_tz_cache_location(str(cache))
    ticker=yf.Ticker("QQQ")
    frame=ticker.history(start=p["start"],end=(day(p["end"])+timedelta(days=1)).isoformat(),
                         interval="1d",auto_adjust=False,back_adjust=False,actions=True,
                         repair=False,keepna=True,timeout=15,raise_errors=True)
    return frame,ticker.history_metadata


def acquire(proposal, *, apply=False, expected_plan_sha256=None):
    p=_validate(proposal)
    if not apply:
        return {"status":"DRY_RUN","plan":proposal,"network_calls":False,"filesystem_writes":False,"db_writes":False}
    if expected_plan_sha256!=proposal["sha256"]:
        raise ResearchError("ACQUISITION_EXACT_PLAN_REQUIRED")
    for parent in (ROOT.parent,ROOT):
        if parent.exists() and (parent.is_symlink() or parent.is_junction()):
            raise ResearchError("ACQUISITION_REDIRECTED_PATH")
    if latest_completed_xnys_session(_now())["latest_completed_session_date"] != p["end"]:
        raise ResearchError("ACQUISITION_REVIEW_EXPIRED")
    frame,metadata=_fetch(p)
    acquired_at=_now().isoformat(timespec="microseconds")
    if instant(acquired_at)<instant(p["reviewed_at"]):
        raise ResearchError("ACQUISITION_CLOCK_REVERSED")
    rows=normalize(frame,metadata,proposal)
    normalized=encode({"scope":"PROVIDER_NORMALIZED_ROWS_NOT_RAW_HTTP", "rows":rows,
                       "currency":metadata["currency"],"instrumentType":metadata["instrumentType"],"symbol":metadata["symbol"]})
    output=io.StringIO(newline="");writer=csv.writer(output,lineterminator="\n")
    writer.writerow(("session","ticker","close"))
    writer.writerows((r["session"],r["ticker"],r["close"]) for r in rows)
    data=output.getvalue().encode()
    receipt={"contract":"chronos.qqq_research_acquisition_receipt.v1", "plan":proposal,
             "retrieved_at":acquired_at,"normalized_provider_sha256":hashlib.sha256(normalized).hexdigest(),
             "csv_sha256":hashlib.sha256(data).hexdigest(),"rows":len(rows),"library":"yfinance",
             "library_version":__import__("importlib.metadata",fromlist=["version"]).version("yfinance"),
             "price_scope":"NO_SPLITS_IN_PERIOD_AUTO_ADJUST_FALSE", "source_authenticity_certified":False,
             "original_row_repair_certified":False,"historical_public_availability_certified":False,
             "production_connected":False,"execution_authority":False}
    receipt_sha=digest(receipt)
    target=ROOT/receipt_sha
    ROOT.mkdir(parents=True,exist_ok=True)
    staging=Path(tempfile.mkdtemp(prefix="pending_",dir=ROOT))
    manifest={"contract":PRICE_CONTRACT,"data_model":"RETROSPECTIVE_RESEARCH", "price_semantics":"USD_UNADJUSTED_CLOSE",
              "retrieved_at":acquired_at,"source_ref":"https://finance.yahoo.com/quote/QQQ/history/",
              "csv_name":"prices.csv","csv_sha256":receipt["csv_sha256"]}
    for name,raw in (("prices.csv",data),("manifest.json",encode(manifest)),("provider_normalized.json",normalized),("acquisition.json",encode(receipt))):
        with (staging/name).open("xb") as stream:stream.write(raw)
    verified=read_price_artifact(staging/"manifest.json",acquired_at)
    os.rename(staging,target)
    final=read_price_artifact(target/"manifest.json",acquired_at)
    if final!=verified:raise ResearchError("ACQUISITION_POST_RENAME_CHANGED")
    return {"status":"VERIFIED_RETROSPECTIVE_RESEARCH_FILES", "plan_sha256":proposal["sha256"],
            "receipt_sha256":receipt_sha,"artifact_sha256":final["sha256"],"directory":str(target),
            "network_calls":True,"filesystem_writes":True,"db_writes":False,"production_connected":False}

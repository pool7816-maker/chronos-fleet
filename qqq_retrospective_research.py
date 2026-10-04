"""Approved local receipt to a separate hindsight QQQ benchmark; no vintage invention."""
from pathlib import Path
import hashlib
from datetime import datetime,timezone
from research_observations import ResearchError,digest,encode,read_json,instant,number
from research_price_acquisition import _validate,ROOT
from analyzers.execution_lineage import _is_xnys_session
from research_observations import day
from research_replay import _metrics

CONTRACT="chronos.qqq_retrospective_benchmark.v1"
APPROVED_RECEIPT="80815c0419df5629b2c25367e89ed284195be70a72aa49d5aaac59cd5cd821fa"
FILES=("acquisition.json","manifest.json","provider_normalized.json","prices.csv")


def load_local(receipt=APPROVED_RECEIPT):
    from analyzers.annex_state import _hash
    _hash(receipt)
    root=ROOT/receipt
    if any(p.is_symlink() or p.is_junction() for p in (root,*root.parents)):raise ResearchError("QQQ_RESEARCH_REDIRECTED_PATH")
    files={}
    for name in FILES:
        with (root/name).open("rb") as stream:raw=stream.read(4_000_001)
        if len(raw)>4_000_000:raise ResearchError("QQQ_RESEARCH_SIZE")
        files[name]=raw.decode("utf-8")
    return {"receipt_sha256":receipt,"files":files}


def run(value,*,commission_bps=7.,read_at=None):
    import csv,io
    if set(value)!={"receipt_sha256","files"} or set(value["files"])!=set(FILES):raise ResearchError("QQQ_RESEARCH_INPUT")
    files=value["files"]
    if any(not isinstance(v,str) or len(v.encode())>4_000_000 for v in files.values()):raise ResearchError("QQQ_RESEARCH_SIZE")
    receipt=read_json(files["acquisition.json"].encode());m=read_json(files["manifest.json"].encode())
    normalized=read_json(files["provider_normalized.json"].encode())
    read_at=read_at or datetime.now(timezone.utc).isoformat()
    if (digest(receipt)!=value["receipt_sha256"] or receipt.get("contract")!="chronos.qqq_research_acquisition_receipt.v1"
            or instant(receipt["retrieved_at"])>instant(read_at) or
            any(receipt.get(k) is not False for k in ("source_authenticity_certified","original_row_repair_certified",
                "historical_public_availability_certified","production_connected","execution_authority"))):
        raise ResearchError("QQQ_RESEARCH_RECEIPT")
    plan=_validate(receipt["plan"])
    if instant(receipt["retrieved_at"])<instant(plan["reviewed_at"]):raise ResearchError("QQQ_RESEARCH_CLOCK")
    sha=lambda text:hashlib.sha256(text.encode()).hexdigest()
    if (sha(files["prices.csv"])!=receipt["csv_sha256"] or sha(files["provider_normalized.json"])!=receipt["normalized_provider_sha256"]
            or m.get("csv_sha256")!=receipt["csv_sha256"] or m.get("retrieved_at")!=receipt["retrieved_at"]
            or m.get("data_model")!="RETROSPECTIVE_RESEARCH" or m.get("price_semantics")!="USD_UNADJUSTED_CLOSE"
            or normalized.get("currency")!="USD" or normalized.get("symbol")!="QQQ" or normalized.get("instrumentType")!="ETF"):
        raise ResearchError("QQQ_RESEARCH_BYTES_OR_SEMANTICS")
    rows=normalized["rows"]
    if [r["session"] for r in rows]!=plan["expected_sessions"] or len(rows)!=receipt["rows"]:
        raise ResearchError("QQQ_RESEARCH_COVERAGE")
    csv_rows=list(csv.DictReader(io.StringIO(files["prices.csv"])))
    if len(csv_rows)!=len(rows):raise ResearchError("QQQ_RESEARCH_PRICE_GRID")
    for row,c in zip(rows,csv_rows):
        if (row["ticker"]!="QQQ" or not _is_xnys_session(day(row["session"])) or row["stock_split"]!=0 or
                c!={"session":row["session"],"ticker":"QQQ","close":str(row["close"])}):
            raise ResearchError("QQQ_RESEARCH_PRICE_GRID")
        number(row["close"],1e-12,1e12);number(row["provider_adjusted_close"],1e-12,1e12);number(row["dividend_usd"],0,1e12)
    number(commission_bps,0,1000)
    rate=commission_bps/10000
    history=[];previous=None
    for r in rows:
        ret=r["provider_adjusted_close"]/previous-1 if previous else -rate/(1+rate)
        history.append({"return":ret,"cost":rate/(1+rate) if previous is None else 0.,"traded_notional":1/(1+rate) if previous is None else 0.,"pre_trade_nav":1.})
        previous=r["provider_adjusted_close"]
    body={"contract":CONTRACT,"input_sha256":digest(value),"receipt_sha256":value["receipt_sha256"],
          "known_at":receipt["retrieved_at"],"period_start":rows[0]["session"],"period_end":rows[-1]["session"],"sessions":len(rows),
          "price_model":"PROVIDER_ADJUSTED_CLOSE_DIAGNOSTIC_NOT_CERTIFIED_TOTAL_RETURN",
          "commission_bps":commission_bps,"capital_model":"ONE_USD_NORMALIZED_FRACTIONAL_ENTRY_FEE_NO_EXIT_NO_FLOWS",
          "metrics":_metrics(history),"rows":rows,"historical_decision_inputs_available":False,
          "oos_qualification":"RETROSPECTIVE_NOT_OOS", "missing_comparison_prices":["SPY","NTSX","RPAR","V2_CORE_GRID"],
          "original_row_repair_certified":False,"source_authenticity_certified":False,"full_v2_control_certified":False,
          "acceptance_criteria":"UNSET","production_connected":False,"execution_authority":False}
    return {"payload":body,"sha256":digest(body)}

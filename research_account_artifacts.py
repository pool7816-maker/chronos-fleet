"""Research book examples and verified, bounded portable ZIPs."""
from copy import deepcopy
import io
import hashlib
import zipfile

from research_observations import ResearchError,digest,encode,read_json
import v2_account_replay as account
import v2_replay as foundation

CONTRACT="chronos.research_account_artifact.v1"
MAX_BYTES=16_000_000


def example():
    from strategy_registry import destination_asset_tickers
    tickers=sorted(set(destination_asset_tickers())|{"SGOV","QQQ","SPY","NTSX","RPAR"})
    dates=("2026-09-21","2026-09-22","2026-09-23","2026-09-24","2026-09-25")
    frames=[]
    for i,d in enumerate(dates[:-1]):
        source={"observed_at":d+"T20:00:00+00:00","released_at":d+"T20:01:00+00:00",
                "retrieved_at":d+"T20:02:00+00:00","vintage":"synthetic-example",
                "source_ref":"SYNTHETIC_NOT_MARKET_DATA"}
        frames.append({"decision_at":d+"T20:03:00+00:00","execution_at":dates[i+1]+"T20:00:00+00:00",
          "decision_prices":{t:{"value":100.,"source":deepcopy(source)} for t in tickers},
          "execution_prices":dict.fromkeys(tickers,100.),
          "signals":{"layer0_active":False,"layer1_score":0,"qqq_mdd":-.01,
                     "sma20_confirmed":True,"sma60_confirmed":True,"economic_quadrant":None,
                     "qld_cap_pct":None,"risk_buys_blocked":False,"blocked_buy_tickers":[],
                     "contribution_park_fraction":0.,"data_ready":True},
          "signal_source":deepcopy(source),"contribution_usd":1000.,"ammo_approval":None})
    return {"contract":account.CONTRACT,
            "foundation":{"contract":foundation.CONTRACT,"engine_identity":foundation.engine_identity(),
              "data_kind":"SYNTHETIC","execution_model":foundation.EXECUTION_MODEL,
              "price_semantics":foundation.PRICE_SEMANTICS,
              "initial":{"cash_usd":10000.,"positions":dict.fromkeys(tickers,0)},
              "costs":{"commission_bps":7.,"minimum_commission_usd":0.},"frames":frames},
            "events":[{"action":"CONTRIBUTION","fx_rate":1300.} for _ in frames],
            "initial_lots":[],"settlement_sessions":1,"fx_spread_bps":7.5}


def build(spec,result,*,source_input=None,source_result=None):
    account.verify_result(spec,result)
    files={"input.json":encode(spec),"result.json":encode(result),
           "README.txt":b"Research only; declared inputs, no production authority or actual tax certification.\n"}
    if (source_input is None)!=(source_result is None):raise ResearchError("ACCOUNT_ARTIFACT_SOURCE_PAIR")
    contract=CONTRACT
    if source_input is not None:
        from v2_account_sources import replay as source_replay
        expected=source_replay(source_input,spec,source_result["payload"]["mode"])
        if expected!=source_result or source_result["payload"]["account_result"]!=result:
            raise ResearchError("ACCOUNT_ARTIFACT_SOURCE_REPLAY")
        files["source_input.json"]=encode(source_input)
        files["source_result.json"]=encode(source_result)
        contract="chronos.research_account_artifact.v2"
    manifest={"contract":contract,"files":{k:hashlib.sha256(v).hexdigest() for k,v in files.items()},
              "input_sha256":digest(spec),"result_sha256":result["sha256"]}
    files["manifest.json"]=encode(manifest)
    if sum(len(v) for v in files.values())>MAX_BYTES:raise ResearchError("ACCOUNT_ARTIFACT_SIZE")
    out=io.BytesIO()
    with zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED) as z:
        for k,v in files.items():
            info=zipfile.ZipInfo(k,(2026,1,1,0,0,0));info.compress_type=zipfile.ZIP_DEFLATED
            z.writestr(info,v)
    return out.getvalue()


def read(data,*,recompute=True):
    if not isinstance(data,bytes) or len(data)>MAX_BYTES:raise ResearchError("ACCOUNT_ARTIFACT_SIZE")
    basic={"input.json","result.json","README.txt","manifest.json"}
    extended=basic|{"source_input.json","source_result.json"}
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            infos=z.infolist()
            names={i.filename for i in infos}
            if len(infos)!=len(names) or names not in (basic,extended) or sum(i.file_size for i in infos)>MAX_BYTES or any(i.flag_bits&1 or i.is_dir() or (i.external_attr>>16)&0o170000==0o120000 for i in infos):
                raise ResearchError("ACCOUNT_ARTIFACT_ENTRIES")
            files={k:z.read(k) for k in names}
    except (OSError,zipfile.BadZipFile,RuntimeError) as e:
        raise ResearchError("ACCOUNT_ARTIFACT_ZIP") from e
    m=read_json(files.pop("manifest.json"))
    expected_contract=CONTRACT if names==basic else "chronos.research_account_artifact.v2"
    if m.get("contract")!=expected_contract or set(m.get("files",{}))!=set(files):
        raise ResearchError("ACCOUNT_ARTIFACT_MANIFEST")
    if any(hashlib.sha256(v).hexdigest()!=m["files"][k] for k,v in files.items()):
        raise ResearchError("ACCOUNT_ARTIFACT_HASH")
    spec,result=read_json(files["input.json"]),read_json(files["result.json"])
    if digest(spec)!=m["input_sha256"] or result["sha256"]!=m["result_sha256"] or digest(result["payload"])!=result["sha256"]:
        raise ResearchError("ACCOUNT_ARTIFACT_RESULT")
    if (result["payload"].get("contract")!=account.CONTRACT
            or result["payload"].get("production_connected") is not False
            or result["payload"].get("execution_authority") is not False
            or result["payload"].get("full_v2_control_certified") is not False
            or result["payload"].get("acceptance_criteria")!="UNSET"
            or result["payload"].get("input_sha256")!=digest(spec)):
        raise ResearchError("ACCOUNT_ARTIFACT_AUTHORITY")
    source_input=read_json(files["source_input.json"]) if "source_input.json" in files else None
    source_result=read_json(files["source_result.json"]) if "source_result.json" in files else None
    if source_input is not None:
        p=source_result["payload"]
        if (digest(p)!=source_result["sha256"] or p["raw_signal_input_sha256"]!=digest(source_input)
                or p["derived_account_spec"]!=spec or p["account_result"]!=result
                or p.get("execution_authority") is not False or p.get("production_connected") is not False
                or p.get("full_v2_control_certified") is not False):
            raise ResearchError("ACCOUNT_ARTIFACT_SOURCE_BINDING")
        if recompute:
            from v2_account_sources import replay as source_replay
            if source_replay(source_input,spec,p["mode"])!=source_result:
                raise ResearchError("ACCOUNT_ARTIFACT_SOURCE_REPLAY")
    if recompute:account.verify_result(spec,result)
    return {"spec":spec,"result":result,"manifest":m,"source_input":source_input,"source_result":source_result}

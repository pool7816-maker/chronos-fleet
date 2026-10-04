"""Bounded exact-member portable research bundles, verified at explicit storage."""
import hashlib,io,zipfile
from research_observations import ResearchError,digest,encode
from review_bundle import strict_json

CONTRACT="chronos.research_bundle_artifact.v1"
KINDS={"ROBUSTNESS":"장기·민감도 연구", "QQQ_RETROSPECTIVE":"소급 QQQ 가격 연구"}
MAX_BYTES=24_000_000


def calculate(kind,value,options):
    if kind=="ROBUSTNESS":
        from v2_research_robustness import run
    elif kind=="QQQ_RETROSPECTIVE":
        from qqq_retrospective_research import run
    else:raise ResearchError("BUNDLE_KIND")
    return run(value,**options)


def build(kind,value,result,options=None):
    options=options or {}
    if calculate(kind,value,options)!=result:raise ResearchError("BUNDLE_RESULT_REPLAY")
    files={"bundle_input.json":encode(value),"bundle_options.json":encode(options),"bundle_result.json":encode(result),
           "README.txt":b"Research only. Hindsight is never an as-of vintage. No production or orders.\n"}
    m={"contract":CONTRACT,"kind":kind,"files":{n:hashlib.sha256(v).hexdigest() for n,v in files.items()},
       "input_sha256":digest(value),"options_sha256":digest(options),"result_sha256":result["sha256"]}
    files["manifest.json"]=encode(m)
    if sum(map(len,files.values()))>MAX_BYTES:raise ResearchError("BUNDLE_SIZE")
    out=io.BytesIO()
    with zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED) as z:
        for n,v in files.items():
            info=zipfile.ZipInfo(n,(2026,1,1,0,0,0));info.compress_type=zipfile.ZIP_DEFLATED;z.writestr(info,v)
    return out.getvalue()


def read(raw,*,recompute=False):
    if not isinstance(raw,bytes) or len(raw)>MAX_BYTES:raise ResearchError("BUNDLE_SIZE")
    names={"bundle_input.json","bundle_options.json","bundle_result.json","README.txt","manifest.json"}
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            infos=z.infolist()
            if (len(infos)!=5 or {i.filename for i in infos}!=names or sum(i.file_size for i in infos)>MAX_BYTES or
                    any(i.flag_bits&1 or i.is_dir() or (i.external_attr>>16)&0o170000==0o120000 for i in infos)):
                raise ResearchError("BUNDLE_ENTRIES")
            files={n:z.read(n) for n in names}
    except (OSError,zipfile.BadZipFile,RuntimeError) as exc:raise ResearchError("BUNDLE_ZIP") from exc
    # All decompressed members are already bounded by the 24 MB ZIP ceiling.
    # Reuse duplicate/nonfinite rejection without the old 4 MB input-only limit.
    try:
        m=strict_json(files.pop("manifest.json"));value=strict_json(files["bundle_input.json"])
        options=strict_json(files["bundle_options.json"]);r=strict_json(files["bundle_result.json"])
    except (ValueError,TypeError,RecursionError,UnicodeError) as exc:
        raise ResearchError("BUNDLE_JSON_INVALID") from exc
    if (m.get("contract")!=CONTRACT or m.get("kind") not in KINDS or set(m.get("files",{}))!=set(files) or
            any(hashlib.sha256(v).hexdigest()!=m["files"][n] for n,v in files.items()) or
            digest(value)!=m.get("input_sha256") or digest(options)!=m.get("options_sha256") or
            r.get("sha256")!=m.get("result_sha256") or digest(r["payload"])!=r["sha256"] or
            r["payload"].get("input_sha256")!=digest(value) or
            any(r["payload"].get(k) is not False for k in ("full_v2_control_certified","source_authenticity_certified","production_connected","execution_authority")) or
            r["payload"].get("acceptance_criteria")!="UNSET"):
        raise ResearchError("BUNDLE_HASH_OR_AUTHORITY")
    contracts={"ROBUSTNESS":"chronos.v2_research_robustness.v1","QQQ_RETROSPECTIVE":"chronos.qqq_retrospective_benchmark.v1"}
    if r["payload"].get("contract")!=contracts[m["kind"]]:raise ResearchError("BUNDLE_KIND_CONTRACT")
    if recompute and calculate(m["kind"],value,options)!=r:raise ResearchError("BUNDLE_RESULT_REPLAY")
    return {"manifest":m,"bundle_input":value,"bundle_options":options,"bundle_result":r}

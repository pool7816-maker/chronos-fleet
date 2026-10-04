import hashlib
import json
from copy import deepcopy
import pytest
from research_observations import ResearchError,digest
from source_recovery import read_price_artifact,recovery_scope,CONTRACT

AT="2026-10-04T05:00:00+00:00"

def artifact(tmp_path,text=None):
    csv=tmp_path/"prices.csv"
    csv.write_text(text or "session,ticker,close\n2026-10-01,QQQ,100\n2026-10-02,QQQ,101\n",encoding="utf-8")
    m={"contract":CONTRACT,"data_model":"RETROSPECTIVE_RESEARCH","price_semantics":"USD_UNADJUSTED_CLOSE",
       "retrieved_at":AT,"source_ref":"synthetic artifact; no authentication","csv_name":csv.name,
       "csv_sha256":hashlib.sha256(csv.read_bytes()).hexdigest()}
    path=tmp_path/"manifest.json";path.write_text(json.dumps(m),encoding="utf-8")
    return path,m

def test_research_history_never_repairs_unknown_original_rows(tmp_path):
    path,m=artifact(tmp_path);r=read_price_artifact(path,AT)
    p={"ticker":"QQQ","missing_stored_date_sessions":["2026-10-01"],"rows":[{"row_id":7,"review_state":"UNKNOWN_OR_INVALID_PRICE_ASOF"}]}
    inv={"payload":p,"sha256":digest(p)}
    report=recovery_scope(inv,[r])["payload"]
    assert report["rows"][0]["state"]=="NEW_RETROSPECTIVE_RESEARCH_ONLY"
    assert report["unknown_original_rows"]==[7]
    assert report["unmatched_original_dates_remain_unknown"]
    assert not report["db_writes"]
    assert r["payload"]["historical_released_at"] is None

@pytest.mark.parametrize("mutation",["duplicate","weekend","future","nan","adjusted","path","hash","future_retrieved"])
def test_incompatible_or_unsafe_artifacts_fail_closed(tmp_path,mutation):
    text=None
    if mutation=="duplicate":text="session,ticker,close\n2026-10-01,QQQ,100\n2026-10-01,QQQ,100\n"
    elif mutation=="weekend":text="session,ticker,close\n2026-10-03,QQQ,100\n"
    elif mutation=="future":text="session,ticker,close\n2026-10-05,QQQ,100\n"
    elif mutation=="nan":text="session,ticker,close\n2026-10-01,QQQ,nan\n"
    path,m=artifact(tmp_path,text)
    if mutation=="adjusted":m["price_semantics"]="ADJUSTED_CLOSE"
    elif mutation=="path":m["csv_name"]="../prices.csv"
    elif mutation=="hash":m["csv_sha256"]="0"*64
    elif mutation=="future_retrieved":m["retrieved_at"]="2026-10-05T05:00:00+00:00"
    path.write_text(json.dumps(m),encoding="utf-8")
    with pytest.raises(ResearchError):read_price_artifact(path,AT)

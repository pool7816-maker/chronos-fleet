"""Explicit offline research calculation. No operating DB, network or orders."""
import argparse
import json
from pathlib import Path
from research_observations import read_json
import v2_account_replay
import v2_research_campaign
from research_account_artifacts import build


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("input")
    p.add_argument("--common-comparison",action="store_true")
    p.add_argument("--oos-start")
    p.add_argument("--write-report")
    p.add_argument("--write-account-zip")
    a=p.parse_args(argv)
    try:
        path=Path(a.input).resolve(strict=True)
        if path.stat().st_size>4_000_000:raise ValueError("INPUT_SIZE")
        spec=read_json(path.read_bytes())
        result=v2_research_campaign.run(spec,oos_start=a.oos_start) if a.common_comparison else v2_account_replay.replay(spec)
        if a.write_account_zip and a.common_comparison:raise ValueError("ACCOUNT_ZIP_REQUIRES_SINGLE_ACCOUNT_PATH")
        if a.write_report:
            with Path(a.write_report).open("x",encoding="utf-8") as f:json.dump(result,f,ensure_ascii=False,indent=2)
        if a.write_account_zip:
            data=build(spec,result)
            with Path(a.write_account_zip).open("xb") as f:f.write(data)
        print(json.dumps({"result_sha256":result["sha256"],"production_connected":False,"execution_authority":False,
                          "result":result},ensure_ascii=False,indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({"status":"UNAVAILABLE","error":str(exc),"operating_db_writes":False},ensure_ascii=False))
        return 1

if __name__=="__main__":
    raise SystemExit(main())

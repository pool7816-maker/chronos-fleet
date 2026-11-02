"""Explicit private startpoint candidate review. Never writes financial records."""
import argparse
from datetime import datetime, timezone
import json

from account_startpoint import review
from price_evidence_review import read_file
from research_observations import read_json
from replay_usd_account import write_private_report


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input")
    p.add_argument("--reviewed-at")
    p.add_argument("--write-review")
    args = p.parse_args(argv)
    try:
        candidate = read_json(read_file(args.input, 200_000))
        result = review(candidate, args.reviewed_at or datetime.now(timezone.utc).isoformat(timespec="microseconds"))
        if args.write_review: write_private_report(args.write_review, {"candidate":candidate,"review":result})
        body = result["payload"]
        print(json.dumps({"status":body["state"],"result_sha256":result["sha256"],
            "issues":[i["code"] for i in body["issues"]],"db_writes":False,"performance_tracking_started":False}))
        return 0
    except (OSError, ValueError, TypeError, KeyError, OverflowError):
        print(json.dumps({"status":"UNAVAILABLE","error":"STARTPOINT_REVIEW_UNAVAILABLE","db_writes":False}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

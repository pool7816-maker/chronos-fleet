"""Explicit offline normalized USD calculation; default output is a safe summary."""
import argparse
import json
from pathlib import Path

from analyzers.usd_account_replay import replay
from research_observations import ResearchError, read_json

ROOT = Path(__file__).resolve().parent


def write_private_report(name, result):
    target = Path(name).resolve()
    if ROOT in target.parents and not target.is_relative_to(ROOT / "logs"):
        raise ResearchError("REPORT_REQUIRES_PRIVATE_OR_IGNORED_PATH")
    with target.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input")
    p.add_argument("--write-report")
    p.add_argument("--compare-qqq", action="store_true")
    p.add_argument("--money-weighted", action="store_true")
    args = p.parse_args(argv)
    try:
        path = Path(args.input).resolve(strict=True)
        # Reuse the existing strict research reader: duplicates/NaN are rejected.
        if not path.is_file() or path.stat().st_size > 4_000_000:
            raise ResearchError("USD_CLI_INPUT_SIZE")
        with path.open("rb") as stream:
            raw = stream.read(4_000_001)
        spec = read_json(raw)
        if args.compare_qqq and args.money_weighted:
            raise ResearchError("USD_SELECT_ONE_REVIEW_MODE")
        if args.compare_qqq:
            from analyzers.usd_account_comparison import compare
            result = compare(spec)
        elif args.money_weighted:
            from analyzers.declared_money_weighted_return import review_usd_replay
            result = review_usd_replay(spec)
        else:
            result = replay(spec)
        if args.write_report:
            write_private_report(args.write_report, result)
        rows = result["payload"]["replay"]["payload"]["rows"] if args.money_weighted else result["payload"]["rows"]
        summary = {"status": result["payload"]["state"], "result_sha256": result["sha256"],
                   "session_count": len(rows), "account_return_certified": False,
                   "db_writes": False, "external_network_used": False}
        if args.money_weighted:
            metric=result["payload"]["money_weighted_return"]["payload"]
            summary.update(money_weighted_state=metric["state"],annualized_money_weighted_return_pct=metric["annualized_return_pct"])
        print(json.dumps(summary, ensure_ascii=False))
        return 0
    except (ResearchError, OSError) as exc:
        print(json.dumps({"status": "UNAVAILABLE", "error": str(exc) if isinstance(exc, ResearchError) else "LOCAL_INPUT_OR_OUTPUT_UNAVAILABLE",
                          "db_writes": False, "external_network_used": False}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

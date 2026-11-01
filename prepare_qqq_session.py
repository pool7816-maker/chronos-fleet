"""Plan, explicitly apply, or inspect one historical QQQ research session."""
import argparse
from importlib import metadata
import json
import subprocess
from pathlib import Path

from research_observations import read_json
from research_session_acquisition import plan, acquire, inspect_artifact, _now, _read
from replay_usd_account import write_private_report


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--session")
    mode.add_argument("--plan")
    mode.add_argument("--inspect-directory")
    p.add_argument("--research-root")
    p.add_argument("--context-sha256")
    p.add_argument("--reviewed-at")
    p.add_argument("--apply", action="store_true")
    p.add_argument("--expected-plan-sha256")
    p.add_argument("--expected-receipt-sha256")
    p.add_argument("--write-plan")
    p.add_argument("--write-report")
    args = p.parse_args(argv)
    try:
        if args.expected_receipt_sha256 and not args.inspect_directory:
            raise ValueError("receipt hash is only for inspection")
        if args.expected_plan_sha256 and not args.inspect_directory and not args.apply:
            raise ValueError("expected plan hash is for apply or inspection")
        if args.inspect_directory:
            if args.apply or args.write_plan or args.research_root or args.context_sha256 or args.reviewed_at:
                raise ValueError("invalid inspect arguments")
            result = inspect_artifact(args.inspect_directory, args.expected_plan_sha256,
                                      expected_receipt_sha256=args.expected_receipt_sha256)
        else:
            if args.plan:
                if args.research_root or args.context_sha256 or args.reviewed_at:
                    raise ValueError("saved plan cannot be overridden")
                proposal = read_json(_read(Path(args.plan)))
            else:
                if args.apply:
                    raise ValueError("save and review a plan before apply")
                proposal = plan(args.session, args.reviewed_at or _now().isoformat(timespec="microseconds"),
                    args.research_root, context_sha256=args.context_sha256, library_version=metadata.version("yfinance"))
            if args.write_plan:
                if args.apply: raise ValueError("do not mix writing plan with acquisition")
                write_private_report(args.write_plan, proposal)
            result = acquire(proposal, apply=args.apply, expected_plan_sha256=args.expected_plan_sha256)
        if args.write_report:
            write_private_report(args.write_report, result)
        if result["status"] == "DRY_RUN":
            shown = {"status": result["status"], "plan_sha256": result["plan"]["sha256"],
                     "session": result["plan"]["payload"]["session"], "network_calls": False, "db_writes": False}
        else:
            shown = {k: result[k] for k in ("status", "plan_sha256", "receipt_sha256", "session", "known_at", "db_writes")}
            shown.update(source_authenticity_certified=False, original_row_repair_certified=False)
        print(json.dumps(shown, ensure_ascii=False))
        return 0
    except (OSError, ValueError, TypeError, KeyError, OverflowError, subprocess.SubprocessError, metadata.PackageNotFoundError):
        print(json.dumps({"status": "UNAVAILABLE", "error": "SINGLE_SESSION_RESEARCH_UNAVAILABLE", "inspect_existing_attempt": args.apply, "db_writes": False}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

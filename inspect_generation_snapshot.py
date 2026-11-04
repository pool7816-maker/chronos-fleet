"""Plan or run a pinned offline generation audit. Never opens a live/retired DB."""
import argparse
import json
from pathlib import Path
import subprocess

import generation_snapshot_audit as audit
from research_observations import ResearchError, encode, read_json


def _read(path):
    path = Path(path)
    if not path.is_absolute() or not path.is_file() or path.stat().st_size > audit.MAX_PLAN_BYTES:
        raise ResearchError("OFFLINE_AUDIT_PLAN_FILE_OR_SIZE")
    with path.open("rb") as stream:
        return read_json(stream.read(audit.MAX_PLAN_BYTES + 1))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    plan = commands.add_parser("plan")
    plan.add_argument("--snapshot", required=True)
    plan.add_argument("--snapshot-sha256", required=True)
    plan.add_argument("--bundle", required=True)
    plan.add_argument("--manifest-sha256", required=True)
    plan.add_argument("--pin", required=True, help="Absolute path to an externally retained sequence/SHA JSON")
    plan.add_argument("--seconds", type=float, default=60.)
    plan.add_argument("--output", required=True)
    run = commands.add_parser("run")
    run.add_argument("--plan", required=True)
    run.add_argument("--expect-plan-sha256", required=True)
    run.add_argument("--job-directory", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "plan":
            value = audit.make_plan(args.snapshot, args.snapshot_sha256, args.bundle, args.manifest_sha256,
                                    _read(args.pin), seconds=args.seconds)
            audit.write_new_private(args.output, value)
            summary = {"state": "OFFLINE_PLAN_CREATED", "plan_sha256": value["sha256"], "job_seconds": args.seconds}
        else:
            value = audit.run_plan(_read(args.plan), args.expect_plan_sha256, args.job_directory)
            body = value["payload"]
            summary = {"state": body["state"], "result_sha256": value["sha256"], "error_code": body["error_code"],
                       "elapsed_seconds": body["elapsed_seconds"], "sequence": body.get("report", {}).get("payload", {}).get("sequence")
                       if body.get("report") else None}
        summary.update(production_capacity_certified=False, production_budgets_changed=False, source_sql_writes=False,
                       production_connected=False, execution_authority=False)
        print(encode(summary).decode())
        return 0 if args.command == "plan" or value["payload"]["state"] == "VERIFIED_OFFLINE_FULL_REPLAY" else 1
    except (ResearchError, ValueError, TypeError, KeyError, OSError, subprocess.SubprocessError):
        print(json.dumps({"state": "UNAVAILABLE", "code": "OFFLINE_AUDIT_LOCAL_INPUT_OR_PLAN_REJECTED",
                          "existing_files_preserved": True, "production_connected": False, "source_sql_writes": False}))
        return 1
if __name__ == "__main__":
    raise SystemExit(main())

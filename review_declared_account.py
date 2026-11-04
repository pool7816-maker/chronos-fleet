"""Explicit offline opening/followup review. Outputs only NEW private files."""
import argparse
import hashlib
from pathlib import Path

import declared_account_report as report
from research_observations import ResearchError, encode, read_json


def _read(path):
    source = Path(path)
    if not source.is_absolute() or not source.is_file() or source.stat().st_size > 4_000_000:
        raise ResearchError("ACCOUNT_REPORT_INPUT_PATH_OR_SIZE")
    with source.open("rb") as stream:
        return read_json(stream.read(4_000_001))


def write_new_private(path, value):
    target = Path(path)
    if not target.is_absolute():
        raise ResearchError("ACCOUNT_REPORT_ABSOLUTE_OUTPUT_REQUIRED")
    if any(p.is_symlink() or p.is_junction() for p in (target, *target.parents)):
        raise ResearchError("ACCOUNT_REPORT_LINKED_OUTPUT_REJECTED")
    target = target.resolve()
    if not target.parent.is_dir() or target.exists() or any((p / ".git").exists() for p in target.parents):
        raise ResearchError("ACCOUNT_REPORT_NEW_PRIVATE_OUTPUT_REQUIRED")
    raw = encode(value) + b"\n"
    with target.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        import os
        os.fsync(stream.fileno())
    return hashlib.sha256(raw).hexdigest()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--opening", required=True)
    parser.add_argument("--reviewed-at", required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--followup")
    mode.add_argument("--template", action="store_true")
    parser.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    try:
        opening = _read(args.opening)
        value = report.template(opening, args.reviewed_at) if args.template else report.review(
            opening, _read(args.followup), args.reviewed_at)
        output_sha = write_new_private(args.output, value)
        print(encode({"state": "INCOMPLETE_TEMPLATE" if args.template else value["payload"]["state"],
                      "output_sha256": output_sha, "result_sha256": None if args.template else value["sha256"],
                      "account_return_certified": False, "db_writes": False, "external_network_used": False}).decode())
        return 0
    except (ResearchError, ValueError, TypeError, KeyError, OSError, OverflowError, RecursionError):
        print(encode({"state": "UNAVAILABLE", "code": "ACCOUNT_REPORT_LOCAL_INPUT_OR_OUTPUT_REJECTED",
                      "existing_files_preserved": True, "db_writes": False, "external_network_used": False}).decode())
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

"""Compare explicitly pinned existing price artifacts against an offline snapshot."""
import argparse
from datetime import datetime, timezone
import json

from price_evidence_review import read_file, load_packets, review
from research_observations import read_json, digest
from research_session_acquisition import _hash
from replay_usd_account import write_private_report


def run(snapshot_file, snapshot_sha256, snapshot_at, source_specs_file, *, evidence_read_at=None):
    raw = read_json(read_file(snapshot_file))
    if digest(raw) != _hash(snapshot_sha256): raise ValueError("snapshot hash mismatch")
    packets = load_packets(read_json(read_file(source_specs_file, 64_000)))
    return review(raw, snapshot_at, packets,
                  evidence_read_at=evidence_read_at or datetime.now(timezone.utc).isoformat(timespec="microseconds"))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--snapshot", required=True)
    p.add_argument("--expected-snapshot-sha256", required=True)
    p.add_argument("--snapshot-at", required=True)
    p.add_argument("--source-specs", required=True)
    p.add_argument("--evidence-read-at")
    p.add_argument("--write-review")
    args = p.parse_args(argv)
    try:
        result = run(args.snapshot, args.expected_snapshot_sha256, args.snapshot_at,
                     args.source_specs, evidence_read_at=args.evidence_read_at)
        if args.write_review: write_private_report(args.write_review, result)
        payload = result["payload"]
        print(json.dumps({"status":payload["state"], "snapshot_at":payload["snapshot_at"],
            "evidence_read_at":payload["evidence_read_at"], "source_sha256":payload["source_sha256"],
            "result_sha256":result["sha256"], "summary":payload["summary"],
            "db_writes":False, "external_network_used":False, "price_repair_authorized":False}, ensure_ascii=False))
        return 0
    except (OSError, ValueError, TypeError, KeyError, OverflowError, IndexError):
        print(json.dumps({"status":"UNAVAILABLE", "error":"PRICE_EVIDENCE_REVIEW_UNAVAILABLE",
                          "db_writes":False, "external_network_used":False}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

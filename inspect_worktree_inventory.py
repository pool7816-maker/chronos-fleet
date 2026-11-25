"""Explicit bounded read-only inventory of D:\\chronos-fleet's registered worktrees.

Only D:\\chronos-fleet and registered paths under the fixed four worktree bases
are allowed. Writes metadata to a NEW selected private evidence directory.
Does not open tracked source/configuration contents or traverse capsule members.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from worktree_inventory_review import InventoryError, inventory, plain_path, summary

from installation_paths import FLEET_ROOT

SOURCE_ROOT = FLEET_ROOT
WORKTREE_BASE = Path(r"C:\Users\Administrator\.codex\worktrees")
MAX_REPORT_BYTES = 10_000_000


def run(source_root, output_dir):
    source_root = plain_path(source_root)
    if source_root != plain_path(SOURCE_ROOT):
        raise InventoryError("FIXED_MAIN_SOURCE_ROOT_REQUIRED")
    output_dir = plain_path(output_dir)
    base = plain_path(WORKTREE_BASE)
    # These are the project's registered storage roots, not a drive-wide search.
    extra = (source_root / ".worktrees", source_root / ".claude" / "worktrees",
             source_root.parent / (source_root.name + "-worktrees"))
    bases = (base, *extra)
    if (output_dir.exists() or not output_dir.parent.is_dir() or output_dir == source_root
            or output_dir.is_relative_to(source_root) or source_root.is_relative_to(output_dir)
            or any(output_dir == value or output_dir.is_relative_to(value) or value.is_relative_to(output_dir)
                   for value in bases)):
        raise InventoryError("NEW_EXTERNAL_OUTPUT_DIRECTORY_REQUIRED")
    report = inventory(source_root, base, additional_worktree_bases=extra)
    tool_hashes = {}
    for name in ("worktree_inventory_review.py", "inspect_worktree_inventory.py"):
        # These two tool sources, never inspected worktree sources, bind the
        # implementation that produced this diagnostic evidence.
        path = plain_path(Path(__file__).resolve().parent / name)
        with path.open("rb") as stream:
            raw = stream.read(200_001)
        if len(raw) > 200_000:
            raise InventoryError("TOOL_SOURCE_SIZE")
        tool_hashes[name] = hashlib.sha256(raw).hexdigest()
    report["tool_sources_sha256"] = tool_hashes
    raw = (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    if len(raw) > MAX_REPORT_BYTES:
        raise InventoryError("REPORT_SIZE")
    result = {**summary(report), "report_sha256": hashlib.sha256(raw).hexdigest()}
    output_dir.mkdir(exist_ok=False)
    with (output_dir / "worktree_inventory.json").open("xb") as stream:
        stream.write(raw)
    with (output_dir / "summary.json").open("x", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        result = run(args.source_root, args.output_dir)
    except (InventoryError, OSError, ValueError) as exc:
        result = {"result": "BLOCKED", "reason": str(exc) if isinstance(exc, InventoryError) else "INVENTORY_IO_FAILED",
                  "immediate_deletion_certifications": 0}
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["result"] == "COMPLETE_METADATA_REVIEW" else 2


if __name__ == "__main__":
    raise SystemExit(main())

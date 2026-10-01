"""Preview a review bundle; --publish is a separate, explicit local export action."""
from __future__ import annotations
import argparse
import json
from pathlib import Path


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="크로노스 연구 자료 묶음 (기본: 저장 없는 검사)")
    parser.add_argument("--history-days", type=int, default=400)
    parser.add_argument("--publish", action="store_true", help="새 로컬 폴더에만 저장")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    if args.publish != bool(args.output):
        parser.error("--publish and --output must be used together")
    from review_bundle import capture_current_bundle, strict_json, publish_bundle
    files = capture_current_bundle(history_days=args.history_days, require_clean=args.publish)
    manifest = strict_json(files["manifest.json"])
    result = {"status": "PREVIEW_NO_FILES_WRITTEN", "manifest": manifest,
              "portfolio_status": strict_json(files["portfolio.json"])["status"],
              "working_tree_dirty": manifest["working_tree_dirty"]}
    if args.publish:
        result["publication"] = publish_bundle(files, args.output)
    print(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

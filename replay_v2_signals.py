"""Offline source-history audit and optional partial path replay; dry-run by default."""
from __future__ import annotations

import argparse
import json

from replay_v2_path import _publish, _read
from research_observations import ResearchError, digest, encode, keys
from v2_signal_replay import replay, replay_with_path, verify_result

BUNDLE_CONTRACT = "chronos.v2_signal_bundle.v1"


def main(argv=None):
    parser = argparse.ArgumentParser(description="원천 이력·신호 연구 — DB/수집/주문 변경 없음")
    parser.add_argument("--input", required=True, help="원천 입력 JSON 또는 --verify 묶음")
    parser.add_argument("--path-input", help="같은 판단 시각의 Phase 114 입력, 핵심 6개 신호만 재계산")
    parser.add_argument("--output", help="명시 보관 경로, 기존 파일 덮어쓰기 금지")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args(argv)
    if args.apply and not args.output:
        parser.error("--apply requires --output")
    if args.verify and (args.apply or args.output or args.path_input):
        parser.error("--verify cannot publish or substitute path inputs")
    try:
        value = _read(args.input)
        if args.verify:
            keys(value, ("contract", "spec", "path_spec", "result"))
            if value["contract"] != BUNDLE_CONTRACT:
                raise ResearchError("V2_SIGNAL_BUNDLE_CONTRACT")
            path_spec = value["path_spec"]
            result = replay_with_path(value["spec"], path_spec) if path_spec is not None else replay(value["spec"])
            if result != value["result"]:
                raise ResearchError("V2_SIGNAL_BUNDLE_MISMATCH")
        else:
            path_spec = _read(args.path_input) if args.path_input else None
            result = replay_with_path(value, path_spec) if path_spec is not None else replay(value)
        cleanup_warning, wrote = None, False
        if args.apply:
            bundle = {"contract": BUNDLE_CONTRACT, "spec": value, "path_spec": path_spec, "result": result}
            cleanup_warning = _publish(args.output, encode(bundle) + b"\n")
            wrote = True
        signals = result["signal_result"] if path_spec is not None else result
        rows = signals["payload"]["rows"]
        print(json.dumps({"ok": True, "mode": "VERIFY" if args.verify else "APPLY" if wrote else "DRY_RUN",
                          "writes": wrote, "cleanup_warning": cleanup_warning,
                          "scope": signals["payload"]["scope"], "frames": len(rows),
                          "blocked_frames": sum(not row["payload"]["runtime_core"]["data_ready"] for row in rows),
                          "difference_frames": sum(bool(row["payload"]["signal_differences"]) for row in rows),
                          "path_recalculated": path_spec is not None, "result_sha256": digest(result),
                          "source_authenticity_certified": False, "full_v2_control_certified": False,
                          "execution_authority": False}, ensure_ascii=False, indent=2))
        return 0
    except (ResearchError, OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
        print(json.dumps({"ok": False, "writes": False, "error": str(exc)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())


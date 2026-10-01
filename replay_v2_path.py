"""Explicit file-only v2 path research CLI; default dry-run, no DB/network."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import tempfile

from research_observations import ResearchError, encode, keys, read_json
from v2_replay import MAX_BYTES, replay, verify_result

BUNDLE_CONTRACT = "chronos.v2_path_bundle.v1"


def _read(path):
    with Path(path).open("rb") as stream:
        return read_json(stream.read(MAX_BYTES + 1))


def _publish(path, raw):
    output = Path(path).resolve()
    if not output.parent.is_dir() or len(raw) > MAX_BYTES:
        raise ResearchError("V2_PATH_OUTPUT_DIRECTORY_OR_SIZE")
    fd, name = tempfile.mkstemp(prefix=".v2-path-", dir=output.parent)
    claimed, cleanup_warning = False, None
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        # Same-volume atomic claim: existing output is never replaced.
        os.link(name, output)
        claimed = True
    finally:
        try:
            os.unlink(name)
        except OSError as exc:
            if not claimed:
                raise
            cleanup_warning = str(exc)
    return cleanup_warning


def main(argv=None):
    parser = argparse.ArgumentParser(description="v2 동결 입력 경로 연구 — 실제 주문/DB 변경 없음")
    parser.add_argument("--input", required=True, help="입력 spec JSON 또는 --verify 묶음 JSON")
    parser.add_argument("--output", help="명시 보관할 JSON 경로, 기존 파일 덮어쓰기 금지")
    parser.add_argument("--apply", action="store_true", help="검증 후 --output에 연구 묶음 보관")
    parser.add_argument("--verify", action="store_true", help="기존 묶음의 입력으로 재계산·대조")
    args = parser.parse_args(argv)
    if args.apply and not args.output:
        parser.error("--apply requires --output")
    if args.verify and (args.output or args.apply):
        parser.error("--verify cannot publish")
    try:
        value = _read(args.input)
        if args.verify:
            keys(value, ("contract", "spec", "result"))
            if value["contract"] != BUNDLE_CONTRACT:
                raise ResearchError("V2_PATH_BUNDLE_CONTRACT")
            verify_result(value["spec"], value["result"])
            result = value["result"]
        else:
            result = replay(value)
        wrote, cleanup_warning = False, None
        if args.apply:
            bundle = {"contract": BUNDLE_CONTRACT, "spec": value, "result": result}
            cleanup_warning = _publish(args.output, encode(bundle) + b"\n")
            wrote = True
        body = result["payload"]
        print(json.dumps({"ok": True, "mode": "VERIFY" if args.verify else "APPLY" if wrote else "DRY_RUN",
                          "writes": wrote, "cleanup_warning": cleanup_warning,
                          "scope": body["scope"], "data_kind": body["data_kind"],
                          "frames": len(body["rows"]), "result_sha256": result["sha256"],
                          "full_v2_control_certified": False, "execution_authority": False,
                          "total_contribution_usd": body["total_contribution_usd"],
                          "total_commission_usd": body["total_commission_usd"]},
                         ensure_ascii=False, indent=2))
        return 0
    except (ResearchError, OSError, ValueError, TypeError, OverflowError) as exc:
        print(json.dumps({"ok": False, "writes": False, "error": str(exc)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())


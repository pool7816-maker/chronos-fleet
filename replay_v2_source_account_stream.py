"""Explicit offline source/latch/book JSONL replay; all output stays local/private."""
import argparse
import hashlib
import json
from pathlib import Path

import v2_source_account_stream as stream
from replay_v2_account_stream import _run_with_engine
from research_observations import ResearchError


def _input_pin(path):
    metadata = path.stat()
    if not path.is_file() or not 0 < metadata.st_size <= 64_000_000:
        raise ResearchError("SOURCE_ACCOUNT_STREAM_INPUT_PATH_OR_SIZE")
    h = hashlib.sha256()
    with path.open("rb") as source:
        for raw in iter(lambda: source.read(1024 * 1024), b""):
            h.update(raw)
    after = path.stat()
    identity = lambda value: (value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns, value.st_nlink)
    if identity(metadata) != identity(after):
        raise ResearchError("SOURCE_ACCOUNT_STREAM_INPUT_CHANGED")
    return {"identity": identity(after), "sha256": h.hexdigest()}


def run(input_path, output_directory, **resume):
    from generation_snapshot_audit import _private_output, _unlinked
    source = _unlinked(Path(input_path))
    pin = _input_pin(source)
    destination = _private_output(output_directory)
    if resume.get("resume_checkpoint") is not None:
        resume["resume_checkpoint"] = _unlinked(Path(resume["resume_checkpoint"]))
    def verify():
        if _unlinked(Path(input_path)) != source or _input_pin(source) != pin:
            raise ResearchError("SOURCE_ACCOUNT_STREAM_INPUT_CHANGED")
    return _run_with_engine(source, destination, engine=stream,
        artifact_contract="chronos.v2_source_account_stream_artifacts.v1", verify_input=verify, **resume)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output-directory", type=Path, required=True)
    parser.add_argument("--resume-checkpoint", type=Path)
    parser.add_argument("--expected-checkpoint-sha256")
    parser.add_argument("--expected-prefix-sha256")
    args = parser.parse_args(argv)
    try:
        result = run(args.input, args.output_directory, resume_checkpoint=args.resume_checkpoint,
            expected_checkpoint_sha256=args.expected_checkpoint_sha256, expected_prefix_sha256=args.expected_prefix_sha256)
        print(json.dumps({"completed": True, "result_sha256": result["result_sha256"],
                          "frames": result["total_frame_count"], "full_v2_control_certified": False, "execution_authority": False}))
        return 0
    except (ResearchError, ValueError, TypeError, KeyError, OSError):
        print(json.dumps({"completed": False, "code": "SOURCE_ACCOUNT_STREAM_LOCAL_INPUT_OR_RESUME_REJECTED",
                          "partial_files_preserved": True, "production_connected": False, "execution_authority": False}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

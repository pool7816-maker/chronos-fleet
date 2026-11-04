"""Explicit offline W11 source-byte review to a NEW private JSON artifact."""
import argparse
import hashlib
from pathlib import Path, PurePosixPath
import sys

import core_candidate_review as core
from research_observations import ResearchError, encode, read_json

ROOT = Path(__file__).resolve().parent


def run(input_path, evidence_directory, output_path):
    paths = [Path(p) for p in (input_path, evidence_directory, output_path)]
    if not all(p.is_absolute() for p in paths):
        raise ResearchError("CORE_REVIEW_ABSOLUTE_PATHS_REQUIRED")
    source, directory, output = [p.resolve() for p in paths]
    if (not directory.is_dir() or source.stat().st_size > 1_000_000 or output.exists()
            or output.is_relative_to(ROOT) or not output.parent.is_dir()):
        raise ResearchError("CORE_REVIEW_NEW_PRIVATE_OUTPUT_REQUIRED")
    with source.open("rb") as stream:
        pack = read_json(stream.read(1_000_001))
    if len(encode(pack)) > 1_000_000:
        raise ResearchError("CORE_REVIEW_INPUT_SIZE")
    records = pack.get("evidence") if isinstance(pack, dict) else None
    if not isinstance(records, list) or len(records) > 50:
        raise ResearchError("CORE_REVIEW_EVIDENCE_LIMIT")
    blobs = {}; total = 0
    for record in records:
        name = record.get("file") if isinstance(record, dict) else None
        if (not isinstance(name, str) or not name or "\\" in name or ":" in name
                or PurePosixPath(name).is_absolute() or any(p in ("", ".", "..") for p in name.split("/"))):
            raise ResearchError("CORE_REVIEW_SOURCE_PATH")
        path = directory.joinpath(*name.split("/"))
        cursor = path
        while cursor != directory:
            if cursor.is_symlink() or cursor.is_junction():
                raise ResearchError("CORE_REVIEW_LINKED_SOURCE")
            cursor = cursor.parent
        path = path.resolve(strict=True)
        if not path.is_relative_to(directory) or not path.is_file() or not 0 < path.stat().st_size <= 8_000_000:
            raise ResearchError("CORE_REVIEW_SOURCE_PATH_OR_LIMIT")
        total += path.stat().st_size
        if total > 24_000_000:
            raise ResearchError("CORE_REVIEW_SOURCE_BYTES_LIMIT")
        if record.get("id") in blobs:
            raise ResearchError("CORE_REVIEW_DUPLICATE_EVIDENCE")
        with path.open("rb") as stream:
            blobs[record.get("id")] = stream.read(8_000_001)
    result = core.review(pack, blobs)
    raw = encode(result)+b"\n"
    with output.open("xb") as stream:
        stream.write(raw); stream.flush()
        import os
        os.fsync(stream.fileno())
    return {"completed":True,"output_sha256":hashlib.sha256(raw).hexdigest(),
            "review_sha256":result["sha256"],"approval_ready":False,"execution_authority":False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--evidence-directory", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        result = run(args.input,args.evidence_directory,args.output)
        print(encode(result).decode());return 0
    except (ResearchError,ValueError,TypeError,KeyError,OSError):
        # Source paths, file content and provider secrets never enter errors.
        print(encode({"completed":False,"code":"CORE_REVIEW_LOCAL_EVIDENCE_REJECTED",
                      "existing_files_preserved":True,"execution_authority":False}).decode());return 1


if __name__ == "__main__":
    sys.exit(main())

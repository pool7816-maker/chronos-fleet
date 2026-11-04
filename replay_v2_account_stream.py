"""Explicit offline JSONL research replay to a NEW private directory.

First line is a stream header; following lines are indexed bounded chunks.
Resume uses the exact externally retained checkpoint SHA and input-prefix SHA.
All old chunks/checkpoints and partial failures remain intact.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path

import v2_account_stream as stream
from research_observations import ResearchError, digest, encode, read_json

ROOT=Path(__file__).resolve().parent


def write_new(path,value):
    raw=encode(value)+b"\n"
    with path.open("xb") as output:
        output.write(raw); output.flush(); os.fsync(output.fileno())
    return {"file":path.name,"bytes":len(raw),"sha256":hashlib.sha256(raw).hexdigest()}


def line(source,maximum=stream.MAX_BYTES):
    raw=source.readline(maximum+2)
    if not raw: return None
    if len(raw)>maximum:
        raise ResearchError("ACCOUNT_STREAM_LINE_LIMIT")
    return read_json(raw)


def run(input_path,output_directory,*,resume_checkpoint=None,expected_checkpoint_sha256=None,expected_prefix_sha256=None):
    return _run_with_engine(input_path,output_directory,engine=stream,artifact_contract="chronos.v2_account_stream_artifacts.v1",
        resume_checkpoint=resume_checkpoint,expected_checkpoint_sha256=expected_checkpoint_sha256,expected_prefix_sha256=expected_prefix_sha256)


def _run_with_engine(input_path,output_directory,*,engine,artifact_contract,resume_checkpoint=None,expected_checkpoint_sha256=None,expected_prefix_sha256=None,verify_input=None):
    input_path=Path(input_path).resolve(strict=True)
    destination=Path(output_directory).resolve()
    if destination.is_relative_to(ROOT) or destination.exists() or not destination.parent.is_dir():
        raise ResearchError("ACCOUNT_STREAM_NEW_PRIVATE_DIRECTORY_REQUIRED")
    if resume_checkpoint is None and (expected_checkpoint_sha256 is not None or expected_prefix_sha256 is not None):
        raise ResearchError("ACCOUNT_STREAM_RESUME_BINDING_WITHOUT_CHECKPOINT")
    if resume_checkpoint is not None and (expected_checkpoint_sha256 is None or expected_prefix_sha256 is None):
        raise ResearchError("ACCOUNT_STREAM_EXACT_RESUME_BINDINGS_REQUIRED")
    checkpoint=None; files=[]; last=None
    destination.mkdir(mode=0o700,exist_ok=False)
    try:
        with input_path.open("rb") as source:
            header=line(source,engine.MAX_BYTES)
            if resume_checkpoint is not None:
                path=Path(resume_checkpoint).resolve(strict=True)
                if path.stat().st_size>engine.MAX_BYTES:
                    raise ResearchError("ACCOUNT_STREAM_CHECKPOINT_LIMIT")
                checkpoint=read_json(path.read_bytes())
                p=engine.validate_checkpoint(checkpoint,expected_checkpoint_sha256)
                if p["input_prefix_sha256"] != expected_prefix_sha256 or digest(header) != p["header_sha256"]:
                    raise ResearchError("ACCOUNT_STREAM_RESUME_PREFIX_OR_HEADER_CHANGED")
            else:
                checkpoint=engine.begin(header)
            files.append(write_new(destination/"header.json",header))
            resumed_from=checkpoint["sha256"] if resume_checkpoint is not None else None
            starting_count=checkpoint["payload"]["count"]
            while True:
                chunk=line(source,engine.MAX_BYTES)
                if chunk is None: break
                before=checkpoint["payload"]["count"]
                output=engine.advance(checkpoint,chunk,expected_checkpoint_sha256=checkpoint["sha256"])
                checkpoint=output["checkpoint"]; count=checkpoint["payload"]["count"]
                files.append(write_new(destination/f"rows-{before:08d}-{count:08d}.json",
                    {"start_index":before,"input_sha256":output["chunk_input_sha256"],"rows":output["rows"]}))
                name=f"checkpoint-{count:08d}.json"
                files.append(write_new(destination/name,checkpoint))
                last={"file":name,"sha256":checkpoint["sha256"],"input_prefix_sha256":checkpoint["payload"]["input_prefix_sha256"],"count":count}
            if verify_input is not None:verify_input()
            result=engine.finish(checkpoint,expected_checkpoint_sha256=checkpoint["sha256"])
            files.append(write_new(destination/"result.json",result))
            manifest={"contract":artifact_contract,"completed":True,"header_sha256":digest(header),
                      "resumed_from_checkpoint_sha256":resumed_from,"last_checkpoint":last,"result_sha256":result["sha256"],
                      "starting_frame_count":starting_count,"processed_frame_count":checkpoint["payload"]["count"]-starting_count,
                      "total_frame_count":checkpoint["payload"]["count"],
                      "files":files,"source_authenticity_certified":False,"production_connected":False,"execution_authority":False}
            write_new(destination/"manifest.json",manifest)
            return manifest
    except (ResearchError,ValueError,TypeError,KeyError,OSError) as exc:
        write_new(destination/"failure.json",{"completed":False,"last_complete_checkpoint":last,
            "code":str(exc) if isinstance(exc,ResearchError) else "LOCAL_INPUT_OR_OUTPUT_FAILURE",
            "partial_files_preserved":True,"execution_authority":False})
        raise


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input",type=Path,required=True)
    parser.add_argument("--output-directory",type=Path,required=True)
    parser.add_argument("--resume-checkpoint",type=Path)
    parser.add_argument("--expected-checkpoint-sha256")
    parser.add_argument("--expected-prefix-sha256")
    args=parser.parse_args(argv)
    try:
        if not args.input.is_absolute() or not args.output_directory.is_absolute():
            raise ResearchError("ACCOUNT_STREAM_ABSOLUTE_PATHS_REQUIRED")
        result=run(args.input,args.output_directory,resume_checkpoint=args.resume_checkpoint,
                   expected_checkpoint_sha256=args.expected_checkpoint_sha256,expected_prefix_sha256=args.expected_prefix_sha256)
        print(json.dumps({"completed":True,"result_sha256":result["result_sha256"],"execution_authority":False}));return 0
    except (ResearchError,ValueError,TypeError,KeyError,OSError) as exc:
        print(json.dumps({"completed":False,"code":str(exc) if isinstance(exc,ResearchError) else "LOCAL_INPUT_OR_OUTPUT_FAILURE",
                          "partial_files_preserved":True,"execution_authority":False}));return 1


if __name__=="__main__":
    raise SystemExit(main())

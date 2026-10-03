"""Explicit v1 runtime capsule plan/freeze/verify/audit. No collection or production adoption."""
import argparse
import json
from pathlib import Path
import tempfile

from annex_runtime_registry import manifest, create_temporary_bundle, verify_bundle, audit_bundle
from database import require_database_path
from research_observations import ResearchError


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="operation",required=True)
    sub.add_parser("plan")
    freeze=sub.add_parser("freeze")
    freeze.add_argument("--output",required=True)
    freeze.add_argument("--apply",action="store_true")
    verify=sub.add_parser("verify")
    verify.add_argument("--bundle",required=True)
    verify.add_argument("--manifest-sha",required=True)
    audit=sub.add_parser("audit")
    audit.add_argument("--bundle",required=True)
    audit.add_argument("--manifest-sha",required=True)
    audit.add_argument("--database")
    audit.add_argument("--pin-sequence",type=int,required=True)
    audit.add_argument("--pin-sha",required=True)
    audit.add_argument("--timeout-seconds",type=float,default=2)
    args=parser.parse_args(argv)
    try:
        if args.operation=="plan":
            pack,_=manifest()
            result={"status":"READ_ONLY_RUNTIME_PLAN","manifest":pack,"filesystem_writes":False,"db_writes":False}
        elif args.operation=="freeze":
            destination=Path(args.output).resolve()
            if (Path(tempfile.gettempdir()).resolve() not in destination.parents
                    or "chronos-fleet-db" in {p.casefold() for p in destination.parts}):
                raise ResearchError("ANNEX_RUNTIME_TEMP_ONLY")
            if args.apply:
                pack=create_temporary_bundle(destination)
            else:
                pack,_=manifest()
            result={"status":"TEMP_CAPSULE_CREATED" if args.apply else "DRY_RUN",
                    "manifest":pack,"filesystem_writes":args.apply,"db_writes":False}
        elif args.operation=="verify":
            pack=verify_bundle(args.bundle,args.manifest_sha)
            result={"status":"VERIFIED_CALLER_MANIFEST","manifest":pack,"filesystem_writes":False,"db_writes":False}
        else:
            result=audit_bundle(args.bundle,args.manifest_sha,args.database or require_database_path(),
                                {"sequence":args.pin_sequence,"sha256":args.pin_sha},timeout_seconds=args.timeout_seconds)
        print(json.dumps(result,ensure_ascii=False,indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({"status":"UNAVAILABLE","error":str(exc),"db_writes":False},ensure_ascii=False))
        return 1


if __name__=="__main__":
    raise SystemExit(main())

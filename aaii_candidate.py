"""Explicit AAII candidate preparation. No operating DB, schedule or source switch.

Default parses a pinned local source and prints a plan. --fetch additionally
requires --apply; output is private candidate evidence only, never production.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path

from collectors.aaii import AAIIError, MAX_BYTES, parse_candidate

ROOT = Path(__file__).resolve().parent
CONTRACT = "chronos.aaii_candidate_artifact.v1"


def _hash(raw):
    return hashlib.sha256(raw).hexdigest()


def _json(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")


def _write_new(path, raw):
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def pinned_source(path, expected_sha256):
    from recovery_kit import absolute
    path = absolute(path)
    if not path.is_file() or path.stat().st_nlink != 1 or not 0 < path.stat().st_size <= MAX_BYTES:
        raise AAIIError("SOURCE_SIZE_OR_LINK_INVALID")
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES or _hash(raw) != expected_sha256:
        raise AAIIError("SOURCE_SHA_MISMATCH")
    return raw


def store_candidate(raw, candidate, target, *, acquisition="LOCAL_CALLER_DECLARED", acl_check=None):
    """NEW private artifact. No writer identity, DB handle, canonical DDL or activation."""
    from recovery_kit import _new_target, _default_acl
    if acquisition not in ("LOCAL_CALLER_DECLARED", "FIXED_ORIGIN_HTTPS"):
        raise AAIIError("INVALID_ACQUISITION_METHOD")
    rebuilt = parse_candidate(raw, schema=candidate["schema"], scale=candidate["scale"],
                              retrieved_at=candidate["retrieved_at"], reported_year=candidate["reported_year"])
    if candidate != rebuilt:
        raise AAIIError("CANDIDATE_REPARSE_MISMATCH")
    target = _new_target(target, [], acl_check or _default_acl)
    raw_path = target / "source.bin"
    candidate_path = target / "candidate.json"
    _write_new(raw_path, raw)
    _write_new(candidate_path, _json(candidate))
    manifest = {"contract": CONTRACT, "raw_sha256": _hash(raw), "candidate_sha256": _hash(candidate_path.read_bytes()),
                "acquisition": acquisition, "authority": "CANDIDATE_ONLY", "canonical_write": False,
                "activated": False}
    _write_new(target / "manifest.json", _json(manifest))
    manifest_sha = _hash((target / "manifest.json").read_bytes())
    verify_artifact(target, expected_manifest_sha256=manifest_sha)
    return {"contract": CONTRACT, "manifest_sha256": manifest_sha, "candidate_only": True, "activated": False}


def verify_artifact(directory, *, expected_manifest_sha256):
    from recovery_kit import absolute
    directory = absolute(directory)
    # Pin every component; no paths from untrusted JSON are opened.
    for name, limit in (("source.bin", MAX_BYTES), ("candidate.json", 4*MAX_BYTES), ("manifest.json", 8192)):
        item = absolute(directory / name)
        if not item.is_file() or item.stat().st_nlink != 1 or not 0 < item.stat().st_size <= limit:
            raise AAIIError("ARTIFACT_COMPONENT_INVALID")
    manifest_raw = (directory / "manifest.json").read_bytes()
    if _hash(manifest_raw) != expected_manifest_sha256:
        raise AAIIError("MANIFEST_SHA_MISMATCH")
    manifest = json.loads(manifest_raw)
    expected_fields = {"contract", "raw_sha256", "candidate_sha256", "acquisition", "authority", "canonical_write", "activated"}
    if (not isinstance(manifest, dict) or set(manifest) != expected_fields or manifest["contract"] != CONTRACT
            or manifest["authority"] != "CANDIDATE_ONLY" or manifest["canonical_write"] is not False
            or manifest["activated"] is not False
            or manifest["acquisition"] not in ("LOCAL_CALLER_DECLARED", "FIXED_ORIGIN_HTTPS")):
        raise AAIIError("ARTIFACT_MANIFEST_INVALID")
    raw = pinned_source(directory / "source.bin", manifest["raw_sha256"])
    candidate_raw = (directory / "candidate.json").read_bytes()
    if _hash(candidate_raw) != manifest["candidate_sha256"]:
        raise AAIIError("CANDIDATE_SHA_MISMATCH")
    candidate = json.loads(candidate_raw)
    rebuilt = parse_candidate(raw, schema=candidate["schema"], scale=candidate["scale"],
                              retrieved_at=candidate["retrieved_at"], reported_year=candidate["reported_year"])
    if candidate != rebuilt:
        raise AAIIError("CANDIDATE_REPARSE_MISMATCH")
    return candidate


def compare_reference(manual, candidate):
    """Numeric reference only. Matching row dates are not source-period parity."""
    selected = candidate["selected"]
    difference = selected["value"] - manual["value"] if manual["usable"] else None
    return {"status": "REVIEW_REQUIRED", "parity_certified": False, "reason": "DATE_BASIS_UNCONFIRMED",
            "manual_recorded_date": manual["recorded_date"], "candidate_reported_date": selected["reported_date"],
            "reference_difference": difference}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--source-file", type=Path)
    source.add_argument("--fetch", action="store_true")
    parser.add_argument("--expected-source-sha256")
    parser.add_argument("--retrieved-at")
    parser.add_argument("--reported-year", type=int)
    parser.add_argument("--schema", choices=("HTML_REPORTED_V1", "CSV_EXPORT_V1", "NATIVE_XLS_REPORTED_V1"), default="HTML_REPORTED_V1")
    parser.add_argument("--scale", choices=("percent", "fraction"), default="percent")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.fetch and (not args.apply or args.schema != "HTML_REPORTED_V1" or args.scale != "percent"):
            raise AAIIError("EXPLICIT_HTML_FETCH_APPLY_REQUIRED")
        if args.fetch and args.reported_year is None:
            raise AAIIError("REPORTED_YEAR_REQUIRED")
        if args.apply:
            from recovery_kit import absolute
            allowed = absolute(ROOT / "logs" / "indicator_sources" / "AAII_CANDIDATE")
            target = absolute(args.output) if args.output else None
            if target is None or not target.is_relative_to(allowed) or target == allowed or target.exists():
                raise AAIIError("NEW_IGNORED_CANDIDATE_TARGET_REQUIRED")
        if args.fetch:
            from collectors.aaii_transport import fetch_public_html
            raw, retrieved_at = fetch_public_html()
        else:
            raw = pinned_source(args.source_file, args.expected_source_sha256)
            retrieved_at = args.retrieved_at
        candidate = parse_candidate(raw, schema=args.schema, scale=args.scale, retrieved_at=retrieved_at,
                                    reported_year=args.reported_year)
        result = {"candidate_only": True, "activated": False, "network_executed": bool(args.fetch),
                  "reported_date": candidate["selected"]["reported_date"], "value": candidate["selected"]["value"],
                  "unknown_reasons": candidate["selected"]["unknown_reasons"]}
        if args.apply:
            target.parent.mkdir(parents=True, exist_ok=True)
            result["artifact"] = store_candidate(raw, candidate, target,
                acquisition="FIXED_ORIGIN_HTTPS" if args.fetch else "LOCAL_CALLER_DECLARED")
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except Exception as exc:
        code = str(exc) if isinstance(exc, AAIIError) else "CANDIDATE_PREPARATION_FAILED"
        print(json.dumps({"ok": False, "reason": code, "activated": False}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

"""Inspect tracked text statically; write metadata into a NEW explicit directory.

No inspected import/exec, app load, DB, private settings, capsule-member reads,
old-worktree traversal, cleanup, installation, configuration change, or network.
Optional --manifest accepts a frozen manifest and its independently selected
exact file SHA256. It reads that JSON only, never the listed members.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

from legacy_dependency_review import (DEFAULT_TARGETS, DependencyReviewError, MAX_FILES, MAX_FILE_BYTES,
                                      MAX_MANIFEST_BYTES, MAX_TOTAL_BYTES, SOURCE_SUFFIXES, digest,
                                      relative_source, review_sources)

MAX_GIT_BYTES = 1_000_000
MAX_REPORT_BYTES = 20_000_000


def _plain(path, *, directory=False):
    path = Path(path)
    if not path.is_absolute() or str(path).startswith("\\\\"):
        raise DependencyReviewError("ABSOLUTE_LOCAL_PATH_REQUIRED")
    for item in (path, *path.parents):
        if item.is_symlink() or (hasattr(item, "is_junction") and item.is_junction()):
            raise DependencyReviewError("LINKED_PATH")
    if directory and not path.is_dir():
        raise DependencyReviewError("SOURCE_DIRECTORY")
    if path.is_file() and path.stat().st_nlink != 1:
        raise DependencyReviewError("HARD_LINKED_FILE")
    return path.resolve()


def _git(root, args):
    # A temporary stream bounds in-memory capture; timeout bounds the process.
    # No shell, optional index locks, hooks, fetch, or fsmonitor invocation.
    with tempfile.TemporaryFile() as output:
        try:
            result = subprocess.run(["git", "--no-optional-locks", "-c", "core.fsmonitor=false",
                                     "-c", f"safe.directory={root.as_posix()}", "-C", str(root), *args],
                                    stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.DEVNULL,
                                    timeout=10, check=False)
        except (OSError, subprocess.TimeoutExpired):
            raise DependencyReviewError("GIT_READ_FAILED") from None
        output.seek(0)
        raw = output.read(MAX_GIT_BYTES + 1)
    if result.returncode or len(raw) > MAX_GIT_BYTES:
        raise DependencyReviewError("GIT_READ_FAILED_OR_SIZE")
    return raw


def _read(path, limit):
    path = _plain(path)
    if not path.is_file() or path.stat().st_size > limit:
        raise DependencyReviewError("FILE_MISSING_OR_SIZE")
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise DependencyReviewError("FILE_SIZE")
    return raw


def tracked_sources(root):
    root = _plain(root, directory=True)
    if _git(root, ["rev-parse", "--show-toplevel"]).strip().decode("utf-8").replace("\\", "/").casefold() != root.as_posix().casefold():
        raise DependencyReviewError("EXACT_GIT_ROOT_REQUIRED")
    head = _git(root, ["rev-parse", "HEAD"]).strip().decode("ascii")
    listing = _git(root, ["ls-files", "-z", "--cached"])
    names = sorted(set(os.fsdecode(value) for value in listing.split(b"\0") if value))
    if len(names) > MAX_FILES:
        raise DependencyReviewError("TRACKED_FILE_COUNT")
    sources, excluded, total = {}, [], 0
    for name in names:
        if Path(name).suffix.lower() not in SOURCE_SUFFIXES:
            excluded.append(name)
            continue
        try:
            relative_source(name)
        except DependencyReviewError:
            excluded.append(name)
            continue
        path = _plain(root / name)
        if not path.is_relative_to(root):
            raise DependencyReviewError("SOURCE_ESCAPES_ROOT")
        raw = _read(path, MAX_FILE_BYTES)
        total += len(raw)
        if total > MAX_TOTAL_BYTES:
            raise DependencyReviewError("SOURCE_TOTAL_BYTES")
        sources[name] = raw
    return sources, {"git_head": head, "tracked_path_list_sha256": hashlib.sha256(listing).hexdigest(),
                     "tracked_files": len(names), "excluded_files": len(excluded),
                     "excluded_path_list_sha256": digest(excluded)}


def run(root, output_dir, *, targets=DEFAULT_TARGETS, manifest_selections=()):
    root = _plain(root, directory=True)
    output_dir = _plain(output_dir)
    if (output_dir.exists() or not output_dir.parent.is_dir() or output_dir == root
            or output_dir.is_relative_to(root) or root.is_relative_to(output_dir)):
        raise DependencyReviewError("NEW_EXTERNAL_OUTPUT_DIRECTORY_REQUIRED")
    sources, selection = tracked_sources(root)
    manifests = []
    for path, expected_sha in manifest_selections:
        if Path(path).suffix.casefold() != ".json":
            raise DependencyReviewError("FROZEN_MANIFEST_JSON_REQUIRED")
        manifests.append((_read(Path(path), MAX_MANIFEST_BYTES), expected_sha))
    report = review_sources(sources, targets=targets, selected_manifests=manifests)
    # Re-read exact selected bytes/HEAD/index list. Concurrent edits cannot leave
    # a seemingly stable inventory. No mtime cache or modified-source fallback.
    after, selection_after = tracked_sources(root)
    if sources != after or selection != selection_after:
        raise DependencyReviewError("SOURCE_CHANGED_DURING_REVIEW")
    tool_files = {}
    for name in ("legacy_dependency_review.py", "inspect_legacy_dependencies.py"):
        tool_files[name] = hashlib.sha256(_read(Path(__file__).resolve().parent / name, MAX_FILE_BYTES)).hexdigest()
    report["capture"] = {"captured_at": datetime.now(timezone.utc).isoformat(), **selection,
                         "stable_selected_source": True, "tool_files_sha256": tool_files,
                         "untracked_files_selected": False, "private_settings_opened": False,
                         "private_capsule_members_opened": False, "old_worktrees_traversed": False}
    raw = (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    if len(raw) > MAX_REPORT_BYTES:
        raise DependencyReviewError("REPORT_SIZE")
    output_dir.mkdir(exist_ok=False)
    with (output_dir / "dependency_review.json").open("xb") as stream:
        stream.write(raw)
    summary = {"contract": report["contract"], "source_sha256": report["source_sha256"],
               "git_head": selection["git_head"], "source_files": report["source_files"],
               "findings": len(report["findings"]), "targets": len(report["targets"]),
               "immediate_deletion_certifications": 0, "report_sha256": hashlib.sha256(raw).hexdigest()}
    with (output_dir / "summary.json").open("x", encoding="utf-8") as stream:
        json.dump(summary, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--target", action="append", help="Selected repo-relative source file; defaults to W13 inventory targets")
    parser.add_argument("--manifest", nargs=2, action="append", default=[], metavar=("JSON_PATH", "FILE_SHA256"))
    args = parser.parse_args(argv)
    try:
        result = run(args.source_root, args.output_dir, targets=args.target or DEFAULT_TARGETS,
                     manifest_selections=args.manifest)
    except (DependencyReviewError, OSError, UnicodeError, ValueError) as exc:
        code = str(exc) if isinstance(exc, DependencyReviewError) else "REVIEW_READ_FAILED"
        print(json.dumps({"status": "BLOCKED", "reason": code, "immediate_deletion_certifications": 0}))
        return 2
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Explicit durable local generation capsule storage. No registry adoption, DB or network."""
from pathlib import Path
from annex_generation_runtime import verify_bundle
from research_observations import ResearchError
import tempfile

ROOT = Path(__file__).resolve().parent / "logs" / "annex_generation_archives"


def archive_generation(generation,expected_sha, *, apply=False):
    """Trusted external manifest required. Store exclusively by content address."""
    import annex_generation_runtime as registry
    pack, _ = registry.manifest(generation)
    if pack["sha256"] != expected_sha:
        raise ResearchError("ARCHIVE_MANIFEST_CHANGED")
    for parent in (ROOT.parent,ROOT):
        if parent.exists() and (parent.is_symlink() or parent.is_junction()):
            raise ResearchError("ARCHIVE_REDIRECTED_PATH")
    target = ROOT / expected_sha
    if not apply:
        return {"status": "DRY_RUN", "manifest_sha256": expected_sha,
                "target": str(target), "filesystem_writes": False, "db_writes": False}
    if target.exists():
        verify_bundle(target, expected_sha)
        return {"status": "VERIFIED_EXISTING_ARCHIVE", "manifest_sha256": expected_sha,
                "target": str(target), "filesystem_writes": False, "db_writes": False}
    import os
    ROOT.mkdir(parents=True, exist_ok=True)
    # Fresh staging sibling; verified before an atomic rename. Never replace/delete.
    staging = Path(tempfile.mkdtemp(prefix="pending_", dir=ROOT))
    pack, code = registry.manifest(generation)
    if pack["sha256"] != expected_sha:
        raise ResearchError("ARCHIVE_MANIFEST_CHANGED")
    for name, data in code.items():
        path = staging / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(data)
    from research_observations import encode
    with (staging / "manifest.json").open("xb") as stream:
        stream.write(encode(pack))
    verify_bundle(staging, expected_sha)
    os.rename(staging, target)
    verify_bundle(target, expected_sha)
    return {"status": "VERIFIED_LOCAL_ARCHIVE", "manifest_sha256": expected_sha,
            "target": str(target), "filesystem_writes": True, "db_writes": False}


def adopt_local_archive(source, expected_sha):
    """Copy an already verified frozen version to this checkout's private store."""
    import os
    original=Path(source).resolve(strict=True)
    pack=verify_bundle(original,expected_sha)
    for parent in (ROOT.parent,ROOT):
        if parent.exists() and (parent.is_symlink() or parent.is_junction()):
            raise ResearchError("ARCHIVE_REDIRECTED_PATH")
    target=ROOT/expected_sha
    if target.exists():
        verify_bundle(target,expected_sha)
        return {"status":"VERIFIED_EXISTING_ARCHIVE","target":str(target),"filesystem_writes":False}
    ROOT.mkdir(parents=True,exist_ok=True)
    staging=Path(tempfile.mkdtemp(prefix="pending_",dir=ROOT))
    for name in (*pack["payload"]["files"],"manifest.json"):
        path=staging/name
        path.parent.mkdir(parents=True,exist_ok=True)
        with path.open("xb") as stream:stream.write((original/name).read_bytes())
    verify_bundle(staging,expected_sha)
    os.rename(staging,target)
    verify_bundle(target,expected_sha)
    return {"status":"VERIFIED_ADOPTED_LOCAL_ARCHIVE","target":str(target),"filesystem_writes":True,
            "manifest_sha256":expected_sha,"db_writes":False}

"""Caching syntax cannot hide source, dependency or capsule changes."""
import os

import pytest

import annex_generation_runtime as generation_runtime
import annex_runtime_registry as v1_runtime
from source_imports import local_imports
from research_observations import ResearchError
from tests.test_annex_generation_history import generation


def test_relative_package_imports_and_immutable_result():
    assert local_imports(b"import alpha, beta\nfrom .leaf import x\nfrom .. import parent\n", "pkg.child") == (
        "alpha", "beta", "pkg.child.leaf", "pkg.child.leaf.x", "pkg", "pkg.parent")
    with pytest.raises(ValueError, match="RELATIVE_IMPORT"):
        local_imports(b"from ...bad import x\n", "pkg")


@pytest.mark.parametrize("runtime", [v1_runtime, generation_runtime])
def test_same_mtime_and_size_source_change_rebuilds_dependency_graph(tmp_path, monkeypatch, runtime):
    monkeypatch.setattr(runtime, "SEEDS", ("entry",))
    entry = tmp_path / "entry.py"
    entry.write_bytes(b"import first\n")
    (tmp_path / "first.py").write_bytes(b"VALUE=1\n")
    (tmp_path / "other.py").write_bytes(b"VALUE=2\n")
    before = runtime.source_closure(tmp_path)
    stamp = entry.stat()
    entry.write_bytes(b"import other\n")
    os.utime(entry, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    after = runtime.source_closure(tmp_path)
    assert set(before) == {"entry.py", "first.py"}
    assert set(after) == {"entry.py", "other.py"}
    assert before["entry.py"] != after["entry.py"]


@pytest.mark.parametrize("runtime", [v1_runtime, generation_runtime])
def test_cached_imports_still_read_dependency_bytes_and_added_modules(tmp_path, monkeypatch, runtime):
    monkeypatch.setattr(runtime, "SEEDS", ("entry",))
    (tmp_path / "entry.py").write_bytes(b"import dependency\n")
    assert set(runtime.source_closure(tmp_path)) == {"entry.py"}
    dependency = tmp_path / "dependency.py"
    dependency.write_bytes(b"VALUE=1\n")
    first = runtime.source_closure(tmp_path)
    dependency.write_bytes(b"VALUE=2\n")
    second = runtime.source_closure(tmp_path)
    assert first["dependency.py"] != second["dependency.py"]


def test_cached_parse_does_not_skip_archive_tamper_check(tmp_path, generation):
    pack = generation_runtime.create_temporary_bundle(tmp_path / "capsule", generation)
    generation_runtime.verify_bundle(tmp_path / "capsule", pack["sha256"])
    path = tmp_path / "capsule" / "config.py"
    before = path.stat()
    data = path.read_bytes()
    path.write_bytes(data.replace(b"#", b"!", 1))
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    with pytest.raises(ResearchError, match="CODE_CHANGED"):
        generation_runtime.verify_bundle(tmp_path / "capsule", pack["sha256"])

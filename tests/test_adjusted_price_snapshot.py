"""Synthetic price files only; no market downloads or operational DB writes."""
import ast
import json
from pathlib import Path

import pandas as pd
import pytest

from analyzers import adjusted_price_snapshot as cache


@pytest.fixture
def prices(tmp_path, monkeypatch):
    monkeypatch.setattr(cache, "SNAPSHOT_PATH", tmp_path / "cache" / "prices.json")
    monkeypatch.delenv("CHRONOS_FORCE_READ_ONLY", raising=False)
    frame = pd.DataFrame({"WMT": [10., 11., 12.], "QQQ": [20., None, 21.]},
                         index=pd.to_datetime(["2025-01-02","2025-01-03","2025-01-06"]))
    frame.attrs.update(provider="YAHOO_FINANCE_YFINANCE", auto_adjust=True,
                       requested_start="2025-01-01", fetched_at="2025-01-07T00:00:00+00:00")
    return frame


def test_roundtrip_preserves_nulls_and_original_fetch_time(prices):
    checksum = cache.save_snapshot(prices, "2025-01-01")
    loaded, source, sha = cache.load_snapshot()
    assert len(checksum) == len(sha) == 64
    pd.testing.assert_frame_equal(loaded, prices.sort_index(axis=1))
    assert source["fetched_at"] == prices.attrs["fetched_at"]
    assert source["available_start"] == "2025-01-02"
    assert source["rows"] == 3
    assert not list(cache.SNAPSHOT_PATH.parent.glob("*.tmp"))


def test_no_provenance_or_mismatched_start_rejected(prices):
    with pytest.raises(cache.PriceSnapshotError):
        cache.save_snapshot(prices, "2024-01-01")
    prices.attrs.clear()
    with pytest.raises(cache.PriceSnapshotError):
        cache.save_snapshot(prices, "2025-01-01")
    assert not cache.SNAPSHOT_PATH.exists()


def test_readonly_prevents_creation_and_overwrite(prices, monkeypatch):
    cache.save_snapshot(prices, "2025-01-01")
    before = cache.SNAPSHOT_PATH.read_bytes()
    monkeypatch.setenv("CHRONOS_FORCE_READ_ONLY", "1")
    with pytest.raises(cache.PriceSnapshotError, match="READ_ONLY"):
        cache.save_snapshot(prices * 2, "2025-01-01")
    assert cache.SNAPSHOT_PATH.read_bytes() == before
    assert cache.load_snapshot()[1]["auto_adjust"]


def test_atomic_failure_preserves_previous_snapshot(prices, monkeypatch):
    cache.save_snapshot(prices, "2025-01-01")
    before = cache.SNAPSHOT_PATH.read_bytes()
    def fail(*args):
        raise OSError("private/path")
    monkeypatch.setattr(cache.os, "replace", fail)
    with pytest.raises(cache.PriceSnapshotError, match="SAVE_FAILED"):
        cache.save_snapshot(prices, "2025-01-01")
    assert cache.SNAPSHOT_PATH.read_bytes() == before
    assert not list(cache.SNAPSHOT_PATH.parent.glob("*.tmp"))


def test_tampering_and_missing_file_do_not_trigger_download(prices):
    with pytest.raises(cache.PriceSnapshotError, match="NOT_SAVED"):
        cache.load_snapshot()
    cache.save_snapshot(prices, "2025-01-01")
    obj = json.loads(cache.SNAPSHOT_PATH.read_bytes())
    obj["payload"]["values"][0][0] = 999
    cache.SNAPSHOT_PATH.write_text(json.dumps(obj), encoding="utf-8")
    with pytest.raises(cache.PriceSnapshotError, match="HASH_MISMATCH"):
        cache.load_snapshot()


@pytest.mark.parametrize("value", [-1., 0., float("inf")])
def test_invalid_prices_rejected(prices, value):
    prices.iloc[0, 0] = value
    with pytest.raises(cache.PriceSnapshotError):
        cache.save_snapshot(prices, "2025-01-01")


@pytest.mark.parametrize("field,value", [("fetched_at","2999-01-01T00:00:00+00:00"),
    ("fetched_at","2025-01-01T00:00:00"), ("auto_adjust",False)])
def test_invalid_provenance_rejected(prices, field, value):
    prices.attrs[field] = value
    with pytest.raises(cache.PriceSnapshotError):
        cache.save_snapshot(prices, "2025-01-01")


def test_size_limit_and_links_rejected(prices, monkeypatch):
    monkeypatch.setattr(cache, "MAX_CELLS", 1)
    with pytest.raises(cache.PriceSnapshotError, match="SIZE_LIMIT"):
        cache.save_snapshot(prices, "2025-01-01")
    monkeypatch.setattr(cache, "MAX_CELLS", 500_000)
    monkeypatch.setattr(Path, "is_symlink", lambda p: p.name == "cache")
    with pytest.raises(cache.PriceSnapshotError, match="LINK_NOT_ALLOWED"):
        cache.save_snapshot(prices, "2025-01-01")


def test_duplicate_dates_rejected(prices):
    prices.index = pd.to_datetime(["2025-01-02"] * 3)
    with pytest.raises(cache.PriceSnapshotError, match="SHAPE"):
        cache.save_snapshot(prices, "2025-01-01")


def test_ui_save_is_only_below_explicit_download_button():
    source = (Path(__file__).resolve().parents[1] / "pages/05_performance.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "save_snapshot"]
    assert len(calls) == 1
    node = calls[0]
    while node in parents:
        node = parents[node]
        if isinstance(node, ast.If) and "long_perf_download" in ast.unparse(node.test):
            break
    else:
        pytest.fail("price saving must stay below the explicit download button")
    assert "fetched_at=datetime.now(timezone.utc)" in source

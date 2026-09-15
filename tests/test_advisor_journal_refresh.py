"""Synthetic files only: default journal selection must not read excluded bodies."""
import os
from pathlib import Path

import pytest

from advisor.native_context import _journal_context
from analyzers import market_review_reader as reader


def put(root, relative, text="전략 결론"):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def sources(tmp_path, monkeypatch):
    monkeypatch.setattr(reader, "MARKET_REVIEW_ROOT", str(tmp_path))
    monkeypatch.setattr(reader, "is_available", lambda: True)
    return tmp_path


@pytest.mark.parametrize("profile", ["execution", "balanced", "deep"])
def test_default_only_latest_three_bodies_no_daily_broadcast_or_history(sources, monkeypatch, profile):
    for month in (8, 9):
        folder = f"2026/2026.{month:02d}"
        put(sources, f"{folder}/2026년_{month}월_1주차.md")
        put(sources, f"{folder}/2026년_{month}월_월간리뷰.md")
        put(sources, f"{folder}/1 주차/2026년_{month}월_1일.md", "DAILY")
    put(sources, "2026/2026년_2분기_분기리뷰.md")
    put(sources, "2026/2026년_3분기_분기리뷰.md")
    broadcast = put(sources, "2026/2026.09/2026년_9월_1주차-방송 요약.md", "BROADCAST")
    os.utime(broadcast, (2_000_000_000, 2_000_000_000))
    put(sources, "2026/2026.09/2026년_9월_2주차-방송 요약.md", "BROADCAST ONLY")
    calls = []
    original = reader._read_any
    def spy(path):
        calls.append(str(path))
        return original(path)
    monkeypatch.setattr(reader, "_read_any", spy)
    _, selected, blocks, _ = _journal_context(profile)
    assert len(calls) == len(selected) == len(blocks) == 3
    assert {s["kind"] for s in selected} == {"주간", "월간", "분기"}
    assert not any("방송" in p or "2026.08" in p or "일.md" in p or "2분기" in p for p in calls)


def test_month_rollover_and_in_place_updates_without_reload(sources):
    for year, month in ((2026, 9), (2026, 10), (2026, 11), (2027, 1)):
        folder = f"{year}/{year}.{month:02d}"
        weekly = put(sources, f"{folder}/{year}년_{month}월_1주차.md", f"CURRENT {year}-{month}")
        put(sources, f"{folder}/{year}년_{month}월_월간리뷰.md")
        _, selected, blocks, _ = _journal_context()
        assert reader.list_recent_weeklies(1) == [(year, month, 1)]
        assert reader.list_recent_monthlies(1) == [(year, month)]
        assert any(f"CURRENT {year}-{month}" in b["text"] for b in blocks)
        old_hash = next(s["sha256"] for s in selected if s["kind"] == "주간")
        weekly.write_text("UPDATED SAME FILE", encoding="utf-8")
        _, updated, blocks, _ = _journal_context()
        assert next(s["sha256"] for s in updated if s["kind"] == "주간") != old_hash
        assert any("UPDATED SAME FILE" in b["text"] for b in blocks)


@pytest.mark.parametrize("folder", ["", "2026/"])
def test_quarter_only_and_latest_revision_across_folders(sources, folder):
    old = put(sources, f"{folder}2026년_3분기_분기리뷰.md", "OLD")
    os.utime(old, (100, 100))
    assert reader.list_recent_quarterlies(1) == [(2026, 3)]
    new = put(sources, "2026/2026.09/2026년_3분기_분기리뷰.md", "NEW")
    assert Path(reader.find_quarterly_review(2026, 3)["path"]) == new


def test_explicit_daily_and_history_still_available(sources):
    from datetime import date
    put(sources, "2026/2026.09/1 주차/2026년_9월_1일.md", "DAILY")
    assert reader.find_daily_review(date(2026, 9, 1))["content"] == "DAILY"
    for month in (8, 9):
        put(sources, f"2026/2026.{month:02d}/2026년_{month}월_1주차.md")
    assert reader.list_recent_weeklies(2) == [(2026, 9, 1), (2026, 8, 1)]

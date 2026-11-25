from pathlib import PureWindowsPath

import pytest

import installation_paths


def test_grouped_installation_resolves_bound_paths_without_legacy_fallback(monkeypatch):
    original = "D:/chronos-data/credentials/bound.json"
    monkeypatch.setattr(installation_paths, "_GROUPED", False)
    assert PureWindowsPath(installation_paths.relocated_path(original)) == PureWindowsPath(original)

    monkeypatch.setattr(installation_paths, "_GROUPED", True)
    assert PureWindowsPath(installation_paths.relocated_path(original)) == PureWindowsPath(
        "D:/chronos-system/chronos-data/credentials/bound.json"
    )
    assert PureWindowsPath(installation_paths.relocated_path("D:/chronos-cal/input.txt")) == PureWindowsPath(
        "D:/chronos-cal/input.txt"
    )
    with pytest.raises(ValueError, match="CHRONOS_RELOCATION_PATH"):
        installation_paths.relocated_path("D:/chronos-data/../temporary/input.json")

    actual = installation_paths.relocated_research_path("G:/내 드라이브/시장 상황 분석")
    assert PureWindowsPath(actual) == PureWindowsPath("G:/내 드라이브/Chronos-Cloud/시장 상황 분석")

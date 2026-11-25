"""Paths for this host's two Chronos layouts, with no discovery or fallback."""

from pathlib import Path, PureWindowsPath


_LEGACY_PARENT = PureWindowsPath("D:/")
_SYSTEM_ROOT = _LEGACY_PARENT / "chronos-system"
_INSTALLATION_NAMES = ("chronos-fleet-worktrees", "chronos-fleet", "chronos-data", "chronos-advisor")
_MODULE_ROOT = PureWindowsPath(Path(__file__).resolve().parent)
_GROUPED = _MODULE_ROOT == _SYSTEM_ROOT / "chronos-fleet" or (
    len(_MODULE_ROOT.parents) > 1 and _MODULE_ROOT.parents[1] == _SYSTEM_ROOT
    and _MODULE_ROOT.parent.name == "chronos-fleet-worktrees"
)

FLEET_ROOT = Path(str((_SYSTEM_ROOT if _GROUPED else _LEGACY_PARENT) / "chronos-fleet"))
DATA_ROOT = Path(str((_SYSTEM_ROOT if _GROUPED else _LEGACY_PARENT) / "chronos-data"))


def relocated_path(value) -> Path:
    """Use the new location of an existing path recorded in protected metadata."""
    if _GROUPED:
        path = PureWindowsPath(value)
        for name in _INSTALLATION_NAMES:
            original = _LEGACY_PARENT / name
            if path.is_relative_to(original):
                relative = path.relative_to(original)
                if ".." in relative.parts:
                    raise ValueError("CHRONOS_RELOCATION_PATH")
                return Path(str(_SYSTEM_ROOT / name / relative))
    return Path(value)


def relocated_research_path(value) -> Path:
    path = PureWindowsPath(value)
    if (_GROUPED and path.drive.upper() in {"G:", "H:", "I:"}
            and path == PureWindowsPath(path.anchor) / "내 드라이브" / "시장 상황 분석"):
        return Path(str(path.parent / "Chronos-Cloud" / path.name))
    return Path(value)

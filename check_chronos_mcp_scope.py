"""사용자 전역과 Chronos 전용 프로젝트의 MCP 격리를 점검한다."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import tomllib
from chronos_mcp.catalog import TOOL_NAMES

EXPECTED_TOOLS = set(TOOL_NAMES)


def _toml(path: Path) -> dict:
    return tomllib.loads(path.read_text(encoding="utf-8"))


def check_scope(project_dir: Path, user_config: Path) -> dict:
    project_config = project_dir / ".codex" / "config.toml"
    agents = project_dir / "AGENTS.md"
    readme = project_dir / "README.md"
    if not project_config.is_file():
        raise RuntimeError(f"project config not found: {project_config}")
    if not agents.is_file():
        raise RuntimeError(f"project AGENTS.md not found: {agents}")
    if not readme.is_file():
        raise RuntimeError(f"project README.md not found: {readme}")

    user_servers = ((_toml(user_config) if user_config.is_file() else {}).get("mcp_servers") or {})
    project_servers = (_toml(project_config).get("mcp_servers") or {})
    chronos = dict(project_servers.get("chronos") or {})
    enabled_tools = set(chronos.get("enabled_tools") or [])
    instructions = agents.read_text(encoding="utf-8")
    readme_text = readme.read_text(encoding="utf-8")
    environment = dict(chronos.get("env") or {})
    source_root = Path(__file__).resolve().parent
    expected_instructions = (source_root / "config/chronos-advisor/AGENTS.md").read_text(encoding="utf-8")
    installed_root = Path(chronos.get("cwd") or source_root)
    from host_config import load
    installation = load(installed_root)
    if installation:
        from setup_chronos import render_advisor
        expected_instructions = render_advisor(installed_root, installation)["AGENTS.md"].decode("utf-8")
    boundary_paths = ((str(project_dir), str(installed_root), "Google Drive 전체") if installation else
                      (r"D:\chronos-advisor", r"D:\chronos-fleet", r"D:\chronos-fleet-worktrees", "Google Drive 전체"))

    checks = {
        "global_chronos_absent": "chronos" not in user_servers,
        "project_chronos_enabled": chronos.get("enabled") is True,
        "project_chronos_required": chronos.get("required") is True,
        "tools_exact": enabled_tools == EXPECTED_TOOLS,
        "research_root_explicit": bool(environment.get("CHRONOS_RESEARCH_ROOT") or
                                        (installation or {}).get("research_root")),
        "instructions_match_source": instructions.replace("\r\n", "\n") == expected_instructions.replace("\r\n", "\n"),
        "dedicated_scope_mode": (
            environment.get("CHRONOS_SCOPE_MODE") == "dedicated_project"
        ),
        "model_client_managed": not any(
            key in _toml(project_config) for key in ("model", "model_reasoning_effort")
        ),
        "activation_contract": (
            "접두어 없이" in instructions and "크로노스 제외" in instructions
        ),
        "context_first_contract": (
            "chronos_get_advisor_context" in instructions
            and "가장 먼저" in instructions
        ),
        "source_boundary_contract": all(
            name in readme_text for name in boundary_paths
        ),
    }
    return {
        "ok": all(checks.values()),
        "user_config": str(user_config),
        "project_dir": str(project_dir),
        "checks": checks,
        "global_servers": sorted(user_servers),
        "project_servers": sorted(project_servers),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--project-dir",
        type=Path,
        default=Path(r"D:\chronos-advisor"),
    )
    parser.add_argument(
        "--user-config",
        type=Path,
        default=Path.home() / ".codex" / "config.toml",
    )
    args = parser.parse_args()
    result = check_scope(args.project_dir, args.user_config)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if not result["ok"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

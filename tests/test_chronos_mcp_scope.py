from pathlib import Path
import tomllib
import pytest

from check_chronos_mcp_scope import EXPECTED_TOOLS, check_scope


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def uninstalled_template_profile(monkeypatch):
    # The bundled TOML's example cwd names the user's real main PC checkout.
    # Isolate uninstalled-template metadata tests from that live profile.
    # test_installation.py covers installed profiles in temporary storage.
    def absent_example_profile(root):
        assert root == Path(r"D:\chronos-fleet")
        return None
    monkeypatch.setattr("host_config.load", absent_example_profile)


def test_bundled_advisor_project_config_is_exact_and_explicit(tmp_path):
    source = ROOT / "config" / "chronos-advisor"
    project = tmp_path / "chronos-advisor"
    (project / ".codex").mkdir(parents=True)
    (project / ".codex" / "config.toml").write_text(
        (source / ".codex" / "config.toml").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (project / "AGENTS.md").write_text(
        (source / "AGENTS.md").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (project / "README.md").write_text(
        (source / "README.md").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    user_config = tmp_path / "user-config.toml"
    user_config.write_text(
        '[mcp_servers.node_repl]\ncommand = "node"\n',
        encoding="utf-8",
    )

    result = check_scope(project, user_config)

    assert result["ok"] is True
    assert all(result["checks"].values())
    assert result["checks"]["model_client_managed"]
    config = tomllib.loads((project / ".codex/config.toml").read_text("utf-8"))
    assert "model" not in config and "model_reasoning_effort" not in config
    assert set(EXPECTED_TOOLS) == set(
        tomllib.loads(
            (project / ".codex" / "config.toml").read_text(encoding="utf-8")
        )["mcp_servers"]["chronos"]["enabled_tools"]
    )
    assert "chronos_get_advisor_context" in (
        project / "AGENTS.md"
    ).read_text(encoding="utf-8")

    # A stale installed pin is migration drift, never an access/capability claim.
    config_path = project / ".codex/config.toml"
    config_path.write_text('model = "old-model"\n' + config_path.read_text("utf-8"), encoding="utf-8")
    stale = check_scope(project, user_config)
    assert not stale["ok"] and not stale["checks"]["model_client_managed"]


def test_scope_check_rejects_global_chronos(tmp_path):
    source = ROOT / "config" / "chronos-advisor"
    project = tmp_path / "chronos-advisor"
    (project / ".codex").mkdir(parents=True)
    (project / ".codex" / "config.toml").write_text(
        (source / ".codex" / "config.toml").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (project / "AGENTS.md").write_text(
        (source / "AGENTS.md").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (project / "README.md").write_text(
        (source / "README.md").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    user_config = tmp_path / "user-config.toml"
    user_config.write_text(
        '[mcp_servers.chronos]\ncommand = "python"\n',
        encoding="utf-8",
    )

    result = check_scope(project, user_config)

    assert result["ok"] is False
    assert result["checks"]["global_chronos_absent"] is False

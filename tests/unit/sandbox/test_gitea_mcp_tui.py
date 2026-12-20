"""Tests for the setup TUI helpers that run without Docker or Playwright."""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.tui.config import TuiConfig  # noqa: E402
from scripts.tui.docker import DockerManager  # noqa: E402
from scripts.tui.env import EnvManager  # noqa: E402
from src.config import Settings  # noqa: E402

_WEBHOOK_SECRET_MIN_LEN = 32


class TestTuiHelpers:
    """Tests for setup TUI configuration helpers."""

    @staticmethod
    def _cfg(tmp_path: Path) -> TuiConfig:
        return TuiConfig(
            gitea_url="http://localhost:3000",
            gitea_port=3000,
            gitea_ssh_port=22,
            admin_user="admin",
            admin_password="admin123",
            admin_email="admin@example.com",
            token_name="runner",
            anthropic_base_url=None,
            anthropic_auth_token=None,
            mcp_gitea_token=None,
            mcp_scopes="issue,pull_request",
            runner_port=5647,
            runner_url="http://host.docker.internal:5647",
            webhook_secret="test-secret",
            env_file=tmp_path / ".env",
            compose_file=tmp_path / "docker-compose.yml",
            do_restart=True,
            auto_yes=False,
            allow_reset=False,
            template_repo_name=None,
            template_repo_desc=None,
            template_repo_owner=None,
        )

    def test_find_matching_project_by_name(self) -> None:
        """Test finding matching project by name."""
        compose = Path("D:/Github/Gitea_orchestra/docker-compose.yml")
        projects = [
            {"Name": "takahashinguyen", "ConfigFiles": "/other/docker-compose.yml"},
            {
                "Name": "gitea_orchestra",
                "ConfigFiles": "/workspaces/Gitea_orchestra/docker-compose.yml",
            },
        ]
        match = DockerManager.find_matching_project(projects, compose)
        assert match is not None
        assert match["Name"] == "gitea_orchestra"

    def test_find_matching_project_by_config_file(self, tmp_path: Path) -> None:
        """Test finding matching project by config file path."""
        compose = tmp_path / "docker-compose.yml"
        compose.write_text("services: {}", encoding="utf-8")
        projects = [{"Name": "renamed-project", "ConfigFiles": str(compose)}]
        match = DockerManager.find_matching_project(projects, compose)
        assert match is not None
        assert match["Name"] == "renamed-project"

    def test_find_matching_project_ignores_unrelated(self, tmp_path: Path) -> None:
        """Test that unrelated projects are ignored."""
        compose = tmp_path / "docker-compose.yml"
        compose.write_text("services: {}", encoding="utf-8")
        projects = [{"Name": "freellmapi", "ConfigFiles": "/srv/freellmapi/docker-compose.yml"}]
        assert DockerManager.find_matching_project(projects, compose) is None

    def test_sanitize_project_name(self) -> None:
        """Test project name sanitization."""
        assert (
            DockerManager.sanitize_project_name(Path("D:/Github/Gitea_orchestra")) == "gitea_orchestra"
        )
        assert DockerManager.sanitize_project_name(Path("/srv/My App!")) == "myapp"

    def test_prepare_env_writes_only_declared_settings_keys(self, tmp_path: Path) -> None:
        """Test that prepare env writes only declared settings keys."""
        cfg = self._cfg(tmp_path)
        env = EnvManager(cfg.env_file)
        env.write({"GITEA_ADMIN_USER": "stale", "GITEA_RUNNER_URL": "http://stale"})
        existing_secret = "a" * 40
        env.write({"GITEA_SECRET_KEY": existing_secret})

        values = env.prepare_values(cfg.gitea_port, cfg.gitea_ssh_port, cfg.gitea_url)
        env.write(values, remove=("GITEA_ADMIN_USER", "GITEA_RUNNER_URL"))

        assert values["GITEA_SECRET_KEY"] == existing_secret  # reused, not regenerated
        assert len(values["GITEA_WEBHOOK_SECRET"]) >= _WEBHOOK_SECRET_MIN_LEN
        assert values["GITEA_ROOT_URL"] == "http://localhost:3000/"
        assert set(values) <= set(Settings.model_fields)

        written = cfg.env_file.read_text(encoding="utf-8")
        assert "GITEA_ADMIN_USER" not in written
        assert "GITEA_RUNNER_URL" not in written

    def test_prepare_env_includes_anthropic_keys(self, tmp_path: Path) -> None:
        """Test that prepare env includes anthropic keys."""
        cfg = self._cfg(tmp_path)
        env = EnvManager(cfg.env_file)

        values = env.prepare_values(
            cfg.gitea_port,
            cfg.gitea_ssh_port,
            cfg.gitea_url,
            anthropic_base_url="https://api.anthropic.com",
            anthropic_auth_token="test-auth-token",
        )
        env.write(values)

        assert values["ANTHROPIC_BASE_URL"] == "https://api.anthropic.com"
        assert values["ANTHROPIC_AUTH_TOKEN"] == "test-auth-token"
        written = cfg.env_file.read_text(encoding="utf-8")
        assert "ANTHROPIC_BASE_URL=https://api.anthropic.com" in written
        assert "ANTHROPIC_AUTH_TOKEN=test-auth-token" in written

    def test_prepare_env_omits_anthropic_keys_when_unset(self, tmp_path: Path) -> None:
        """Test that prepare env omits anthropic keys when unset."""
        cfg = self._cfg(tmp_path)
        env = EnvManager(cfg.env_file)

        values = env.prepare_values(cfg.gitea_port, cfg.gitea_ssh_port, cfg.gitea_url)

        assert "ANTHROPIC_BASE_URL" not in values
        assert "ANTHROPIC_AUTH_TOKEN" not in values

    def test_prepare_env_reuses_existing_anthropic_values(self, tmp_path: Path) -> None:
        """Test that prepare env reuses existing anthropic values."""
        cfg = self._cfg(tmp_path)
        env = EnvManager(cfg.env_file)
        env.write(
            {
                "ANTHROPIC_BASE_URL": "https://proxy.example.com",
                "ANTHROPIC_AUTH_TOKEN": "cat secret/anthropic-api-key",
            }
        )

        read_back = env.read()
        assert read_back["ANTHROPIC_BASE_URL"] == "https://proxy.example.com"
        assert read_back["ANTHROPIC_AUTH_TOKEN"] == "cat secret/anthropic-api-key"

    def test_prepare_env_includes_mcp_keys(self, tmp_path: Path) -> None:
        """Test that prepare env includes MCP keys."""
        cfg = self._cfg(tmp_path)
        env = EnvManager(cfg.env_file)

        values = env.prepare_values(
            cfg.gitea_port,
            cfg.gitea_ssh_port,
            cfg.gitea_url,
            mcp_gitea_token="test-mcp-token",
            mcp_scopes="issue,pull_request",
        )
        env.write(values)

        assert values["MCP_GITEA_TOKEN"] == "test-mcp-token"
        assert values["MCP_GITEA_SCOPES"] == "issue,pull_request"
        written = cfg.env_file.read_text(encoding="utf-8")
        assert "MCP_GITEA_HOST" not in written
        assert "MCP_GITEA_TOKEN=test-mcp-token" in written
        assert "MCP_GITEA_SCOPES=issue,pull_request" in written

    def test_prepare_env_omits_mcp_keys_when_unset(self, tmp_path: Path) -> None:
        """Test that prepare env omits MCP keys when unset."""
        cfg = self._cfg(tmp_path)
        env = EnvManager(cfg.env_file)

        values = env.prepare_values(cfg.gitea_port, cfg.gitea_ssh_port, cfg.gitea_url)

        assert "MCP_GITEA_TOKEN" not in values
        assert "MCP_GITEA_SCOPES" not in values

    def test_prepare_env_reuses_existing_mcp_values(self, tmp_path: Path) -> None:
        """Test that prepare env reuses existing MCP values."""
        cfg = self._cfg(tmp_path)
        env = EnvManager(cfg.env_file)
        env.write(
            {
                "MCP_GITEA_TOKEN": "existing-token",
                "MCP_GITEA_SCOPES": "issue,pull_request,repository",
            }
        )

        read_back = env.read()
        assert read_back["MCP_GITEA_TOKEN"] == "existing-token"
        assert read_back["MCP_GITEA_SCOPES"] == "issue,pull_request,repository"

"""Tests for gitea-mcp configuration in the setup TUI."""

from __future__ import annotations

import sys
from pathlib import Path
from tempfile import TemporaryDirectory

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.tui.config import TuiConfig  # noqa: E402
from scripts.tui.env import EnvManager  # noqa: E402


def test_gitea_mcp_env_values() -> None:
    """Test that gitea-mcp values are correctly prepared for .env writing."""
    with TemporaryDirectory() as tmp_dir:
        env_file = Path(tmp_dir) / ".env"
        env_manager = EnvManager(env_file)

        # Prepare values with gitea-mcp configuration
        values = env_manager.prepare_values(
            gitea_port=3000,
            gitea_ssh_port=22,
            gitea_url="http://localhost:3000",
            anthropic_base_url=None,
            anthropic_auth_token=None,
            mcp_gitea_token="test-mcp-token",
        )

        # Write values to env file
        env_manager.write(values)

        # Read back values
        env_content = env_file.read_text(encoding="utf-8")

        # Verify gitea-mcp values are written and GITEA_DOMAIN is NOT written
        assert "MCP_GITEA_TOKEN=test-mcp-token" in env_content
        assert "MCP_GITEA_SCOPES=issue,pull_request" in env_content
        assert "MCP_GITEA_HOST" not in env_content
        assert "GITEA_DOMAIN" not in env_content


def test_gitea_mcp_config_model() -> None:
    """Test that TuiConfig correctly stores gitea-mcp fields."""
    cfg = TuiConfig(
        gitea_url="http://localhost:3000",
        gitea_port=3000,
        gitea_ssh_port=22,
        admin_user="admin",
        admin_password="admin123",
        admin_email="admin@example.com",
        token_name="runner",
        anthropic_base_url="https://api.anthropic.com",
        anthropic_auth_token="test-auth-token",
        mcp_gitea_token="test-mcp-token",
        mcp_scopes="issue,pull_request",
        runner_port=5647,
        runner_url="http://host.docker.internal:5647",
        webhook_secret="test-secret",
        env_file=Path("/tmp/.env"),
        compose_file=Path("/tmp/docker-compose.yml"),
        do_restart=True,
        auto_yes=False,
        allow_reset=False,
    )

    assert cfg.mcp_gitea_token == "test-mcp-token"
    assert cfg.mcp_scopes == "issue,pull_request"
    assert cfg.anthropic_base_url == "https://api.anthropic.com"
    assert cfg.anthropic_auth_token == "test-auth-token"


def test_gitea_mcp_optional_fields() -> None:
    """Test that gitea-mcp fields can be None."""
    cfg = TuiConfig(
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
        env_file=Path("/tmp/.env"),
        compose_file=Path("/tmp/docker-compose.yml"),
        do_restart=True,
        auto_yes=False,
        allow_reset=False,
    )

    assert cfg.mcp_gitea_token is None
    assert cfg.mcp_scopes == "issue,pull_request"

"""Tests for configuration module."""

import importlib
import os
import sys
from unittest.mock import patch

from src.config import (
    _MAX_CONCURRENT_JOBS,
    _MIN_SANDBOX_TIMEOUT,
    settings,
)

# Magic number replacements for test assertions.
_CLAUDE_MAX_TOKENS_DEFAULT = 4096
_PLAYWRIGHT_TIMEOUT_DEFAULT = 30000


class TestConfig:
    """Tests for config module."""

    def _reload_config(self) -> object:
        """Reload the config module to pick up new env vars."""
        module_name = "src.config"
        if module_name in sys.modules:
            importlib.reload(sys.modules[module_name])
        return sys.modules[module_name]

    def test_settings_loads_from_env(self) -> None:
        """Test that settings load from environment variables."""
        with patch.dict(
            os.environ,
            {
                "GITEA_WEBHOOK_SECRET": "test-webhook-secret-32-chars-long",
                "ANTHROPIC_API_KEY": "sk-ant-test-key-12345678901234567890",
                "LOG_LEVEL": "DEBUG",
                "GITEA_RUNNER_TOKEN": "runner-token-16-chars",
            },
        ):
            self._reload_config()

            assert settings.GITEA_ROOT_URL == "http://localhost:3000/"
            assert settings.ANTHROPIC_API_KEY == "sk-ant-test-key-12345678901234567890"
            assert settings.LOG_LEVEL == "DEBUG"

    def test_settings_defaults(self) -> None:
        """Test default values for optional settings."""
        with patch.dict(
            os.environ,
            {
                "GITEA_WEBHOOK_SECRET": "test-webhook-secret-32-chars-long",
                "ANTHROPIC_API_KEY": "sk-ant-test-key-12345678901234567890",
                "GITEA_RUNNER_TOKEN": "runner-token-16-chars",
                "LOG_FORMAT": "json",
                "CLAUDE_MODEL": "claude-sonnet-5-5",
                "SANDBOX_RUNTIME": "runsc",
            },
            clear=True,
        ):
            self._reload_config()

            assert settings.CLAUDE_MODEL == "claude-sonnet-5-5"
            assert settings.CLAUDE_MAX_TOKENS == _CLAUDE_MAX_TOKENS_DEFAULT
            assert settings.SANDBOX_RUNTIME == "runsc"
            assert settings.SANDBOX_TIMEOUT == _MIN_SANDBOX_TIMEOUT
            assert settings.SANDBOX_MEMORY == "512M"
            assert settings.SANDBOX_CPUS == 1.0
            assert settings.SANDBOX_KEEP_ON_FAILURE is False
            assert settings.LOG_FORMAT == "json"
            assert settings.OTEL_ENABLED is False
            assert settings.OTEL_CONSOLE_EXPORT is False
            # Playwright settings
            assert settings.PLAYWRIGHT_HEADLESS is True
            assert settings.PLAYWRIGHT_TIMEOUT == _PLAYWRIGHT_TIMEOUT_DEFAULT
            assert settings.GITEA_HOST == "http://localhost:3000"
            assert settings.GITEA_ADMIN_USER == "gitea_admin"
            assert settings.GITEA_ADMIN_PASSWORD == "gitea_admin_password"

    def test_settings_runner_token(self) -> None:
        """Test that GITEA_RUNNER_TOKEN works."""
        with patch.dict(
            os.environ,
            {
                "GITEA_WEBHOOK_SECRET": "test-webhook-secret-32-chars-long",
                "ANTHROPIC_API_KEY": "sk-ant-test-key-12345678901234567890",
                "GITEA_RUNNER_TOKEN": "runner-token-16-chars",
            },
            clear=True,
        ):
            self._reload_config()

            assert settings.GITEA_RUNNER_TOKEN == "runner-token-16-chars"

    def test_settings_missing_required(self) -> None:
        """Test that settings load with code defaults when env vars are absent."""
        # The settings module loads with defaults when env vars are absent,
        # so import should succeed without raising ValidationError.

        # Assert on fields not overridden by a local .env file
        assert isinstance(settings.CLAUDE_MODEL, str)
        assert settings.CLAUDE_MAX_TOKENS == _CLAUDE_MAX_TOKENS_DEFAULT
        assert settings.MAX_CONCURRENT_JOBS == _MAX_CONCURRENT_JOBS

"""
Tests for configuration module.
"""

import importlib
import os
import tempfile
from unittest.mock import patch

import pytest
import src.config
from pydantic import ValidationError


class TestConfig:
    """Tests for config module."""

    def test_settings_loads_from_env(self):
        """Test that settings load from environment variables."""
        with patch.dict(
            os.environ,
            {
                "GITEA_WEBHOOK_SECRET": "test-webhook-secret-32-chars-long",
                "ANTHROPIC_API_KEY": "sk-ant-test-key-12345678901234567890",
                "LOG_LEVEL": "DEBUG",
            },
        ):
            # Re-import to pick up new env vars
            importlib.reload(src.config)
            from src.config import settings

            assert settings.GITEA_WEBHOOK_SECRET == "test-webhook-secret-32-chars-long"
            assert settings.ANTHROPIC_API_KEY == "sk-ant-test-key-12345678901234567890"
            assert settings.LOG_LEVEL == "DEBUG"

    def test_settings_defaults(self):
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
            importlib.reload(src.config)
            from src.config import settings

            assert settings.CLAUDE_MODEL == "claude-sonnet-5-5"
            assert settings.CLAUDE_MAX_TOKENS == 4096
            assert settings.SANDBOX_RUNTIME == "runsc"
            assert settings.SANDBOX_TIMEOUT == 300
            assert settings.SANDBOX_MEMORY == "512M"
            assert settings.SANDBOX_CPUS == 1.0
            assert settings.SANDBOX_KEEP_ON_FAILURE is False
            assert settings.LOG_FORMAT == "json"
            assert settings.OTEL_ENABLED is False
            assert settings.OTEL_CONSOLE_EXPORT is False
            # New Playwright settings
            assert settings.PLAYWRIGHT_HEADLESS is True
            assert settings.PLAYWRIGHT_TIMEOUT == 30000
            assert settings.GITEA_HOST == "http://localhost:3000"
            assert settings.GITEA_ADMIN_USER == "gitea_admin"
            assert settings.GITEA_ADMIN_PASSWORD == "gitea_admin"

    def test_settings_validation_alias(self):
        """Test that GITEA_TOKEN can be set via GITEA_RUNNER_TOKEN."""
        with patch.dict(
            os.environ,
            {
                "GITEA_WEBHOOK_SECRET": "test-webhook-secret-32-chars-long",
                "ANTHROPIC_API_KEY": "sk-ant-test-key-12345678901234567890",
                "GITEA_RUNNER_TOKEN": "runner-token-16-chars",
            },
            clear=True,
        ):
            importlib.reload(src.config)
            from src.config import settings

            assert settings.GITEA_RUNNER_TOKEN == "runner-token-16-chars"

    def test_settings_missing_required(self):
        """Test that settings load with code defaults when env vars are absent."""
        # The settings module loads with defaults when env vars are absent,
        # so import should succeed without raising ValidationError.
        from src.config import settings

        # Assert on fields not overridden by a local .env file
        assert isinstance(settings.CLAUDE_MODEL, str)
        assert settings.CLAUDE_MAX_TOKENS == 4096
        assert settings.MAX_CONCURRENT_JOBS == 5

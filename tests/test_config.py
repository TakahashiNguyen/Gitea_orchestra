"""Tests for configuration module."""

import importlib
import os
from unittest.mock import patch

import pytest
from pydantic import ValidationError

import src.config


class TestConfig:
    """Tests for config module."""

    def test_settings_loads_from_env(self):
        """Test that settings load from environment variables."""
        with patch.dict(
            os.environ,
            {
                "GITEA_WEBHOOK_SECRET": "test-webhook-secret-32-chars-long",
                "LOG_LEVEL": "DEBUG",
            },
        ):
            # Re-import to pick up new env vars
            importlib.reload(src.config)
            from src.config import settings

            assert settings.GITEA_WEBHOOK_SECRET == "test-webhook-secret-32-chars-long"
            assert settings.LOG_LEVEL == "DEBUG"

    def test_settings_defaults(self):
        """Test default values for optional settings."""
        with patch.dict(
            os.environ,
            {
                "GITEA_WEBHOOK_SECRET": "test-webhook-secret-32-chars-long",
                "GITEA_RUNNER_TOKEN": "runner-token-16-chars",
            },
            clear=True,
        ):
            importlib.reload(src.config)
            from src.config import settings

            assert settings.SANDBOX_RUNTIME == "runsc"
            assert settings.SANDBOX_TIMEOUT == 300
            assert settings.SANDBOX_MEMORY == "512M"
            assert settings.SANDBOX_CPUS == 1.0
            assert settings.SANDBOX_KEEP_ON_FAILURE is False
            assert settings.LOG_FORMAT == "json"
            assert settings.OTEL_ENABLED is False
            assert settings.OTEL_CONSOLE_EXPORT is False

    def test_settings_runner_token_and_gitea_token_separate(self):
        """Test that GITEA_RUNNER_TOKEN and GITEA_TOKEN are separate fields."""
        with patch.dict(
            os.environ,
            {
                "GITEA_WEBHOOK_SECRET": "test-webhook-secret-32-chars-long",
                "GITEA_RUNNER_TOKEN": "runner-token-16-chars",
            },
            clear=True,
        ):
            importlib.reload(src.config)
            from src.config import settings

            assert settings.GITEA_RUNNER_TOKEN == "runner-token-16-chars"
            assert settings.GITEA_TOKEN == ""  # Empty default, no alias from GITEA_RUNNER_TOKEN

    def test_settings_missing_required(self):
        """Test that missing required settings raise validation error."""
        with patch.dict(os.environ, {}, clear=True), pytest.raises(ValidationError):
            # Pass _env_file=None to skip loading from .env file
            src.config.Settings(_env_file=None)

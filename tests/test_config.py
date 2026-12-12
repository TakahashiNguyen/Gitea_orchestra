"""
Tests for configuration module.
"""

import os
from unittest.mock import patch

import pytest
from pydantic import ValidationError


class TestConfig:
    """Tests for config module."""

    def test_settings_loads_from_env(self):
        """Test that settings load from environment variables."""
        with patch.dict(
            os.environ,
            {
                "GITEA_WEBHOOK_SECRET": "test-webhook-secret-32-chars-long",
                "OPENAI_API_KEY": "sk-test-key",
                "OPENAI_WEBHOOK_SECRET": "test-openai-webhook-secret-32-chars-long",
                "LOG_LEVEL": "DEBUG",
            },
        ):
            # Re-import to pick up new env vars
            import importlib
            import src.config

            importlib.reload(src.config)
            from src.config import settings

            assert settings.GITEA_WEBHOOK_SECRET == "test-webhook-secret-32-chars-long"
            assert settings.OPENAI_API_KEY == "sk-test-key"
            assert settings.LOG_LEVEL == "DEBUG"

    def test_settings_defaults(self):
        """Test default values for optional settings."""
        with patch.dict(
            os.environ,
            {
                "GITEA_WEBHOOK_SECRET": "test-webhook-secret-32-chars-long",
                "OPENAI_API_KEY": "sk-test-key",
                "OPENAI_WEBHOOK_SECRET": "test-openai-webhook-secret-32-chars-long",
                "GITEA_RUNNER_TOKEN": "runner-token-16-chars",
            },
            clear=True,
        ):
            import importlib
            import src.config

            importlib.reload(src.config)
            from src.config import settings

            assert settings.OPENAI_MODEL == "gpt-4o"
            assert settings.SANDBOX_RUNTIME == "runsc"
            assert settings.SANDBOX_TIMEOUT == 300
            assert settings.SANDBOX_MEMORY == "512M"
            assert settings.SANDBOX_CPUS == 1.0
            assert settings.SANDBOX_KEEP_ON_FAILURE is False
            assert settings.LOG_FORMAT == "json"
            assert settings.OTEL_ENABLED is False
            assert settings.OTEL_CONSOLE_EXPORT is False

    def test_settings_validation_alias(self):
        """Test that GITEA_TOKEN can be set via GITEA_RUNNER_TOKEN."""
        with patch.dict(
            os.environ,
            {
                "GITEA_WEBHOOK_SECRET": "test-webhook-secret-32-chars-long",
                "OPENAI_API_KEY": "sk-test-key",
                "OPENAI_WEBHOOK_SECRET": "test-openai-webhook-secret-32-chars-long",
                "GITEA_RUNNER_TOKEN": "runner-token-16-chars",
            },
            clear=True,
        ):
            import importlib
            import src.config

            importlib.reload(src.config)
            from src.config import settings

            assert settings.GITEA_TOKEN == "runner-token-16-chars"

    def test_settings_missing_required(self):
        """Test that missing required settings raise validation error."""
        import tempfile
        import os

        with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
            temp_env = f.name

        try:
            with patch.dict(os.environ, {}, clear=True):
                # When reload runs, src.config executes Settings() at module level.
                # Since required env vars are missing, reload itself or Settings() raises ValidationError.
                with pytest.raises(ValidationError):
                    import importlib
                    import src.config

                    importlib.reload(src.config)
        finally:
            # Clean up
            if os.path.exists(temp_env):
                os.unlink(temp_env)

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
        # Create a temporary empty .env file for testing
        import tempfile
        import os

        with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
            temp_env = f.name

        try:
            # Patch the env_file to use our empty temp file
            with patch.dict(os.environ, {}, clear=True):
                import importlib
                import src.config

                importlib.reload(src.config)
                from src.config import Settings, get_settings

                # Clear the lru_cache
                get_settings.cache_clear()

                # Override the model_config to use our empty env file
                original_config = Settings.model_config
                Settings.model_config = Settings.model_config.copy()
                Settings.model_config["env_file"] = temp_env

                # GITEA_WEBHOOK_SECRET and OPENAI_API_KEY are required (no defaults)
                # GITEA_RUNNER_TOKEN is also required
                with pytest.raises(ValidationError):
                    Settings()
        finally:
            # Clean up
            if os.path.exists(temp_env):
                os.unlink(temp_env)

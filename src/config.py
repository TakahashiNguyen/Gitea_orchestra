"""Configuration management for AI Orchestra Runner.

This module provides a centralized, validated configuration system using Pydantic Settings v2.
All environment variable access MUST go through this module - direct os.getenv/os.environ
usage is strictly prohibited in application logic.

Usage:
    from src.config import get_settings

    settings = get_settings()
    print(settings.GITEA_URL)
"""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables.

    All fields are validated at startup. Invalid configuration will raise
    a ValidationError preventing application startup.

    Attributes:
        GITEA_URL: Gitea base URL (must be valid HTTP/HTTPS URL).
        GITEA_TOKEN: Gitea Personal Access Token for API access.
        GITEA_WEBHOOK_SECRET: Webhook secret for HMAC verification (min 32 chars).
        GITEA_RUNNER_TOKEN: Runner token for Gitea API (min 16 chars).
        OPENAI_API_KEY: OpenAI API Key (must start with 'sk-').
        OPENAI_MODEL: OpenAI model to use.
        OPENAI_BASE_URL: Custom OpenAI base URL (optional).
        OPENAI_ORG_ID: OpenAI Organization ID (optional).
        REDIS_URL: Redis connection URL (must be valid Redis URL).
        RUNNER_HOST: Runner host address.
        RUNNER_PORT: Runner port (1-65535).
        LOG_LEVEL: Log level (DEBUG, INFO, WARNING, ERROR, CRITICAL).
        SANDBOX_RUNTIME: Sandbox runtime (runsc or runc).
        SANDBOX_WORKSPACE: Sandbox workspace directory path.
        SANDBOX_TIMEOUT: Sandbox execution timeout in seconds (1-3600).
        SANDBOX_MEMORY: Sandbox memory limit (e.g., '512M', '1G').
        SANDBOX_CPUS: Sandbox CPU limit (0.1-16.0).
        SANDBOX_KEEP_ON_FAILURE: Keep sandbox on failure for debugging.
        WORKSPACE_ROOT: Workspace root directory path.
        WEBHOOK_PATH: Webhook endpoint path (must start with '/').
        SKILLS_DIR: Skills directory path.
        MAX_CONCURRENT_JOBS: Maximum concurrent jobs (1-100).
        JOB_TIMEOUT_SECONDS: Job timeout in seconds (1-86400).
        MAX_RETRIES: Maximum retries for failed operations (0-10).
        RETRY_DELAY_SECONDS: Base retry delay in seconds (0.1-60.0).
        LOG_FORMAT: Log format (json or console).
        OTEL_ENABLED: Enable OpenTelemetry tracing.
        OTEL_CONSOLE_EXPORT: Export traces to console.
        OTEL_EXPORTER_OTLP_ENDPOINT: OTLP endpoint for traces (optional).
        GIT_COMMIT: Git commit SHA for version tracking (optional).
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="forbid",
    )

    # Gitea Configuration
    GITEA_URL: Annotated[
        str,
        Field(default="http://gitea:3000", description="Gitea base URL (must be valid HTTP/HTTPS URL)"),
    ]
    GITEA_TOKEN: Annotated[
        str,
        Field(default="", description="Gitea Personal Access Token for API access", validation_alias="GITEA_RUNNER_TOKEN"),
    ]
    GITEA_WEBHOOK_SECRET: Annotated[
        str,
        Field(default="", description="Webhook secret for HMAC verification (minimum 32 characters)"),
    ]
    GITEA_RUNNER_TOKEN: Annotated[
        str,
        Field(default="", description="Runner token for Gitea API (minimum 16 characters)"),
    ]
    GITEA_DOMAIN: Annotated[
        str,
        Field(default="localhost", description="Gitea domain name"),
    ]
    GITEA_ROOT_URL: Annotated[
        str,
        Field(default="http://localhost:3000/", description="Gitea root URL"),
    ]
    GITEA_SECRET_KEY: Annotated[
        str,
        Field(default="", description="Gitea secret key (minimum 32 characters)"),
    ]
    GITEA_INTERNAL_TOKEN: Annotated[
        str,
        Field(default="", description="Gitea internal token (minimum 32 characters)"),
    ]

    # OpenAI Configuration
    OPENAI_API_KEY: Annotated[
        str,
        Field(default="", description="OpenAI API Key (must start with 'sk-')"),
    ]
    OPENAI_MODEL: Annotated[
        str,
        Field(default="gpt-4o", description="OpenAI model to use"),
    ]
    OPENAI_BASE_URL: Annotated[
        str | None,
        Field(default=None, description="Custom OpenAI base URL (optional)"),
    ]
    OPENAI_ORG_ID: Annotated[
        str | None,
        Field(default=None, description="OpenAI Organization ID (optional)"),
    ]

    # Redis Configuration
    REDIS_URL: Annotated[
        str,
        Field(default="redis://redis:6379/0", description="Redis connection URL (must be valid Redis URL)"),
    ]

    # Runner Configuration
    RUNNER_HOST: Annotated[
        str,
        Field(default="0.0.0.0", description="Runner host address"),
    ]
    RUNNER_PORT: Annotated[
        int,
        Field(default=8080, description="Runner port (1-65535)"),
    ]
    LOG_LEVEL: Annotated[
        str,
        Field(default="INFO", description="Log level (DEBUG, INFO, WARNING, ERROR, CRITICAL)"),
    ]

    # Sandbox Configuration
    SANDBOX_RUNTIME: Annotated[
        str,
        Field(default="runsc", description="Sandbox runtime (runsc or runc)"),
    ]
    SANDBOX_WORKSPACE: Annotated[
        str,
        Field(default="/workspace", description="Sandbox workspace directory path"),
    ]
    SANDBOX_TIMEOUT: Annotated[
        int,
        Field(default=300, description="Sandbox execution timeout in seconds (1-3600)"),
    ]
    SANDBOX_MEMORY: Annotated[
        str,
        Field(default="512M", description="Sandbox memory limit (e.g., '512M', '1G')"),
    ]
    SANDBOX_CPUS: Annotated[
        float,
        Field(default=1.0, description="Sandbox CPU limit (0.1-16.0)"),
    ]
    SANDBOX_KEEP_ON_FAILURE: Annotated[
        bool,
        Field(default=False, description="Keep sandbox on failure for debugging"),
    ]
    WORKSPACE_ROOT: Annotated[
        str,
        Field(default="/workspace", description="Workspace root directory path"),
    ]

    # Webhook Configuration
    WEBHOOK_PATH: Annotated[
        str,
        Field(default="/webhook", description="Webhook endpoint path (must start with '/')"),
    ]

    # Skill Configuration
    SKILLS_DIR: Annotated[
        str,
        Field(default="/app/skills", description="Skills directory path"),
    ]

    # Concurrency
    MAX_CONCURRENT_JOBS: Annotated[
        int,
        Field(default=5, description="Maximum concurrent jobs (1-100)"),
    ]
    JOB_TIMEOUT_SECONDS: Annotated[
        int,
        Field(default=300, description="Job timeout in seconds (1-86400)"),
    ]

    # Retry Configuration
    MAX_RETRIES: Annotated[
        int,
        Field(default=3, description="Maximum retries for failed operations (0-10)"),
    ]
    RETRY_DELAY_SECONDS: Annotated[
        float,
        Field(default=1.0, description="Base retry delay in seconds (0.1-60.0)"),
    ]

    # Observability
    LOG_FORMAT: Annotated[
        str,
        Field(default="json", description="Log format (json or console)"),
    ]
    OTEL_ENABLED: Annotated[
        bool,
        Field(default=False, description="Enable OpenTelemetry tracing"),
    ]
    OTEL_CONSOLE_EXPORT: Annotated[
        bool,
        Field(default=False, description="Export traces to console"),
    ]
    OTEL_EXPORTER_OTLP_ENDPOINT: Annotated[
        str | None,
        Field(default=None, description="OTLP endpoint for traces (optional)"),
    ]

    # Version Tracking
    GIT_COMMIT: Annotated[
        str | None,
        Field(default=None, description="Git commit SHA for version tracking (optional)"),
    ]

    # Validators
    @field_validator("GITEA_URL")
    @classmethod
    def validate_gitea_url(cls, v: str) -> str:
        """Validate Gitea URL is a valid HTTP/HTTPS URL."""
        if not v.startswith(("http://", "https://")):
            raise ValueError("GITEA_URL must start with http:// or https://")
        return v

    @field_validator("GITEA_WEBHOOK_SECRET")
    @classmethod
    def validate_webhook_secret(cls, v: str) -> str:
        """Validate webhook secret has minimum length."""
        if len(v) < 32:
            raise ValueError("GITEA_WEBHOOK_SECRET must be at least 32 characters")
        return v

    @field_validator("GITEA_RUNNER_TOKEN")
    @classmethod
    def validate_runner_token(cls, v: str) -> str:
        """Validate runner token has minimum length."""
        if len(v) < 16:
            raise ValueError("GITEA_RUNNER_TOKEN must be at least 16 characters")
        return v

    @field_validator("OPENAI_API_KEY")
    @classmethod
    def validate_openai_key(cls, v: str) -> str:
        """Validate OpenAI API key format."""
        if not v.startswith("sk-"):
            raise ValueError("OPENAI_API_KEY must start with 'sk-'")
        return v

    @field_validator("REDIS_URL")
    @classmethod
    def validate_redis_url(cls, v: str) -> str:
        """Validate Redis URL format."""
        if not v.startswith(("redis://", "rediss://")):
            raise ValueError("REDIS_URL must start with redis:// or rediss://")
        return v

    @field_validator("RUNNER_PORT")
    @classmethod
    def validate_runner_port(cls, v: int) -> int:
        """Validate runner port range."""
        if not 1 <= v <= 65535:
            raise ValueError("RUNNER_PORT must be between 1 and 65535")
        return v

    @field_validator("LOG_LEVEL")
    @classmethod
    def validate_log_level(cls, v: str) -> str:
        """Validate log level."""
        valid_levels = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        upper_v = v.upper()
        if upper_v not in valid_levels:
            raise ValueError(f"LOG_LEVEL must be one of {valid_levels}")
        return upper_v

    @field_validator("SANDBOX_RUNTIME")
    @classmethod
    def validate_sandbox_runtime(cls, v: str) -> str:
        """Validate sandbox runtime."""
        valid_runtimes = {"runsc", "runc"}
        if v not in valid_runtimes:
            raise ValueError(f"SANDBOX_RUNTIME must be one of {valid_runtimes}")
        return v

    @field_validator("SANDBOX_TIMEOUT")
    @classmethod
    def validate_sandbox_timeout(cls, v: int) -> int:
        """Validate sandbox timeout range."""
        if not 1 <= v <= 3600:
            raise ValueError("SANDBOX_TIMEOUT must be between 1 and 3600 seconds")
        return v

    @field_validator("SANDBOX_CPUS")
    @classmethod
    def validate_sandbox_cpus(cls, v: float) -> float:
        """Validate sandbox CPU limit range."""
        if not 0.1 <= v <= 16.0:
            raise ValueError("SANDBOX_CPUS must be between 0.1 and 16.0")
        return v

    @field_validator("WEBHOOK_PATH")
    @classmethod
    def validate_webhook_path(cls, v: str) -> str:
        """Validate webhook path starts with '/'."""
        if not v.startswith("/"):
            raise ValueError("WEBHOOK_PATH must start with '/'")
        return v

    @field_validator("MAX_CONCURRENT_JOBS")
    @classmethod
    def validate_max_concurrent_jobs(cls, v: int) -> int:
        """Validate max concurrent jobs range."""
        if not 1 <= v <= 100:
            raise ValueError("MAX_CONCURRENT_JOBS must be between 1 and 100")
        return v

    @field_validator("JOB_TIMEOUT_SECONDS")
    @classmethod
    def validate_job_timeout(cls, v: int) -> int:
        """Validate job timeout range."""
        if not 1 <= v <= 86400:
            raise ValueError("JOB_TIMEOUT_SECONDS must be between 1 and 86400 seconds")
        return v

    @field_validator("MAX_RETRIES")
    @classmethod
    def validate_max_retries(cls, v: int) -> int:
        """Validate max retries range."""
        if not 0 <= v <= 10:
            raise ValueError("MAX_RETRIES must be between 0 and 10")
        return v

    @field_validator("RETRY_DELAY_SECONDS")
    @classmethod
    def validate_retry_delay(cls, v: float) -> float:
        """Validate retry delay range."""
        if not 0.1 <= v <= 60.0:
            raise ValueError("RETRY_DELAY_SECONDS must be between 0.1 and 60.0 seconds")
        return v

    @field_validator("LOG_FORMAT")
    @classmethod
    def validate_log_format(cls, v: str) -> str:
        """Validate log format."""
        valid_formats = {"json", "console"}
        if v not in valid_formats:
            raise ValueError(f"LOG_FORMAT must be one of {valid_formats}")
        return v


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Get cached settings instance.

    Returns:
        Settings: Validated application settings singleton.

    Raises:
        ValidationError: If any required environment variable is missing or invalid.
    """
    return Settings()


# Module-level singleton for convenient access
settings: Settings = get_settings()

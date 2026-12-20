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

import tempfile
from functools import lru_cache
from typing import Annotated

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class SettingsValidationError(ValueError):
    """Raised when a Settings field fails validation.

    Attributes:
        message: Human-readable validation failure description.
    """


# Named error message constants (TRY003: long messages must not be inline).
_MSG_GITEA_URL: str = "GITEA_URL must start with http:// or https://"
_MSG_GITEA_ROOT_URL: str = "GITEA_ROOT_URL must start with http:// or https:// and end with /"
_MSG_WEBHOOK_SECRET: str = "GITEA_WEBHOOK_SECRET must be at least 32 characters"
_MSG_RUNNER_TOKEN: str = "GITEA_RUNNER_TOKEN must be at least 16 characters"
_MSG_ANTHROPIC_KEY: str = "ANTHROPIC_API_KEY must not be empty"
_MSG_REDIS_URL: str = "REDIS_URL must start with redis:// or rediss://"
_MSG_RUNNER_PORT: str = "RUNNER_PORT must be between 1 and 65535"
_MSG_SBX_TIMEOUT: str = "SANDBOX_TIMEOUT must be between 1 and 3600 seconds"
_MSG_SBX_CPUS: str = "SANDBOX_CPUS must be between 0.1 and 16.0"
_MSG_WEBHOOK_PATH: str = "WEBHOOK_PATH must start with '/'"
_MSG_MAX_JOBS: str = "MAX_CONCURRENT_JOBS must be between 1 and 100"
_MSG_JOB_TIMEOUT: str = "JOB_TIMEOUT_SECONDS must be between 1 and 86400 seconds"
_MSG_MAX_RETRIES: str = "MAX_RETRIES must be between 0 and 10"
_MSG_RETRY_DELAY: str = "RETRY_DELAY_SECONDS must be between 0.1 and 60.0 seconds"
_MSG_LOG_LEVEL: str = "LOG_LEVEL must be one of"
_MSG_SANDBOX_RUNTIME: str = "SANDBOX_RUNTIME must be one of"
_MSG_LOG_FORMAT: str = "LOG_FORMAT must be one of"
_MSG_ORCHESTRA_SANDBOX_TTL: str = "ORCHESTRA_SANDBOX_TTL_DAYS must be at least 1"
_MSG_ORCHESTRA_MAX_JOBS: str = "ORCHESTRA_MAX_CONCURRENT_JOBS must be between 1 and 50"
_MSG_ORCHESTRA_JOB_TIMEOUT: str = "ORCHESTRA_JOB_TIMEOUT_SECONDS must be between 60 and 86400"
_MSG_ORCHESTRA_REQUIRE_APPROVAL: str = "ORCHESTRA_REQUIRE_APPROVAL missing roles"
_MSG_ORCHESTRA_REQUIRE_APPROVAL_DETAIL: str = "ORCHESTRA_REQUIRE_APPROVAL missing roles: "


# Named constants for configuration validation.
_URL_PREFIXES: tuple[str, str] = ("http://", "https://")
_MIN_WEBHOOK_SECRET_LENGTH: int = 32
_MIN_RUNNER_TOKEN_LENGTH: int = 16
_REDIS_URL_PREFIXES: tuple[str, str] = ("redis://", "rediss://")
_MIN_PORT: int = 1
_MAX_PORT: int = 65535
_VALID_LOG_LEVELS: frozenset[str] = frozenset({"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"})
_VALID_SANDBOX_RUNTIMES: frozenset[str] = frozenset({"runsc", "runc"})
_MIN_SANDBOX_TIMEOUT: int = 1
_MAX_SANDBOX_TIMEOUT: int = 3600
_MIN_SANDBOX_CPUS: float = 0.1
_MAX_SANDBOX_CPUS: float = 16.0
_MIN_CONCURRENT_JOBS: int = 1
_MAX_CONCURRENT_JOBS: int = 100
_MIN_JOB_TIMEOUT: int = 1
_MAX_JOB_TIMEOUT: int = 86400
_MIN_RETRIES: int = 0
_MAX_RETRIES: int = 10
_MIN_RETRY_DELAY: float = 0.1
_MAX_RETRY_DELAY: float = 60.0
_VALID_LOG_FORMATS: frozenset[str] = frozenset({"json", "console"})

# Orchestra-specific validation constants
_ORCHESTRA_MIN_SANDBOX_TTL_DAYS: int = 1
_ORCHESTRA_MIN_MAX_JOBS: int = 1
_ORCHESTRA_MAX_MAX_JOBS: int = 50
_ORCHESTRA_MIN_JOB_TIMEOUT: int = 60
_ORCHESTRA_MAX_JOB_TIMEOUT: int = 86400
_ORCHESTRA_REQUIRED_ROLES: frozenset[str] = frozenset(
    {"architect", "coder", "reviewer", "devops", "security"}
)


class Settings(BaseSettings):
    """Application settings loaded from environment variables.

    All fields are validated at startup. Invalid configuration will raise
    a ValidationError preventing application startup.

    Attributes:
        GITEA_URL: Gitea base URL (must be valid HTTP/HTTPS URL).
        GITEA_RUNNER_TOKEN: Runner token for Gitea API (min 16 chars).
        GITEA_WEBHOOK_SECRET: Webhook secret for HMAC verification (min 32 chars).
        GITEA_DOMAIN: Gitea domain name.
        GITEA_ROOT_URL: Gitea root URL (must be valid HTTP/HTTPS URL with trailing slash).
        GITEA_HTTP_PORT: Gitea HTTP host port (1-65535).
        GITEA_SSH_PORT: Gitea SSH host port (1-65535).
        GITEA_SECRET_KEY: Gitea secret key (minimum 32 characters).
        GITEA_INTERNAL_TOKEN: Gitea internal token (minimum 32 characters).
        MCP_GITEA_TOKEN: gitea-mcp access token (optional).
        MCP_GITEA_SCOPES: gitea-mcp tool scopes.
        ANTHROPIC_API_KEY: Anthropic API Key (must be set in .env).
        ANTHROPIC_AUTH_TOKEN: Auth token for custom LLM proxy (sent as Authorization header).
        ANTHROPIC_BASE_URL: Anthropic API base URL (for proxies).
        CLAUDE_MODEL: Claude model to use.
        CLAUDE_MAX_TOKENS: Max tokens for Claude responses.
        PLAYWRIGHT_HEADLESS: Run Playwright in headless mode.
        PLAYWRIGHT_TIMEOUT: Playwright default timeout in ms.
        GITEA_HOST: Gitea server URL for E2E tests.
        GITEA_ADMIN_USER: Gitea admin username for tests.
        GITEA_ADMIN_PASSWORD: Gitea admin password for tests.
        REDIS_URL: Redis connection URL (must be valid Redis URL).
        RUNNER_HOST: Runner host address.
        RUNNER_PORT: Runner port (1-65535).
        LOG_LEVEL: Log level (DEBUG, INFO, WARNING, ERROR, CRITICAL).
        SANDBOX_RUNTIME: Sandbox runtime (runsc only).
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
        extra="ignore",
    )

    # Gitea Configuration
    GITEA_URL: Annotated[
        str,
        Field(
            default="http://gitea:3000",
            description="Gitea base URL (must be valid HTTP/HTTPS URL)",
        ),
    ]
    GITEA_RUNNER_TOKEN: Annotated[
        str,
        Field(
            default="test-runner-token-16-chars",
            description="Runner token for Gitea API (minimum 16 characters)",
        ),
    ]
    GITEA_WEBHOOK_SECRET: Annotated[
        str,
        Field(
            default="test-webhook-secret-32-chars-long",
            description="Webhook secret for HMAC verification (minimum 32 characters)",
        ),
    ]
    GITEA_DOMAIN: Annotated[
        str,
        Field(default="localhost", description="Gitea domain name"),
    ]
    GITEA_ROOT_URL: Annotated[
        str,
        Field(default="http://localhost:3000/", description="Gitea root URL"),
    ]
    GITEA_HTTP_PORT: Annotated[
        int,
        Field(default=3000, description="Gitea HTTP host port (1-65535)"),
    ]
    GITEA_SSH_PORT: Annotated[
        int,
        Field(default=22, description="Gitea SSH host port (1-65535)"),
    ]
    GITEA_SECRET_KEY: Annotated[
        str,
        Field(default="", description="Gitea secret key (minimum 32 characters)"),
    ]
    GITEA_INTERNAL_TOKEN: Annotated[
        str,
        Field(default="", description="Gitea internal token (minimum 32 characters)"),
    ]
    MCP_GITEA_TOKEN: Annotated[
        str | None,
        Field(default=None, description="gitea-mcp access token (optional)"),
    ]
    MCP_GITEA_SCOPES: Annotated[
        str,
        Field(
            default="issue,pull_request,file,branch,repository", description="gitea-mcp tool scopes"
        ),
    ]
    MCP_GITEA_URL: Annotated[
        str,
        Field(
            default="http://localhost:8080/mcp",
            description="gitea-mcp streamable HTTP endpoint",
        ),
    ]

    # Anthropic Configuration
    ANTHROPIC_API_KEY: Annotated[
        str,
        Field(
            default="",
            description="Anthropic API Key (must be set in .env)",
        ),
    ]
    ANTHROPIC_API_KEY_HELPER: Annotated[
        str | None,
        Field(default=None, description="Helper Anthropic API key for secondary operations"),
    ]
    ANTHROPIC_AUTH_TOKEN: Annotated[
        str | None,
        Field(
            default=None,
            description="Auth token for custom LLM proxy (sent as Authorization header)",
        ),
    ]
    ANTHROPIC_BASE_URL: Annotated[
        str | None,
        Field(default=None, description="Anthropic API base URL (for proxies)"),
    ]
    CLAUDE_MODEL: Annotated[
        str,
        Field(default="claude-sonnet-5-5", description="Claude model to use"),
    ]
    CLAUDE_MAX_TOKENS: Annotated[
        int,
        Field(default=4096, description="Max tokens for Claude responses"),
    ]

    # Playwright/E2E Configuration
    PLAYWRIGHT_HEADLESS: Annotated[
        bool,
        Field(default=True, description="Run Playwright in headless mode"),
    ]
    PLAYWRIGHT_TIMEOUT: Annotated[
        int,
        Field(default=30000, description="Playwright default timeout in ms"),
    ]
    GITEA_HOST: Annotated[
        str,
        Field(default="http://localhost:3000", description="Gitea server URL for E2E tests"),
    ]
    GITEA_ADMIN_USER: Annotated[
        str,
        Field(default="gitea_admin", description="Gitea admin username for tests"),
    ]
    GITEA_ADMIN_PASSWORD: Annotated[
        str,
        Field(default="gitea_admin_password", description="Gitea admin password for tests"),
    ]

    # Redis Configuration
    REDIS_URL: Annotated[
        str,
        Field(
            default="redis://redis:6379/0",
            description="Redis connection URL (must be valid Redis URL)",
        ),
    ]

    # Runner Configuration
    # nosec B104: the runner listens on 0.0.0.0 so Gitea and sibling compose services can reach it.
    RUNNER_HOST: Annotated[
        str,
        Field(default="0.0.0.0", description="Runner host address"),  # nosec B104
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
        Field(default="runsc", description="Sandbox runtime (runsc only)"),
    ]
    SANDBOX_WORKSPACE: Annotated[
        str,
        Field(
            default="/tmp/workspace",  # nosec: B108 - test-safe default path
            description="Sandbox workspace directory path",
        ),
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

    # LLM Mock (for testing without real LLM)
    LLM_MOCK: Annotated[
        bool,
        Field(default=False, description="Use mock LLM responses for testing"),
    ]

    # Version Tracking
    GIT_COMMIT: Annotated[
        str | None,
        Field(default=None, description="Git commit SHA for version tracking (optional)"),
    ]

    # Orchestra Configuration
    ORCHESTRA_ALLOWED_USERS: Annotated[
        list[str],
        Field(
            default_factory=list,
            description="Whitelist of users allowed to trigger orchestra commands",
        ),
    ]
    ORCHESTRA_BOT_USERNAMES: Annotated[
        list[str],
        Field(
            default_factory=lambda: ["gitea-orchestra-bot"],
            description="Bot usernames for anti-loop detection",
        ),
    ]
    ORCHESTRA_REQUIRE_APPROVAL: Annotated[
        dict[str, bool],
        Field(
            default_factory=lambda: {
                "architect": True,
                "coder": True,
                "devops": True,
                "reviewer": False,
                "security": False,
            },
            description="Require human approval per role",
        ),
    ]
    ORCHESTRA_SANDBOX_BASE_PATH: Annotated[
        str,
        Field(
            default_factory=lambda: f"{tempfile.gettempdir()}/orchestra-sandbox",
            description="Base path for sandbox workspaces",
        ),
    ]
    ORCHESTRA_SANDBOX_TTL_DAYS: Annotated[
        int,
        Field(
            default=7,
            description="TTL in days for abandoned sandbox workspaces",
        ),
    ]
    ORCHESTRA_STATE_PATH: Annotated[
        str,
        Field(
            default="/tmp/orchestra-state",
            description="Path for file-based workflow state",
        ),
    ]
    ORCHESTRA_DOCS_PATH: Annotated[
        str,
        Field(
            default="docs",
            description="Path for architecture/usecase documentation",
        ),
    ]
    ORCHESTRA_CLAUDE_PROMPTS_PATH: Annotated[
        str,
        Field(
            default=".claude/prompts",
            description="Path for role system prompt files",
        ),
    ]
    ORCHESTRA_MAX_CONCURRENT_JOBS: Annotated[
        int,
        Field(
            default=3,
            description="Maximum concurrent workflow jobs",
        ),
    ]
    ORCHESTRA_JOB_TIMEOUT_SECONDS: Annotated[
        int,
        Field(
            default=1800,
            description="Timeout per job in seconds (30 min)",
        ),
    ]

    # Validators
    @field_validator("GITEA_URL")
    @classmethod
    def validate_gitea_url(cls, v: str) -> str:
        """Validate Gitea URL is a valid HTTP/HTTPS URL."""
        if not v.startswith(_URL_PREFIXES):
            raise SettingsValidationError(_MSG_GITEA_URL)
        return v

    @field_validator("GITEA_ROOT_URL")
    @classmethod
    def validate_gitea_root_url(cls, v: str) -> str:
        """Validate Gitea root URL is a valid HTTP/HTTPS URL with trailing slash."""
        if not v.startswith(_URL_PREFIXES) or not v.endswith("/"):
            raise SettingsValidationError(_MSG_GITEA_ROOT_URL)
        return v

    @field_validator("GITEA_WEBHOOK_SECRET")
    @classmethod
    def validate_webhook_secret(cls, v: str) -> str:
        """Validate webhook secret has minimum length."""
        if len(v) < _MIN_WEBHOOK_SECRET_LENGTH:
            raise SettingsValidationError(_MSG_WEBHOOK_SECRET)
        return v

    @field_validator("GITEA_RUNNER_TOKEN")
    @classmethod
    def validate_runner_token(cls, v: str) -> str:
        """Validate runner token has minimum length."""
        if len(v) < _MIN_RUNNER_TOKEN_LENGTH:
            raise SettingsValidationError(_MSG_RUNNER_TOKEN)
        return v

    @field_validator("ANTHROPIC_API_KEY")
    @classmethod
    def validate_anthropic_key(cls, v: str) -> str:
        """Validate Anthropic API key is not empty unless using custom proxy."""
        # Note: The actual check for ANTHROPIC_AUTH_TOKEN is done in model_validator
        return v

    @model_validator(mode="after")
    def validate_anthropic_auth(self) -> Settings:
        """Validate that either ANTHROPIC_API_KEY or ANTHROPIC_AUTH_TOKEN is provided."""
        if not self.ANTHROPIC_API_KEY and not self.ANTHROPIC_AUTH_TOKEN:
            raise SettingsValidationError(_MSG_ANTHROPIC_KEY)
        return self

    @field_validator("REDIS_URL")
    @classmethod
    def validate_redis_url(cls, v: str) -> str:
        """Validate Redis URL format."""
        if not v.startswith(_REDIS_URL_PREFIXES):
            raise SettingsValidationError(_MSG_REDIS_URL)
        return v

    @field_validator("RUNNER_PORT")
    @classmethod
    def validate_runner_port(cls, v: int) -> int:
        """Validate runner port range."""
        if not _MIN_PORT <= v <= _MAX_PORT:
            raise SettingsValidationError(_MSG_RUNNER_PORT)
        return v

    @field_validator("GITEA_HTTP_PORT", "GITEA_SSH_PORT")
    @classmethod
    def validate_gitea_ports(cls, v: int) -> int:
        """Validate Gitea port range."""
        if not _MIN_PORT <= v <= _MAX_PORT:
            raise SettingsValidationError(_MSG_RUNNER_PORT)
        return v

    @field_validator("LOG_LEVEL")
    @classmethod
    def validate_log_level(cls, v: str) -> str:
        """Validate log level."""
        upper_v = v.upper()
        if upper_v not in _VALID_LOG_LEVELS:
            raise SettingsValidationError(
                _MSG_LOG_LEVEL + " " + ", ".join(sorted(_VALID_LOG_LEVELS))
            )
        return upper_v

    @field_validator("SANDBOX_RUNTIME")
    @classmethod
    def validate_sandbox_runtime(cls, v: str) -> str:
        """Validate sandbox runtime."""
        if v not in _VALID_SANDBOX_RUNTIMES:
            raise SettingsValidationError(
                _MSG_SANDBOX_RUNTIME + " " + ", ".join(sorted(_VALID_SANDBOX_RUNTIMES))
            )
        return v

    @field_validator("SANDBOX_TIMEOUT")
    @classmethod
    def validate_sandbox_timeout(cls, v: int) -> int:
        """Validate sandbox timeout range."""
        if not _MIN_SANDBOX_TIMEOUT <= v <= _MAX_SANDBOX_TIMEOUT:
            raise SettingsValidationError(_MSG_SBX_TIMEOUT)
        return v

    @field_validator("SANDBOX_CPUS")
    @classmethod
    def validate_sandbox_cpus(cls, v: float) -> float:
        """Validate sandbox CPU limit range."""
        if not _MIN_SANDBOX_CPUS <= v <= _MAX_SANDBOX_CPUS:
            raise SettingsValidationError(_MSG_SBX_CPUS)
        return v

    @field_validator("WEBHOOK_PATH")
    @classmethod
    def validate_webhook_path(cls, v: str) -> str:
        """Validate webhook path starts with '/'."""
        if not v.startswith("/"):
            raise SettingsValidationError(_MSG_WEBHOOK_PATH)
        return v

    @field_validator("MAX_CONCURRENT_JOBS")
    @classmethod
    def validate_max_concurrent_jobs(cls, v: int) -> int:
        """Validate max concurrent jobs range."""
        if not _MIN_CONCURRENT_JOBS <= v <= _MAX_CONCURRENT_JOBS:
            raise SettingsValidationError(_MSG_MAX_JOBS)
        return v

    @field_validator("JOB_TIMEOUT_SECONDS")
    @classmethod
    def validate_job_timeout(cls, v: int) -> int:
        """Validate job timeout range."""
        if not _MIN_JOB_TIMEOUT <= v <= _MAX_JOB_TIMEOUT:
            raise SettingsValidationError(_MSG_JOB_TIMEOUT)
        return v

    @field_validator("MAX_RETRIES")
    @classmethod
    def validate_max_retries(cls, v: int) -> int:
        """Validate max retries range."""
        if not _MIN_RETRIES <= v <= _MAX_RETRIES:
            raise SettingsValidationError(_MSG_MAX_RETRIES)
        return v

    @field_validator("RETRY_DELAY_SECONDS")
    @classmethod
    def validate_retry_delay(cls, v: float) -> float:
        """Validate retry delay range."""
        if not _MIN_RETRY_DELAY <= v <= _MAX_RETRY_DELAY:
            raise SettingsValidationError(_MSG_RETRY_DELAY)
        return v

    @field_validator("LOG_FORMAT")
    @classmethod
    def validate_log_format(cls, v: str) -> str:
        """Validate log format."""
        if v not in _VALID_LOG_FORMATS:
            raise SettingsValidationError(
                _MSG_LOG_FORMAT + " " + ", ".join(sorted(_VALID_LOG_FORMATS))
            )
        return v

    @field_validator("ORCHESTRA_SANDBOX_TTL_DAYS")
    @classmethod
    def validate_orchestra_sandbox_ttl(cls, v: int) -> int:
        """Validate sandbox TTL is positive."""
        if v < _ORCHESTRA_MIN_SANDBOX_TTL_DAYS:
            raise SettingsValidationError(_MSG_ORCHESTRA_SANDBOX_TTL)
        return v

    @field_validator("ORCHESTRA_MAX_CONCURRENT_JOBS")
    @classmethod
    def validate_orchestra_max_jobs(cls, v: int) -> int:
        """Validate max concurrent jobs range."""
        if not _ORCHESTRA_MIN_MAX_JOBS <= v <= _ORCHESTRA_MAX_MAX_JOBS:
            raise SettingsValidationError(_MSG_ORCHESTRA_MAX_JOBS)
        return v

    @field_validator("ORCHESTRA_JOB_TIMEOUT_SECONDS")
    @classmethod
    def validate_orchestra_job_timeout(cls, v: int) -> int:
        """Validate job timeout range."""
        if not _ORCHESTRA_MIN_JOB_TIMEOUT <= v <= _ORCHESTRA_MAX_JOB_TIMEOUT:
            raise SettingsValidationError(_MSG_ORCHESTRA_JOB_TIMEOUT)
        return v

    @field_validator("ORCHESTRA_REQUIRE_APPROVAL")
    @classmethod
    def validate_orchestra_require_approval(cls, v: dict[str, bool]) -> dict[str, bool]:
        """Validate require_approval has all required roles."""
        if not _ORCHESTRA_REQUIRED_ROLES.issubset(v.keys()):
            missing = _ORCHESTRA_REQUIRED_ROLES - v.keys()
            raise SettingsValidationError(_MSG_ORCHESTRA_REQUIRE_APPROVAL_DETAIL + str(missing))
        return v

    @property
    def GITEA_TOKEN(self) -> str:
        """Backward compatibility property for GITEA_TOKEN.

        Returns GITEA_RUNNER_TOKEN for legacy code compatibility.
        """
        return self.GITEA_RUNNER_TOKEN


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

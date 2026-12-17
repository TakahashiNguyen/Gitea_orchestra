"""Configuration management for Gitea Orchestra."""

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Gitea Configuration
    gitea_host: str = Field(
        default="http://localhost:3000",
        description="Gitea server URL",
    )
    gitea_token: str = Field(
        default="",
        description="Gitea personal access token",
        validation_alias="GITEA_RUNNER_TOKEN",
    )
    gitea_mcp_scopes: str = Field(
        default="issue,pull_request",
        description="MCP Gitea scopes",
    )

    # Claude SDK Configuration
    anthropic_api_key: str = Field(
        default="",
        description="Anthropic API key for Claude SDK",
    )
    claude_model: str = Field(
        default="claude-sonnet-5-5",
        description="Claude model to use",
    )
    claude_max_tokens: int = Field(
        default=4096,
        description="Max tokens for Claude responses",
    )

    # Agent Configuration
    agent_poll_interval: int = Field(
        default=30,
        description="Seconds between issue polling",
    )
    agent_max_retries: int = Field(
        default=3,
        description="Max retries for failed operations",
    )
    agent_branch_prefix: str = Field(
        default="ai-proposal/",
        description="Prefix for AI-created branches",
    )

    # Playwright/E2E Configuration
    playwright_headless: bool = Field(
        default=True,
        description="Run Playwright in headless mode",
    )
    playwright_timeout: int = Field(
        default=30000,
        description="Playwright default timeout in ms",
    )
    gitea_admin_user: str = Field(
        default="gitea_admin",
        description="Gitea admin username for tests",
    )
    gitea_admin_password: str = Field(
        default="gitea_admin",
        description="Gitea admin password for tests",
    )


settings = Settings()

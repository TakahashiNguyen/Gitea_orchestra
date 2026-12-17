"""Env file management for the setup TUI."""

from __future__ import annotations

import secrets
from pathlib import Path
from typing import Final


class EnvManager:
    """Reads and updates KEY=VALUE pairs in an env file."""

    # Keys written by older versions of this TUI that Settings(extra="forbid") rejects
    # or that are superseded (ANTHROPIC_AUTH_TOKEN replaced by the apiKeyHelper hook).
    LEGACY_ENV_KEYS: Final[tuple[str, ...]] = (
        "GITEA_RUNNER_URL",
        "GITEA_ADMIN_USER",
        "GITEA_ADMIN_EMAIL",
        "GITEA_ADMIN_PASSWORD",
        "GITEA_TOKEN_NAME",
        "RUNNER_URL",
        "MCP_GITEA_HOST",
        "ANTHROPIC_AUTH_TOKEN",
    )

    def __init__(self, env_file: Path) -> None:
        """Create a manager bound to one env file.

        Args:
            env_file: Path to the .env file.
        """
        self._env_file = env_file

    def read(self) -> dict[str, str]:
        """Read KEY=VALUE pairs from the env file.

        Returns:
            Mapping of keys to values; comments and blank lines are ignored.
        """
        values: dict[str, str] = {}
        if not self._env_file.exists():
            return values
        for line in self._env_file.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            key, value = stripped.split("=", 1)
            values[key.strip()] = value.strip()
        return values

    def write(self, pairs: dict[str, str], remove: tuple[str, ...] = ()) -> None:
        """Replace or append KEY=VALUE lines in the env file.

        Args:
            pairs: Key/value pairs to write.
            remove: Keys whose existing lines should be dropped first.
        """
        lines = (
            self._env_file.read_text(encoding="utf-8").splitlines()
            if self._env_file.exists()
            else []
        )
        if remove:
            lines = [line for line in lines if not any(line.startswith(f"{key}=") for key in remove)]
        for key, value in pairs.items():
            replaced = False
            for i, line in enumerate(lines):
                if line.startswith(f"{key}="):
                    lines[i] = f"{key}={value}"
                    replaced = True
                    break
            if not replaced:
                lines.append(f"{key}={value}")
        self._env_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"  .env updated: {', '.join(sorted(pairs))}")

    @staticmethod
    def _new_secret(existing: str, min_length: int) -> str:
        """Reuse an existing secret when valid, otherwise generate a new one.

        Args:
            existing: Current value from .env (may be empty).
            min_length: Minimum accepted length.

        Returns:
            A secret of at least ``min_length`` characters.
        """
        return existing if len(existing) >= min_length else secrets.token_hex(32)


    def prepare_values(
        self,
        gitea_port: int,
        gitea_url: str,
        anthropic_base_url: str | None = None,
        anthropic_api_key_helper: str | None = None,
        mcp_gitea_token: str | None = None,
        mcp_scopes: str = "issue,pull_request",
        runner_port: int = 5647,
        webhook_secret: str = "",
    ) -> dict[str, str]:
        """Build the .env values needed by docker compose and Settings.

        Args:
            gitea_port: Host port Gitea is published on.
            gitea_url: Gitea base URL (e.g., http://localhost:3000).
            anthropic_base_url: Optional custom Anthropic API base URL.
            anthropic_api_key_helper: Shell command the CLI runs to fetch the API key.
            mcp_gitea_token: Optional gitea-mcp access token.
            mcp_scopes: Comma-separated list of MCP tool scopes.
            runner_port: Host port Runner is published on.
            webhook_secret: Webhook secret for HMAC verification.

        Returns:
            KEY=VALUE pairs to write to the env file.
        """
        existing = self.read()
        root_url = f"{gitea_url}/"
        values: dict[str, str] = {
            "GITEA_HTTP_PORT": str(gitea_port),
            "GITEA_ROOT_URL": root_url,
            "GITEA_SECRET_KEY": self._new_secret(existing.get("GITEA_SECRET_KEY", ""), 32),
            "GITEA_INTERNAL_TOKEN": self._new_secret(
                existing.get("GITEA_INTERNAL_TOKEN", ""), 32
            ),
            "GITEA_WEBHOOK_SECRET": webhook_secret or self._new_secret(
                existing.get("GITEA_WEBHOOK_SECRET", ""), 32
            ),
            "RUNNER_PORT": str(runner_port),
            "LOG_LEVEL": existing.get("LOG_LEVEL") or "INFO",
        }
        if anthropic_base_url:
            values["ANTHROPIC_BASE_URL"] = anthropic_base_url
        if anthropic_api_key_helper:
            values["ANTHROPIC_API_KEY_HELPER"] = anthropic_api_key_helper
        if mcp_gitea_token:
            values["MCP_GITEA_TOKEN"] = mcp_gitea_token
            values["MCP_GITEA_SCOPES"] = mcp_scopes
        return values

"""TUI configuration parsing and prompt collection."""

from __future__ import annotations

import argparse
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from .env import EnvManager
from .prompts import _ask, _ask_int, _ask_secret

PROJECT_ROOT: Final[Path] = Path(__file__).resolve().parent.parent.parent
COMPOSE_FILE: Final[Path] = PROJECT_ROOT / "docker-compose.yml"
DEFAULT_GITEA_PORT: Final[int] = 3000
DEFAULT_GITEA_SSH_PORT: Final[int] = 22
DEFAULT_RUNNER_PORT: Final[int] = 5678


@dataclass(frozen=True)
class TuiConfig:
    """Resolved setup configuration (secrets are written to .env, not kept here)."""

    gitea_url: str
    gitea_port: int
    gitea_ssh_port: int
    admin_user: str
    admin_password: str
    admin_email: str
    token_name: str
    anthropic_base_url: str | None
    anthropic_auth_token: str | None
    mcp_gitea_token: str | None
    mcp_scopes: str
    runner_port: int
    runner_url: str
    webhook_secret: str
    env_file: Path
    compose_file: Path
    do_restart: bool
    auto_yes: bool
    allow_reset: bool
    template_repo_name: str | None
    template_repo_desc: str | None
    template_repo_owner: str | None

    @staticmethod
    def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
        """Parse CLI params; each one overrides the matching prompt.

        Args:
            argv: Argument list (None = sys.argv).

        Returns:
            Parsed argument namespace.
        """
        parser = argparse.ArgumentParser(
            description="Set up a fresh Gitea + Orchestra runner, or pass params to skip prompts."
        )
        parser.add_argument("--gitea-port", default=None, help="Gitea HTTP host port")
        parser.add_argument("--gitea-ssh-port", default=None, help="Gitea SSH host port")
        parser.add_argument("--admin-user", default=None, help="Gitea admin username")
        parser.add_argument("--admin-password", default=None, help="Gitea admin password")
        parser.add_argument("--admin-email", default=None, help="Gitea admin email")
        parser.add_argument("--token-name", default=None, help="Runner token name")
        parser.add_argument("--runner-port", default=None, help="Runner HTTP host port")
        parser.add_argument(
            "--webhook-secret", default=None, help="Webhook secret for HMAC verification"
        )
        parser.add_argument("--anthropic-base-url", default=None, help="Custom Anthropic API base URL")
        parser.add_argument(
            "--anthropic-auth-token",
            default=None,
            help="Auth token for custom LLM proxy (Authorization header)",
        )
        parser.add_argument("--mcp-token", default=None, help="gitea-mcp access token")
        parser.add_argument(
            "--mcp-scopes",
            default=None,
            help="Comma-separated list of tool scopes (default: issue,pull_request)",
        )
        parser.add_argument("--env-file", default=None, help="Env file to update")
        parser.add_argument(
            "--yes",
            action="store_true",
            help="Answer every prompt with its default (fully unattended)",
        )
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Delete an existing compose project and its volumes without prompting",
        )
        parser.add_argument(
            "--no-restart",
            dest="restart",
            action="store_false",
            help="Leave docker compose untouched (services are assumed to be running)",
        )
        parser.add_argument(
            "--template-repo-name", default=None, help="Template repository name (e.g., web-calendar)"
        )
        parser.add_argument(
            "--template-repo-desc", default=None, help="Template repository description"
        )
        parser.add_argument(
            "--template-repo-owner", default=None, help="Template repository owner (org/user)"
        )
        return parser.parse_args(argv)

    @staticmethod
    def collect_config(args: argparse.Namespace) -> "TuiConfig":
        """Prompt for all setup values, using CLI params in place of prompts.

        Args:
            args: Parsed CLI arguments (None values fall back to prompts/env).

        Returns:
            Filled TuiConfig.
        """
        assume = args.yes
        print("=" * 70)
        print("  Gitea + Orchestra Setup (fresh instance)")
        print("=" * 70)

        gitea_port_default = int(args.gitea_port or os.getenv("GITEA_HTTP_PORT", DEFAULT_GITEA_PORT))
        gitea_port = _ask_int("Gitea HTTP port (host)", gitea_port_default, assume)
        gitea_ssh_port_default = int(
            args.gitea_ssh_port or os.getenv("GITEA_SSH_PORT", DEFAULT_GITEA_SSH_PORT)
        )
        gitea_ssh_port = _ask_int("Gitea SSH port (host)", gitea_ssh_port_default, assume)
        gitea_url = f"http://localhost:{gitea_port}"

        admin_user = _ask(
            "Gitea admin username",
            args.admin_user or os.getenv("GITEA_ADMIN_USER", "gitea_admin"),
            assume,
        )
        admin_password = _ask_secret(
            "Gitea admin password",
            args.admin_password or os.getenv("GITEA_ADMIN_PASSWORD", "admin123"),
            assume,
        )
        admin_email = _ask(
            "Gitea admin email",
            args.admin_email or os.getenv("GITEA_ADMIN_EMAIL", "admin@example.com"),
            assume,
        )
        token_name = _ask(
            "Runner token name",
            args.token_name or os.getenv("GITEA_TOKEN_NAME", "ai-orchestra-runner"),
            assume,
        )

        # Read existing values from .env so they can be reused as defaults.
        existing = EnvManager(PROJECT_ROOT / ".env").read()

        # Runner configuration
        runner_port_default = int(
            args.runner_port or os.getenv("RUNNER_PORT", str(DEFAULT_RUNNER_PORT))
        )
        runner_port = _ask_int("Runner HTTP port (host)", runner_port_default, assume)
        # Runner runs in-process on the host (no Docker container), so Gitea must
        # reach it via host.docker.internal from inside the container.
        runner_url = f"http://host.docker.internal:{runner_port}"

        # Webhook secret
        webhook_secret = (
            _ask_secret(
                "Webhook secret (for HMAC verification)",
                args.webhook_secret or existing.get("GITEA_WEBHOOK_SECRET", ""),
                assume,
            )
            or os.urandom(32).hex()
        )

        # Read existing Anthropic values from .env so they can be reused as defaults.
        anthropic_base_url: str | None
        anthropic_auth_token: str | None
        if args.anthropic_base_url is not None:
            anthropic_base_url = args.anthropic_base_url
        else:
            anthropic_base_url = (
                _ask(
                    "Anthropic base URL (optional, e.g. https://api.anthropic.com)",
                    existing.get("ANTHROPIC_BASE_URL", ""),
                    assume,
                )
                or None
            )
        if args.anthropic_auth_token is not None:
            anthropic_auth_token = args.anthropic_auth_token
        else:
            anthropic_auth_token = (
                _ask_secret(
                    "Anthropic auth token for custom proxy (optional, sent as Authorization header)",
                    existing.get("ANTHROPIC_AUTH_TOKEN", ""),
                    assume,
                )
                or None
            )

        # NEW: gitea-mcp configuration (Model Context Protocol bridge for Gitea)
        # Default scopes are issue,pull_request, but user can override via --mcp-scopes
        mcp_scopes_default = "issue,pull_request"
        if args.mcp_scopes is not None:
            mcp_scopes = args.mcp_scopes
        else:
            # Check existing env, then default
            mcp_scopes_default_from_env = existing.get("MCP_GITEA_SCOPES", mcp_scopes_default)
            mcp_scopes = (
                _ask(
                    "MCP tool scopes (comma-separated, e.g. issue,pull_request)",
                    mcp_scopes_default_from_env,
                    assume,
                )
                or mcp_scopes_default
            )

        mcp_gitea_token: str | None
        if args.mcp_token is not None:
            mcp_gitea_token = args.mcp_token
        else:
            # Blank means the TUI auto-creates a dedicated gitea-mcp token (no
            # auto-sharing with the runner token).
            mcp_gitea_token_default = existing.get("MCP_GITEA_TOKEN", "")
            mcp_gitea_token = (
                _ask_secret(
                    "gitea-mcp access token (blank = auto-created via the Gitea API)",
                    mcp_gitea_token_default,
                    assume,
                )
                or None
            )

        env_file = Path(args.env_file) if args.env_file else PROJECT_ROOT / ".env"

        print("\n" + "=" * 70)
        print("  Configuration")
        print("=" * 70)
        print(f"  Gitea URL:      {gitea_url}")
        print(f"  Admin user:     {admin_user}")
        print(f"  Admin email:    {admin_email}")
        print(f"  Token name:     {token_name}")
        print(f"  Runner URL:     {runner_url}")
        if anthropic_base_url:
            print(f"  Anthropic URL:  {anthropic_base_url}")
        if anthropic_auth_token:
            print(f"  Anthropic auth token:  {len(anthropic_auth_token)} chars")
        if mcp_gitea_token:
            print(f"  MCP token:      {len(mcp_gitea_token)} chars")
        print(f"  Env file:       {env_file}")
        print("=" * 70)

        return TuiConfig(
            gitea_url=gitea_url,
            gitea_port=gitea_port,
            gitea_ssh_port=gitea_ssh_port,
            admin_user=admin_user,
            admin_password=admin_password,
            admin_email=admin_email,
            token_name=token_name,
            anthropic_base_url=anthropic_base_url,
            anthropic_auth_token=anthropic_auth_token,
            mcp_gitea_token=mcp_gitea_token,
            mcp_scopes=mcp_scopes,
            runner_port=runner_port,
            runner_url=runner_url,
            webhook_secret=webhook_secret,
            env_file=env_file,
            compose_file=COMPOSE_FILE,
            do_restart=args.restart,
            auto_yes=args.yes,
            allow_reset=args.reset,
            template_repo_name=args.template_repo_name,
            template_repo_desc=args.template_repo_desc,
            template_repo_owner=args.template_repo_owner,
        )

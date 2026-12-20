"""Interactive TUI to set up a fresh Gitea instance plus the Orchestra runner.

Flow:
1. Detect an existing compose project for this repository (even one started from
   a stale checkout path) and offer to tear it down together with its volumes.
2. Write the required secrets (plus optional Anthropic base URL / auth token)
   to .env (existing valid values are reused).
3. Start Gitea and wait for it, sign up the first admin user via Playwright
   (the first sign-up is auto-promoted to site admin), and create the runner
   access token through the Gitea API.
4. Store the token, start the runner, and verify the token and the runner's
   /healthz + /readyz endpoints.
5. Register gitea-mcp with Claude Code, register the system webhook, and
   create the template repository (webhook + branch protection on main +
   archived so it cannot be edited directly).
6. Optionally create new repos from the template.

Usage:
    python scripts/orchestra_setup_tui.py                       # interactive
    python scripts/orchestra_setup_tui.py --yes                 # unattended
    python scripts/orchestra_setup_tui.py --yes --reset         # unattended reset
    python scripts/orchestra_setup_tui.py --help                # all params

Any value can be passed as a CLI param to skip the matching prompt, including
--anthropic-base-url and --anthropic-auth-token.
--yes skips prompts but never deletes volumes unless --reset is also given.
--no-restart leaves docker compose untouched (bootstrap/verify only).
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Final

# Allow both `python scripts/orchestra_setup_tui.py` (sys.path[0]=scripts) and
# `import scripts.orchestra_setup_tui` (project root on path) to find the tui package.
# The sys.path modification must come before local imports to avoid E402.
PROJECT_ROOT: Final[Path] = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Local imports after sys.path modification (E402 is expected here)
from scripts.tui.auth import GiteaAuth  # noqa: E402
from scripts.tui.config import TuiConfig  # noqa: E402

parse_args = TuiConfig.parse_args
collect_config = TuiConfig.collect_config
from scripts.tui.docker import DockerManager  # noqa: E402
from scripts.tui.env import EnvManager  # noqa: E402
from scripts.tui.repository import GiteaRepository  # noqa: E402
from scripts.tui.runner import RunnerManager  # noqa: E402
from scripts.tui.webhook import GiteaWebhook  # noqa: E402

GITEA_SERVICE = "gitea"
RUNNER_SERVICE = "ai-orchestra-runner"


class OrchestraSetupTUI:
    """Orchestrates the Gitea + Orchestra setup TUI flow."""

    def __init__(self, cfg: TuiConfig) -> None:
        """Create a setup TUI instance.

        Args:
            cfg: Resolved setup configuration.
        """
        self._cfg = cfg
        self._docker = DockerManager(cfg.compose_file)
        self._env = EnvManager(cfg.env_file)
        self._auth = GiteaAuth(cfg.gitea_url, cfg.admin_user, cfg.admin_password, cfg.token_name)
        self._webhook = GiteaWebhook(cfg.gitea_url, cfg.admin_user, cfg.admin_password)
        self._repo_mgr = GiteaRepository(cfg.gitea_url, cfg.admin_user, cfg.admin_password)
        self._runner = RunnerManager(self._docker)

    async def write_env_and_start_gitea(self) -> None:
        """Write environment and start Gitea."""
        print("\nStep 2/9 — Writing environment secrets")
        self._env.write(
            self._env.prepare_values(
                self._cfg.gitea_port,
                self._cfg.gitea_ssh_port,
                self._cfg.gitea_url,
                self._cfg.anthropic_base_url,
                self._cfg.anthropic_auth_token,
                self._cfg.mcp_gitea_token,
                self._cfg.mcp_scopes,
                self._cfg.runner_port,
                self._cfg.webhook_secret,
            ),
        )

        print("\nStep 3/9 — Starting Gitea")
        if self._cfg.do_restart:
            self._docker.up_service(GITEA_SERVICE)
        await RunnerManager.wait_for_gitea(self._cfg.gitea_url)
        print("  Gitea is up")

    async def bootstrap_admin_and_runner(self) -> str:
        """Bootstrap admin user and runner token.

        Returns:
            The runner access token.
        """
        print(f"\nStep 4/9 — Bootstrapping admin '{self._cfg.admin_user}' and runner token")
        await self._auth.signup_admin_if_missing(self._cfg.admin_email)
        token = await self._auth.create_runner_token(
            recreate_on_conflict=self._cfg.do_restart
        )
        self._env.write({"GITEA_RUNNER_TOKEN": token})
        return token

    async def start_runner(self) -> tuple[bool, bool]:
        """Start the runner service.

        The Orchestra runner runs in-process on the host (no Docker container),
        so this step only probes the host port. If a runner container exists in
        compose, start it; otherwise skip and probe localhost directly.

        Returns:
            Tuple of (health_ok, ready_ok).
        """
        print("\nStep 5/9 — Starting the runner")
        if self._cfg.do_restart and self._runner_service_exists():
            print("  (starting runner container via compose)")
            self._docker.up_service(RUNNER_SERVICE)
        else:
            print("  Runner runs in-process on host — skipping compose start")
        health, ready = await self._runner.wait_ready()
        print(f"  runner /healthz: {'OK' if health else 'not ready'}")
        print(f"  runner /readyz:  {'OK' if ready else 'not ready'}")
        return health, ready

    def _runner_service_exists(self) -> bool:
        """Check whether the runner service is defined in docker-compose."""
        try:
            compose_text = self._cfg.compose_file.read_text(encoding="utf-8")
            return f"{RUNNER_SERVICE}:" in compose_text
        except Exception:
            return False

    async def register_mcp(self) -> None:
        """Register gitea-mcp with Claude Code."""
        print("\nStep 6/9 — Registering gitea-mcp with Claude Code")
        mcp_token = self._cfg.mcp_gitea_token
        if not mcp_token:
            mcp_token = await self._auth.create_mcp_token(
                recreate_on_conflict=self._cfg.do_restart
            )
            self._env.write(
                {"MCP_GITEA_TOKEN": mcp_token, "MCP_GITEA_SCOPES": self._cfg.mcp_scopes}
            )
            print(f"  Auto-created gitea-mcp token ({len(mcp_token)} chars)")
        print(
            f"  Registering gitea-mcp with host={self._cfg.gitea_url} "
            f"and token ({len(mcp_token)} chars)"
        )
        mcp_ok = RunnerManager.register_gitea_mcp(
            self._cfg.gitea_url, mcp_token, self._cfg.mcp_scopes
        )
        if mcp_ok:
            print("  gitea-mcp: Registered with Claude Code")

    async def register_webhook(self) -> None:
        """Register system webhook."""
        print("\nStep 7/9 — Registering system webhook")
        if self._cfg.do_restart:
            try:
                result = await self._webhook.create_system_webhook(
                    self._cfg.runner_url, self._cfg.webhook_secret, use_internal_network=True
                )
                print(f"  System webhook registered: {result.get('id')}")
            except Exception as e:
                print(f"  Warning: Failed to register system webhook: {e}")
        else:
            print("  Skipping webhook registration (--no-restart)")

    async def create_template_repo(self) -> None:
        """Create template repository with webhook + branch protection + archive."""
        if self._cfg.template_repo_name:
            print(f"\nStep 8/9 — Creating template repository '{self._cfg.template_repo_name}'")
            if self._cfg.do_restart:
                try:
                    owner = self._cfg.template_repo_owner or self._cfg.admin_user
                    desc = self._cfg.template_repo_desc or "Template repository for AI Orchestra"
                    await self._repo_mgr.create_template_repo(
                        owner=owner,
                        repo=self._cfg.template_repo_name,
                        description=desc,
                        runner_url=self._cfg.runner_url,
                        secret=self._cfg.webhook_secret,
                        private=False,
                        recreate_on_conflict=self._cfg.do_restart,
                        webhook=self._webhook,
                    )
                    print(
                        f"  Template repository {owner}/{self._cfg.template_repo_name} "
                        f"created with webhook"
                    )
                except Exception as e:
                    print(f"  Warning: Failed to create template repository: {e}")
            else:
                print("  Skipping template repo creation (--no-restart)")
        else:
            print("\nStep 8/9 — Skipping template repository creation (not specified)")

    async def run_steps(self) -> tuple[bool, bool]:
        """Write .env, start Gitea and the runner, bootstrap and verify.

        Returns:
            The final (health_ok, ready_ok) pair for the runner.
        """
        await self.write_env_and_start_gitea()
        token = await self.bootstrap_admin_and_runner()
        health, ready = await self.start_runner()
        await self.register_mcp()
        await self.register_webhook()
        await self.create_template_repo()

        print("\nStep 9/9 — Verifying access token")
        await self._auth.verify_token(token)
        print("  Token verified against Gitea API")
        RunnerManager.check_claude_cli(self._cfg.auto_yes)
        return health, ready

    async def run(self) -> int:
        """Run the interactive setup flow.

        Returns:
            Exit code (0 = ready, 1 = failed/aborted).
        """
        print("\nStep 1/7 — Existing deployment check")
        if self._cfg.do_restart:
            if not self._docker.handle_existing_deployment(
                self._cfg.auto_yes, self._cfg.allow_reset
            ):
                print("  Setup cancelled")
                return 1
        else:
            print("  --no-restart: docker compose will not be touched")

        try:
            health, ready = await self.run_steps()
        except Exception as exc:
            print(f"\n  FAILED: {exc}")
            return 1

        if not (health and ready):
            print("\nNot ready yet — see the checks above. Re-run the TUI once fixed.")
            return 1

        print("\n" + "=" * 70)
        print(f"  READY: Gitea {self._cfg.gitea_url}")
        print("  gitea-mcp: Registered with Claude Code")
        print("=" * 70)
        return 0

    @staticmethod
    async def main_entry(args: argparse.Namespace) -> int:
        """Run the interactive setup flow.

        Args:
            args: Parsed CLI arguments.

        Returns:
            Exit code (0 = ready, 1 = failed/aborted).
        """
        cfg = collect_config(args)
        tui = OrchestraSetupTUI(cfg)
        return await tui.run()


if __name__ == "__main__":
    import argparse

    sys.exit(asyncio.run(OrchestraSetupTUI.main_entry(parse_args())))

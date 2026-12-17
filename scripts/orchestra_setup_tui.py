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
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    import argparse

# Allow both `python scripts/orchestra_setup_tui.py` (sys.path[0]=scripts) and
# `import scripts.orchestra_setup_tui` (project root on path) to find the tui package.
# The sys.path modification must come before local imports to avoid E402.
PROJECT_ROOT: Final[Path] = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Local imports after sys.path modification (E402 is expected here)
from scripts.tui.config import TuiConfig, collect_config, parse_args  # noqa: E402
from scripts.tui.docker import DockerManager  # noqa: E402
from scripts.tui.env import EnvManager  # noqa: E402
from scripts.tui.gitea import GiteaBootstrap  # noqa: E402
from scripts.tui.runner import RunnerManager  # noqa: E402

GITEA_SERVICE = "gitea"
RUNNER_SERVICE = "ai-orchestra-runner"


async def _run_steps(cfg: TuiConfig) -> tuple[bool, bool]:
    """Write .env, start Gitea and the runner, bootstrap and verify.

    Args:
        cfg: TUI configuration.

    Returns:
        The final (health_ok, ready_ok) pair for the runner.
    """
    docker = DockerManager(cfg.compose_file)
    env = EnvManager(cfg.env_file)
    gitea = GiteaBootstrap(cfg.gitea_url, cfg.admin_user, cfg.admin_password, cfg.token_name)
    runner = RunnerManager(docker)

    print("\nStep 2/8 — Writing environment secrets")
    env.write(
        env.prepare_values(
            cfg.gitea_port,
            cfg.gitea_url,
            cfg.anthropic_base_url,
            cfg.anthropic_api_key_helper,
            cfg.mcp_gitea_token,
            cfg.mcp_scopes,
            cfg.runner_port,
            cfg.webhook_secret,
        ),
        remove=env.LEGACY_ENV_KEYS,
    )

    print("\nStep 3/8 — Starting Gitea")
    if cfg.do_restart:
        docker.up_service(GITEA_SERVICE)
    await RunnerManager.wait_for_gitea(cfg.gitea_url)
    print("  Gitea is up")

    print(f"\nStep 4/8 — Bootstrapping admin '{cfg.admin_user}' and runner token")
    await gitea.signup_admin_if_missing(cfg.admin_email)
    token = await gitea.create_runner_token(recreate_on_conflict=cfg.do_restart)
    env.write({"GITEA_RUNNER_TOKEN": token})

    print("\nStep 5/8 — Starting the runner")
    if cfg.do_restart:
        print("  (first run builds the runner image; this can take a few minutes)")
        docker.up_service(RUNNER_SERVICE)
    health, ready = await runner.wait_ready()
    print(f"  runner /healthz: {'OK' if health else 'not ready'}")
    print(f"  runner /readyz:  {'OK' if ready else 'not ready'}")

    print("\nStep 6/8 — Registering gitea-mcp with Claude Code")
    # MCP always talks to the local Gitea (host == cfg.gitea_url); the token is
    # explicit or auto-created.
    mcp_token = cfg.mcp_gitea_token
    if not mcp_token:
        mcp_token = await gitea.create_mcp_token(recreate_on_conflict=cfg.do_restart)
        env.write({"MCP_GITEA_TOKEN": mcp_token, "MCP_GITEA_SCOPES": cfg.mcp_scopes})
        print(f"  Auto-created gitea-mcp token ({len(mcp_token)} chars)")
    print(f"  Registering gitea-mcp with host={cfg.gitea_url} and token ({len(mcp_token)} chars)")
    mcp_ok = RunnerManager.register_gitea_mcp(cfg.gitea_url, mcp_token, cfg.mcp_scopes)
    if mcp_ok:
        print("  gitea-mcp: Registered with Claude Code")

    print("\nStep 7/8 — Registering system webhook")
    if cfg.do_restart:
        try:
            webhook = await gitea.create_system_webhook(
                cfg.runner_url, cfg.webhook_secret, use_internal_network=True
            )
            print(f"  System webhook registered: {webhook.get('id')}")
        except Exception as e:
            print(f"  Warning: Failed to register system webhook: {e}")
    else:
        print("  Skipping webhook registration (--no-restart)")

    print("\nStep 8/8 — Verifying access token")
    await gitea.verify_token(token)
    print("  Token verified against Gitea API")
    RunnerManager.check_claude_cli(cfg.auto_yes)
    return health, ready


async def main(args: argparse.Namespace) -> int:
    """Run the interactive setup flow.

    Args:
        args: Parsed CLI arguments.

    Returns:
        Exit code (0 = ready, 1 = failed/aborted).
    """
    cfg = collect_config(args)

    print("\nStep 1/7 — Existing deployment check")
    if cfg.do_restart:
        docker = DockerManager(cfg.compose_file)
        if not docker.handle_existing_deployment(cfg.auto_yes, cfg.allow_reset):
            print("  Setup cancelled")
            return 1
    else:
        print("  --no-restart: docker compose will not be touched")

    try:
        health, ready = await _run_steps(cfg)
    except Exception as exc:
        print(f"\n  FAILED: {exc}")
        return 1

    if not (health and ready):
        print("\nNot ready yet — see the checks above. Re-run the TUI once fixed.")
        return 1

    print("\n" + "=" * 70)
    print(f"  READY: Gitea {cfg.gitea_url}")
    print("  gitea-mcp: Registered with Claude Code")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main(parse_args())))

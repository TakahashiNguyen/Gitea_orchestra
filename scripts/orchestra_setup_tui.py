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

    print("\nStep 2/6 — Writing environment secrets")
    env.write(
        env.prepare_values(
            cfg.gitea_port,
            cfg.gitea_ssh_port,
            cfg.gitea_url,
            cfg.anthropic_base_url,
            cfg.anthropic_auth_token,
            cfg.mcp_gitea_token,
            cfg.mcp_scopes,
            cfg.runner_port,
            0,  # runner_host_port - 0 means random
            cfg.webhook_secret,
        ),
    )

    print("\nStep 3/6 — Starting Gitea")
    if cfg.do_restart:
        docker.up_service(GITEA_SERVICE)
    await RunnerManager.wait_for_gitea(cfg.gitea_url)
    print("  Gitea is up")

    print(f"\nStep 4/6 — Bootstrapping admin '{cfg.admin_user}' and runner token")
    await gitea.signup_admin_if_missing(cfg.admin_email)
    token = await gitea.create_runner_token(recreate_on_conflict=cfg.do_restart)
    env.write({"GITEA_RUNNER_TOKEN": token})

    print("\nStep 5/6 — Starting the runner")
    if cfg.do_restart:
        print("  (first run builds the runner image; this can take a few minutes)")
        docker.up_service(RUNNER_SERVICE)
    health, ready = await runner.wait_ready()
    print(f"  runner /healthz: {'OK' if health else 'not ready'}")
    print(f"  runner /readyz:  {'OK' if ready else 'not ready'}")

    print("\nStep 6/6 — Registering gitea-mcp and creating template repository")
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

    if cfg.do_restart:
        try:
            template_repo = await gitea.create_template_repo(
                name="orchestra-template",
                description="Template repository for AI Orchestra projects with webhook pre-configured",
                runner_url=cfg.runner_url,
                secret=cfg.webhook_secret,
                recreate_on_conflict=True,
            )
            print(f"  Template repository created: {template_repo.get('html_url')}")
        except Exception as e:
            print(f"  Warning: Failed to create template repository: {e}")
    else:
        print("  Skipping template repository creation (--no-restart)")

    print("\n  Verifying access token")
    await gitea.verify_token(token)
    print("  Token verified against Gitea API")
    RunnerManager.check_claude_cli(cfg.auto_yes)

    # Post-setup verification (always run)
    print("\n  Post-setup verification")
    await _verify_setup(cfg, docker, gitea)

    return health, ready


async def _verify_setup(cfg: TuiConfig, docker: DockerManager, gitea: GiteaBootstrap) -> None:
    """Run post-setup verification checks.

    Args:
        cfg: TUI configuration.
        docker: Docker manager.
        gitea: Gitea bootstrap instance.
    """
    import base64

    import httpx

    print("  Checking runner health endpoint...")
    runner_mgr = RunnerManager(docker)
    health, ready = await runner_mgr.wait_ready()
    print(f"  runner /healthz: {'OK' if health else 'FAILED'}")
    print(f"  runner /readyz:  {'OK' if ready else 'FAILED'}")

    print("  Checking Gitea API access...")
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            env_mgr = EnvManager(cfg.env_file)
            token = env_mgr.read().get("GITEA_RUNNER_TOKEN", "")
            resp = await client.get(
                f"{cfg.gitea_url}/api/v1/user",
                headers={"Authorization": f"token {token}"},
            )
            if resp.status_code == 200:
                user = resp.json()
                print(f"  Gitea API: OK (authenticated as {user.get('login')})")
            else:
                print(f"  Gitea API: FAILED ({resp.status_code})")
    except Exception as e:
        print(f"  Gitea API: FAILED ({e})")

    print("  Checking template repository webhook...")
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            auth = (
                "Basic "
                + base64.b64encode(f"{cfg.admin_user}:{cfg.admin_password}".encode()).decode()
            )
            # Check template repo for webhook
            resp = await client.get(
                f"{cfg.gitea_url}/api/v1/repos/{cfg.admin_user}/orchestra-template/hooks",
                headers={"Authorization": auth},
            )
            if resp.status_code == 200:
                hooks = resp.json()
                webhook_found = any(
                    h.get("config", {}).get("url", "").startswith("http://ai-orchestra-runner:5678")
                    for h in hooks
                )
                print(f"  Template repo webhook: {'OK' if webhook_found else 'NOT FOUND'}")
                if hooks:
                    for h in hooks:
                        print(f"    - Hook {h.get('id')}: {h.get('config', {}).get('url')}")
            elif resp.status_code == 404:
                print("  Template repo webhook: SKIPPED (template repo not found)")
            else:
                print(f"  Template repo webhook: FAILED ({resp.status_code})")
    except Exception as e:
        print(f"  Template repo webhook: FAILED ({e})")


async def main(args: argparse.Namespace) -> int:
    """Run the interactive setup flow.

    Args:
        args: Parsed CLI arguments.

    Returns:
        Exit code (0 = ready, 1 = failed/aborted).
    """
    cfg = collect_config(args)

    print("\nStep 1/6 — Existing deployment check")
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

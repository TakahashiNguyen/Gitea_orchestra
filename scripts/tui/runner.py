"""Runner health checks and claude CLI verification for the setup TUI."""

from __future__ import annotations

import asyncio
import json
import shutil
from pathlib import Path
from typing import Final

import httpx

from scripts.tui.docker import DockerManager

_MAX_HEALTH_ATTEMPTS: Final[int] = 60
_HEALTH_RETRY_SECONDS: Final[float] = 2.0
HTTP_OK: Final[int] = 200
MCP_SERVER_NAME: Final[str] = "gitea"
MCP_IMAGE: Final[str] = "docker.gitea.com/gitea-mcp-server:latest"
# Must match the runner's RUNNER_PORT in docker-compose.yml (in-container only).
RUNNER_SERVICE: Final[str] = "ai-orchestra-runner"
RUNNER_PORT: Final[int] = 5678
MCP_JSON_PATH: Final[Path] = Path(".mcp.json")


class RunnerManager:
    """Waits for Gitea/runner readiness and verifies the model backend."""

    def __init__(self, docker: DockerManager, service: str = RUNNER_SERVICE) -> None:
        """Create a manager for one compose runner service.

        Args:
            docker: DockerManager bound to this repository's compose file.
            service: Compose service to probe (no host port is published).
        """
        self._docker = docker
        self._service = service

    def check(self) -> tuple[bool, bool]:
        """Check runner /healthz and /readyz from inside the container.

        The runner publishes no host port, so probes run via
        ``docker compose exec`` + curl (the runner image ships curl).

        Returns:
            Tuple of (health_ok, ready_ok); False when the runner is unreachable.
        """
        health = self._probe("healthz")
        ready = self._probe("readyz") if health else False
        return health, ready

    def _probe(self, endpoint: str) -> bool:
        """Probe one runner endpoint.

        First tries the host port directly (runner runs in-process on host),
        then falls back to ``docker compose exec`` inside the container.

        Args:
            endpoint: Path after the host (e.g. "healthz").

        Returns:
            True when curl exits 0.
        """
        import urllib.request

        # Try host port first (runner runs in-process on host, not in Docker)
        try:
            urllib.request.urlopen(
                f"http://localhost:{RUNNER_PORT}/{endpoint}", timeout=3.0
            )
            return True
        except Exception:
            pass

        # Fallback: docker compose exec inside container
        try:
            output = self._docker._compose.compose.execute(
                self._service,
                ["curl", "-sf", f"http://localhost:{RUNNER_PORT}/{endpoint}"],
                tty=False,
            )
        except Exception:
            return False
        return bool(output)

    async def wait_ready(self) -> tuple[bool, bool]:
        """Poll runner /healthz + /readyz until both answer OK.

        Returns:
            The last (health_ok, ready_ok) pair.
        """
        checks = (False, False)
        for attempt in range(1, _MAX_HEALTH_ATTEMPTS + 1):
            checks = self.check()
            if all(checks):
                return checks
            print(f"  ... attempt {attempt}/{_MAX_HEALTH_ATTEMPTS}")
            await asyncio.sleep(_HEALTH_RETRY_SECONDS)
        return checks

    @staticmethod
    async def wait_for_gitea(gitea_url: str) -> None:
        """Poll Gitea healthz until it answers 200.

        Args:
            gitea_url: Gitea base URL.

        Raises:
            RuntimeError: When Gitea is still not ready after the max attempts.
        """
        async with httpx.AsyncClient(timeout=5.0) as client:
            for attempt in range(1, _MAX_HEALTH_ATTEMPTS + 1):
                try:
                    resp = await client.get(f"{gitea_url}/api/healthz")
                    if resp.status_code == HTTP_OK:
                        return
                except httpx.RequestError:
                    pass
                print(f"  ... attempt {attempt}/{_MAX_HEALTH_ATTEMPTS}")
                await asyncio.sleep(_HEALTH_RETRY_SECONDS)
        msg = f"Gitea not ready after {_MAX_HEALTH_ATTEMPTS} attempts"
        raise RuntimeError(msg)

    @staticmethod
    def check_claude_cli(auto_yes: bool = False) -> bool:
        """Verify the [CC] CLI is available for the model backend.

        Args:
            auto_yes: When True, accept the missing-CLI case without asking.

        Returns:
            True when `claude` is on PATH (or the user accepted to continue).
        """
        if shutil.which("claude") is not None:
            print("  `claude` found on PATH — model backend ready")
            return True

        warning_msg = (
            "  WARNING: `claude` not found on PATH — "
            "install [CC] via `npm install -g @anthropic-ai/claude-code` and log in"
        )
        print(warning_msg)
        return auto_yes or bool(RunnerManager._ask_yes_cli("Continue anyway?", default=False))

    @staticmethod
    def register_gitea_mcp(host: str, token: str, scopes: str = "issue,pull_request") -> bool:
        """Register the gitea-mcp stdio server in the current Claude workspace.

        Claude Code spawns the MCP server per session, so it is registered as a
        ``docker run -i`` command in project scope (``.mcp.json``) rather than
        kept running as a compose service.

        Args:
            host: Gitea base URL the MCP server talks to.
            token: Gitea personal access token.
            scopes: Comma-separated list of tool scopes (default: issue,pull_request).

        Returns:
            True when the server is registered (newly or already present).
        """
        if shutil.which("claude") is None:
            print("  `claude` not found on PATH — skipping gitea-mcp registration")
            return False

        scope_list = [s.strip() for s in scopes.split(",")]
        # Use only the scopes that are relevant for MCP operation
        # Based on gitea-mcp valid scopes: issue, pull_request are core
        effective_scopes = ",".join(
            [s for s in scope_list if s in {"issue", "pull_request", "repository", "branch"}]
        )

        server_config = {
            "type": "stdio",
            "command": "docker",
            "args": [
                "run",
                "--rm",
                "-i",
                "-e",
                "GITEA_HOST",
                "-e",
                "GITEA_ACCESS_TOKEN",
                MCP_IMAGE,
            ],
            "env": {
                "GITEA_HOST": host,
                "GITEA_ACCESS_TOKEN": token,
                "GITEA_SCOPES": effective_scopes,
            },
        }

        try:
            existing: dict[str, object] = {}
            if MCP_JSON_PATH.exists():
                existing = json.loads(MCP_JSON_PATH.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            existing = {}

        mcp_servers = existing.get("mcpServers")
        if not isinstance(mcp_servers, dict):
            mcp_servers = {}

        if MCP_SERVER_NAME in mcp_servers:
            try:
                current = mcp_servers[MCP_SERVER_NAME]
                if isinstance(current, dict):
                    current_args = current.get("args")
                    current_env = current.get("env")
                    if (
                        isinstance(current_args, list)
                        and isinstance(current_env, dict)
                        and MCP_IMAGE in current_args
                        and current_env.get("GITEA_HOST") == host
                        and current_env.get("GITEA_ACCESS_TOKEN") == token
                    ):
                        print(f"  gitea-mcp already registered as '{MCP_SERVER_NAME}'")
                        return True
            except Exception:
                pass

        mcp_servers[MCP_SERVER_NAME] = server_config
        existing["mcpServers"] = mcp_servers

        try:
            MCP_JSON_PATH.write_text(
                json.dumps(existing, indent=2) + "\n", encoding="utf-8"
            )
        except OSError as exc:
            print(f"  gitea-mcp registration failed: {exc}")
            return False

        print(f"  gitea-mcp registered in .mcp.json as '{MCP_SERVER_NAME}'")
        return True

    @staticmethod
    def _ask_yes_cli(prompt: str, default: bool) -> bool:
        """Lazy re-import of the prompt helper to avoid a cycle at import time.

        Args:
            prompt: Question shown to the user.
            default: Answer used when the user presses Enter.

        Returns:
            The boolean answer.
        """
        from scripts.tui.prompts import _ask_yes

        return _ask_yes(prompt, default)

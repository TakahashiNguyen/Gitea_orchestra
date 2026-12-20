#!/usr/bin/env python3
"""Run e2e tests in an isolated docker compose project.

This script:
1. Generates a random project name
2. Starts docker compose with that project name (--project-name/-p)
3. Waits for services to be healthy
4. Runs pytest against the isolated environment
5. Tears down the project (containers + volumes) after tests

All Docker operations use the python-on-whales SDK instead of shelling out
to the ``docker compose`` CLI, and pytest is invoked in-process via
``pytest.main`` instead of spawning a ``python -m pytest`` process.
"""

from __future__ import annotations

import argparse
import os
import random
import string
import sys
import time
from pathlib import Path

import pytest
from python_on_whales import DockerClient

PROJECT_ROOT = Path(__file__).parent.parent
COMPOSE_FILE = PROJECT_ROOT / "docker-compose.yml"


class E2ERunner:
    """Orchestrates an isolated e2e run without any subprocess call."""

    @staticmethod
    def generate_project_name(prefix: str = "orchestra-e2e") -> str:
        """Generate a random docker compose project name.

        Args:
            prefix: Prefix for the project name.

        Returns:
            Random project name containing only [a-z0-9_-].
        """
        suffix = "".join(random.choices(string.ascii_lowercase + string.digits, k=8))
        return f"{prefix}-{suffix}"

    @staticmethod
    def _client_for(project_name: str) -> DockerClient:
        """Build a python-on-whales client bound to one compose project.

        Args:
            project_name: Docker compose project name.

        Returns:
            Configured DockerClient.
        """
        return DockerClient(
            compose_files=[str(COMPOSE_FILE)],
            compose_project_directory=str(PROJECT_ROOT),
            compose_project_name=project_name,
        )

    @classmethod
    def _services_healthy(cls, client: DockerClient, timeout: int) -> bool:
        """Wait for docker compose services to become healthy.

        Args:
            client: Compose client bound to the project.
            timeout: Maximum seconds to wait.

        Returns:
            True if gitea and runner became healthy, False otherwise.
        """
        target = {"gitea", "ai-orchestra-runner"}
        print(f"Waiting for services to become healthy (timeout={timeout}s)...")
        start = time.time()
        while time.time() - start < timeout:
            containers = client.compose.ps(all=True)
            relevant = [
                c
                for c in containers
                if (lambda labels: isinstance(labels, dict) and labels.get("com.docker.compose.service") in target)(
                    getattr(c, "labels", None)
                )
            ]
            if len(relevant) == len(target):
                try:
                    client.compose.port("gitea", 3000)
                    client.compose.port("ai-orchestra-runner", 5678)
                except Exception:
                    time.sleep(5)
                    continue
                print("All services are healthy")
                return True
            time.sleep(5)
        print("Timeout waiting for services to become healthy")
        return False

    @classmethod
    def get_service_urls(cls, project_name: str) -> tuple[str, str]:
        """Get the Gitea and Runner URLs for a compose project.

        Uses docker port mapping to find the actual host ports.

        Args:
            project_name: Docker compose project name.

        Returns:
            Tuple of (gitea_url, runner_url).
        """
        client = cls._client_for(project_name)
        try:
            gitea_host, gitea_port = client.compose.port("gitea", 3000)
        except Exception:
            gitea_host, gitea_port = None, None
        try:
            runner_host, runner_port = client.compose.port("ai-orchestra-runner", 5678)
        except Exception:
            runner_host, runner_port = None, None
        gitea_url = f"http://{gitea_host or 'localhost'}:{gitea_port or 3000}"
        runner_url = f"http://{runner_host or 'localhost'}:{runner_port or 5678}"
        return gitea_url, runner_url

    @classmethod
    def teardown_project(cls, project_name: str) -> None:
        """Tear down a docker compose project (containers + volumes).

        Args:
            project_name: Docker compose project name.
        """
        print(f"Tearing down project '{project_name}'...")
        client = cls._client_for(project_name)
        try:
            client.compose.down(volumes=True, remove_orphans=True)
        except Exception as exc:  # noqa: BLE001 - best effort teardown
            print(f"  WARNING: compose down returned an error: {exc}")

        # Clean up any leftover volumes carrying the project label.
        try:
            volumes = client.volume.list(
                filters={"label": f"com.docker.compose.project={project_name}"}
            )
            for volume in volumes:
                print(f"  Removing leftover volume {volume.name}")
                try:
                    client.volume.remove(volume)
                except Exception:  # noqa: BLE001 - best effort
                    pass
        except Exception:  # noqa: BLE001
            pass
        print(f"Project '{project_name}' torn down")

    @classmethod
    def run_e2e_tests(
        cls,
        project_name: str,
        gitea_url: str,
        runner_url: str,
        test_filter: str | None = None,
        extra_args: list[str] | None = None,
    ) -> int:
        """Run e2e tests against the isolated environment.

        Args:
            project_name: Docker compose project name (for logging).
            gitea_url: Gitea base URL.
            runner_url: Runner base URL.
            test_filter: Optional pytest -k filter.
            extra_args: Extra pytest arguments.

        Returns:
            Pytest exit code.
        """
        env = {
            "GITEA_URL": gitea_url,
            "RUNNER_URL": runner_url,
            # The .env file in the project root will provide other values
        }
        merged_env = os.environ.copy()
        merged_env.update(env)

        cmd = ["tests/e2e/test_orchestra_e2e.py", "-v", "--tb=short"]
        if test_filter:
            cmd.extend(["-k", test_filter])
        if extra_args:
            cmd.extend(extra_args)

        print(f"Running e2e tests against project '{project_name}'...")
        print(f"  GITEA_URL={gitea_url}")
        print(f"  RUNNER_URL={runner_url}")
        print(f"> pytest {' '.join(cmd)}")

        # Invoke pytest in-process instead of `python -m pytest ...` process.
        return pytest.main(cmd)

    @classmethod
    def main(cls, argv: list[str] | None = None) -> int:
        """CLI entry point.

        Args:
            argv: Argument list (None = sys.argv).

        Returns:
            Exit code.
        """
        parser = argparse.ArgumentParser(
            description="Run e2e tests in isolated docker compose project"
        )
        parser.add_argument("--project-name", help="Explicit project name (default: random)")
        parser.add_argument(
            "--keep-on-failure", action="store_true", help="Don't tear down on test failure"
        )
        parser.add_argument(
            "--keep-always", action="store_true", help="Never tear down (for debugging)"
        )
        parser.add_argument("-k", "--filter", help="pytest -k filter")
        parser.add_argument(
            "--timeout", type=int, default=300, help="Service startup timeout (seconds)"
        )
        parser.add_argument("pytest_args", nargs=argparse.REMAINDER, help="Extra pytest arguments")
        args = parser.parse_args(argv)

        project_name = args.project_name or cls.generate_project_name()
        print(f"Using docker compose project: {project_name}")

        client = cls._client_for(project_name)

        # Start services
        print("Starting docker compose services...")
        try:
            client.compose.up(detach=True, build=True)
        except Exception as exc:  # noqa: BLE001
            print(f"Failed to start services: {exc}")
            return 1

        exit_code = 1
        try:
            # Wait for services to be healthy
            if not cls._services_healthy(client, timeout=args.timeout):
                print("Services did not become healthy in time")
                return 1

            # Get service URLs
            gitea_url, runner_url = cls.get_service_urls(project_name)

            # Run e2e tests
            exit_code = cls.run_e2e_tests(
                project_name,
                gitea_url,
                runner_url,
                test_filter=args.filter,
                extra_args=args.pytest_args,
            )

            return exit_code

        finally:
            if not args.keep_always and not (args.keep_on_failure and exit_code != 0):
                cls.teardown_project(project_name)
            else:
                print(f"Keeping project '{project_name}' running for inspection")
                print(f"  GITEA_URL={gitea_url}")
                print(f"  RUNNER_URL={runner_url}")


if __name__ == "__main__":
    sys.exit(E2ERunner.main())

#!/usr/bin/env python3
"""Run e2e tests in an isolated docker compose project.

This script:
1. Generates a random project name
2. Starts docker compose with that project name (--project-name/-p)
3. Waits for services to be healthy
4. Runs pytest against the isolated environment
5. Tears down the project (containers + volumes) after tests
"""

from __future__ import annotations

import argparse
import os
import random
import string
import subprocess
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent
COMPOSE_FILE = PROJECT_ROOT / "docker-compose.yml"


def generate_project_name(prefix: str = "orchestra-e2e") -> str:
    """Generate a random docker compose project name.

    Args:
        prefix: Prefix for the project name.

    Returns:
        Random project name containing only [a-z0-9_-].
    """
    suffix = "".join(random.choices(string.ascii_lowercase + string.digits, k=8))
    return f"{prefix}-{suffix}"


def run_command(cmd: list[str], cwd: Path, env: dict | None = None) -> subprocess.CompletedProcess:
    """Run a command and return the completed process.

    Args:
        cmd: Command and arguments.
        cwd: Working directory.
        env: Environment variables (merged with os.environ).

    Returns:
        CompletedProcess with stdout/stderr captured.
    """
    merged_env = os.environ.copy()
    if env:
        merged_env.update(env)
    print(f"> {' '.join(cmd)}")
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=False, env=merged_env)


def wait_for_services(project_name: str, timeout: int = 300) -> bool:
    """Wait for docker compose services to become healthy.

    Args:
        project_name: Docker compose project name.
        timeout: Maximum seconds to wait.

    Returns:
        True if services became healthy, False otherwise.
    """
    print(f"Waiting for services in project '{project_name}' to become healthy...")
    start = time.time()
    while time.time() - start < timeout:
        result = run_command(
            [
                "docker",
                "compose",
                "-f",
                str(COMPOSE_FILE),
                "-p",
                project_name,
                "ps",
                "--format",
                "json",
            ],
            PROJECT_ROOT,
        )
        if result.returncode == 0 and result.stdout.strip():
            try:
                import json

                services = json.loads(result.stdout)
                target = {"gitea", "ai-orchestra-runner"}
                relevant = [s for s in services if s.get("Service") in target]
                if len(relevant) == 2 and all(s.get("Health") in ("healthy", "") for s in relevant):
                    print("All services are healthy")
                    return True
            except json.JSONDecodeError:
                pass
        time.sleep(5)
    print("Timeout waiting for services to become healthy")
    return False


def get_service_urls(project_name: str) -> tuple[str, str]:
    """Get the Gitea and Runner URLs for a compose project.

    Uses docker port mapping to find the actual host ports.

    Args:
        project_name: Docker compose project name.

    Returns:
        Tuple of (gitea_url, runner_url).
    """
    # Get Gitea port mapping
    result = run_command(
        ["docker", "compose", "-f", str(COMPOSE_FILE), "-p", project_name, "port", "gitea", "3000"],
        PROJECT_ROOT,
    )
    if result.returncode == 0 and result.stdout.strip():
        host_port = result.stdout.strip().split(":")[-1]
        gitea_url = f"http://localhost:{host_port}"
    else:
        # Fallback to default
        gitea_url = "http://localhost:3000"

    # Get Runner port mapping
    result = run_command(
        [
            "docker",
            "compose",
            "-f",
            str(COMPOSE_FILE),
            "-p",
            project_name,
            "port",
            "ai-orchestra-runner",
            "5678",
        ],
        PROJECT_ROOT,
    )
    if result.returncode == 0 and result.stdout.strip():
        host_port = result.stdout.strip().split(":")[-1]
        runner_url = f"http://localhost:{host_port}"
    else:
        # Fallback to default
        runner_url = "http://localhost:5678"

    return gitea_url, runner_url


def teardown_project(project_name: str) -> None:
    """Tear down a docker compose project (containers + volumes).

    Args:
        project_name: Docker compose project name.
    """
    print(f"Tearing down project '{project_name}'...")
    run_command(
        [
            "docker",
            "compose",
            "-f",
            str(COMPOSE_FILE),
            "-p",
            project_name,
            "down",
            "-v",
            "--remove-orphans",
        ],
        PROJECT_ROOT,
    )
    # Clean up any leftover volumes
    result = run_command(
        [
            "docker",
            "volume",
            "ls",
            "-q",
            "--filter",
            f"label=com.docker.compose.project={project_name}",
        ],
        PROJECT_ROOT,
    )
    if result.returncode == 0 and result.stdout.strip():
        for volume in result.stdout.strip().splitlines():
            volume = volume.strip()
            if volume:
                print(f"  Removing leftover volume {volume}")
                run_command(["docker", "volume", "rm", volume], PROJECT_ROOT)
    print(f"Project '{project_name}' torn down")


def run_e2e_tests(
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

    cmd = ["python", "-m", "pytest", "tests/e2e/test_orchestra_e2e.py", "-v", "--tb=short"]
    if test_filter:
        cmd.extend(["-k", test_filter])
    if extra_args:
        cmd.extend(extra_args)

    print(f"Running e2e tests against project '{project_name}'...")
    print(f"  GITEA_URL={gitea_url}")
    print(f"  RUNNER_URL={runner_url}")

    result = run_command(cmd, PROJECT_ROOT, env=env)
    print(result.stdout)
    if result.stderr:
        print(result.stderr, file=sys.stderr)
    return result.returncode


def main() -> int:
    parser = argparse.ArgumentParser(description="Run e2e tests in isolated docker compose project")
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
    args = parser.parse_args()

    project_name = args.project_name or generate_project_name()
    print(f"Using docker compose project: {project_name}")

    # Start services
    print("Starting docker compose services...")
    result = run_command(
        ["docker", "compose", "-f", str(COMPOSE_FILE), "-p", project_name, "up", "-d", "--build"],
        PROJECT_ROOT,
    )
    if result.returncode != 0:
        print(f"Failed to start services: {result.stderr}")
        return 1

    try:
        # Wait for services to be healthy
        if not wait_for_services(project_name, timeout=args.timeout):
            print("Services did not become healthy in time")
            return 1

        # Get service URLs
        gitea_url, runner_url = get_service_urls(project_name)

        # Run e2e tests
        exit_code = run_e2e_tests(
            project_name,
            gitea_url,
            runner_url,
            test_filter=args.filter,
            extra_args=args.pytest_args,
        )

        return exit_code

    finally:
        if not args.keep_always and not (args.keep_on_failure and exit_code != 0):
            teardown_project(project_name)
        else:
            print(f"Keeping project '{project_name}' running for inspection")
            print(f"  GITEA_URL={gitea_url}")
            print(f"  RUNNER_URL={runner_url}")


if __name__ == "__main__":
    sys.exit(main())

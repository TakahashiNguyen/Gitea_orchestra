"""Docker compose project management for the setup TUI."""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Final

from scripts.tui.prompts import _ask_yes

HTTP_OK: Final[int] = 200


class DockerManager:
    """Manages docker compose projects, teardown, and service startup."""

    def __init__(self, compose_file: Path) -> None:
        """Create a manager bound to one compose file.

        Args:
            compose_file: Path to docker-compose.yml.
        """
        self._compose_file = compose_file

    def compose(
        self, args: list[str], project: str | None = None
    ) -> subprocess.CompletedProcess[str]:
        """Run a docker compose command against this repository's compose file.

        Args:
            args: Arguments after the global compose options.
            project: Explicit compose project name (needed for ``down``).

        Returns:
            The completed process.
        """
        cmd = ["docker", "compose", "-f", str(self._compose_file)]
        if project:
            cmd += ["-p", project]
        cmd += args
        return subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
            cwd=self._compose_file.parent,
        )

    def up_service(self, service: str, env: dict[str, str] | None = None) -> None:
        """Start a compose service and wait for the command to finish.

        Args:
            service: Compose service name.
            env: Additional environment variables to pass to docker compose.

        Raises:
            RuntimeError: If docker compose fails.
        """
        import os

        merged_env = {**os.environ}
        if env:
            merged_env.update(env)
        result = self.compose(["up", "-d", service])
        if result.returncode != 0:
            msg = f"docker compose up -d {service} failed: {result.stderr.strip()}"
            raise RuntimeError(msg)

    @staticmethod
    def sanitize_project_name(directory: Path) -> str:
        """Derive the compose project name Compose generates from a directory name.

        Args:
            directory: Compose project directory.

        Returns:
            Lowercase name containing only ``[a-z0-9_-]``.
        """
        return re.sub(r"[^a-z0-9_-]", "", directory.name.lower())

    @staticmethod
    def _same_file(candidate: str, expected: Path) -> bool:
        """Compare two paths case-insensitively on Windows.

        Args:
            candidate: Path string from ``docker compose ls``.
            expected: Resolved compose file path.

        Returns:
            True when both point at the same file.
        """
        try:
            return os.path.normcase(str(Path(candidate).resolve())) == os.path.normcase(
                str(expected.resolve())
            )
        except OSError:
            return False

    @staticmethod
    def find_matching_project(
        projects: list[dict[str, str]], compose_file: Path
    ) -> dict[str, str] | None:
        """Find the compose project belonging to this repository.

        Matches either the project name Compose derives from the directory or the
        recorded config file path, so a stack started from a since-deleted checkout
        is still detected.

        Args:
            projects: Parsed output of ``docker compose ls -a --format json``.
            compose_file: Path to this repository's docker-compose.yml.

        Returns:
            The matching project entry, or None.
        """
        expected_name = DockerManager.sanitize_project_name(compose_file.parent)
        for project in projects:
            if project.get("Name") == expected_name:
                return project
            config_files = project.get("ConfigFiles", "")
            if any(
                DockerManager._same_file(part.strip(), compose_file)
                for part in config_files.split(",")
                if part.strip()
            ):
                return project
        return None

    @staticmethod
    def list_compose_projects() -> list[dict[str, str]]:
        """List all compose projects known to the Docker engine.

        Returns:
            Parsed project entries; empty when Docker is unavailable.
        """
        try:
            result = subprocess.run(
                ["docker", "compose", "ls", "-a", "--format", "json"],
                capture_output=True,
                text=True,
                check=False,
            )
        except OSError:
            return []
        if result.returncode != 0 or not result.stdout.strip():
            return []
        try:
            raw: object = json.loads(result.stdout)
        except json.JSONDecodeError:
            return []
        if not isinstance(raw, list):
            return []
        return [
            {str(key): str(value) for key, value in item.items()}
            for item in raw
            if isinstance(item, dict)
        ]

    @staticmethod
    def project_volumes(project: str) -> list[str]:
        """List volumes labelled with the given compose project.

        Args:
            project: Compose project name.

        Returns:
            Volume names (empty when none remain).
        """
        result = subprocess.run(
            [
                "docker",
                "volume",
                "ls",
                "-q",
                "--filter",
                f"label=com.docker.compose.project={project}",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            return []
        return [line.strip() for line in result.stdout.splitlines() if line.strip()]

    @staticmethod
    def project_containers(project: str) -> list[str]:
        """List container IDs labelled with the given compose project.

        Args:
            project: Compose project name.

        Returns:
            Container IDs (empty when none remain).
        """
        result = subprocess.run(
            ["docker", "ps", "-aq", "--filter", f"label=com.docker.compose.project={project}"],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            return []
        return [line.strip() for line in result.stdout.splitlines() if line.strip()]

    def teardown_project(self, project: str) -> None:
        """Remove a compose project's containers, network and volumes.

        Args:
            project: Compose project name.

        Raises:
            RuntimeError: If containers or volumes cannot be removed.
        """
        print(f"  docker compose -p {project} down -v --remove-orphans")
        result = self.compose(["down", "-v", "--remove-orphans"], project=project)
        if result.returncode != 0:
            print(
                f"  WARNING: docker compose down returned {result.returncode}: {result.stderr.strip()}"
            )

        # Volumes of services no longer defined in the current compose file are not
        # covered by `down -v`; remove any that still carry the project label.
        for volume in self.project_volumes(project):
            print(f"  Removing leftover volume {volume}")
            subprocess.run(
                ["docker", "volume", "rm", volume], capture_output=True, text=True, check=False
            )

        containers = self.project_containers(project)
        volumes = self.project_volumes(project)
        if containers or volumes:
            msg = (
                f"could not remove project '{project}': containers={containers}, volumes={volumes}"
            )
            raise RuntimeError(msg)
        print(f"  Project '{project}' removed (containers + volumes)")

    def handle_existing_deployment(self, auto_yes: bool, allow_reset: bool) -> bool:
        """Detect an existing deployment and, if confirmed, tear it down.

        Args:
            auto_yes: When True, non-reset prompts are answered with defaults.
            allow_reset: When True, teardown happens without asking.

        Returns:
            True to continue with a fresh setup, False when the user aborted.
        """
        project = self.find_matching_project(self.list_compose_projects(), self._compose_file)
        if project is None:
            print("  No existing Gitea Orchestra compose project found — fresh setup")
            return True

        name = project.get("Name", "?")
        print(f"  Found existing compose project: {name} ({project.get('Status', 'unknown')})")
        print(f"  Config files: {project.get('ConfigFiles', 'unknown')}")
        volumes = self.project_volumes(name)
        print(f"  Volumes: {', '.join(volumes) if volumes else 'none'}")

        if allow_reset:
            reset = True
        elif auto_yes:
            print("  --yes does not delete volumes; re-run with --reset to confirm")
            return False
        else:
            print(
                "  Setting up from scratch deletes this project's containers AND volumes "
                "(irreversible)."
            )
            reset = _ask_yes(
                f"Delete project '{name}' with its volumes and set up from scratch?",
                default=False,
            )

        if not reset:
            print("  Keeping the existing deployment — no changes made")
            return False

        try:
            self.teardown_project(name)
        except RuntimeError as exc:
            print(f"  FAILED: {exc}")
            return False
        return True

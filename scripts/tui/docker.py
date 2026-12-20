"""Docker compose project management for the setup TUI."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Final

import docker
from docker.errors import APIError as DockerAPIError
from python_on_whales import DockerClient
from python_on_whales.exceptions import DockerException

from scripts.tui.prompts import _ask_yes

HTTP_OK: Final[int] = 200


class DockerManager:
    """Manages docker compose projects, teardown, and service startup.

    Uses the docker-py Python SDK instead of shelling out to the
    ``docker compose`` CLI (shortcut: python-on-whales still shells out
    internally, but nothing in this repo calls the compose binary).
    """

    def __init__(self, compose_file: Path) -> None:
        """Create a manager bound to one compose file.

        Args:
            compose_file: Path to docker-compose.yml.
        """
        self._compose_file = compose_file
        self._compose = DockerClient(
            compose_files=[compose_file],
            compose_project_directory=compose_file.parent,
        )

    def up_service(self, service: str) -> None:
        """Start a compose service and wait for the command to finish.

        Args:
            service: Compose service name.

        Raises:
            RuntimeError: If docker compose fails.
        """
        try:
            self._compose.compose.up(
                service,
                detach=True,
                build=True,
                remove_orphans=False,
            )
        except DockerException as exc:
            msg = f"docker compose up -d {service} failed: {exc.stderr or exc}"
            raise RuntimeError(msg) from exc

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
            projects = DockerClient().compose.ls(all=True)
        except (DockerException, OSError):
            return []
        return [
            {
                "Name": str(project.name),
                "ConfigFiles": ",".join(
                    str(path) for path in (project.config_files or [])
                ),
            }
            for project in projects
        ]

    @staticmethod
    def project_volumes(project: str) -> list[str]:
        """List volumes labelled with the given compose project.

        Args:
            project: Compose project name.

        Returns:
            Volume names (empty when none remain).
        """
        try:
            client = docker.from_env()
        except DockerException:
            return []
        try:
            volumes = client.volumes.list(
                filters={"label": f"com.docker.compose.project={project}"}
            )
        except DockerAPIError:
            return []
        finally:
            client.close()
        return [volume.name for volume in volumes]

    @staticmethod
    def project_containers(project: str) -> list[str]:
        """List container IDs labelled with the given compose project.

        Args:
            project: Compose project name.

        Returns:
            Container IDs (empty when none remain).
        """
        try:
            client = docker.from_env()
        except DockerException:
            return []
        try:
            containers = client.containers.list(
                all=True,
                filters={"label": f"com.docker.compose.project={project}"},
            )
        except DockerAPIError:
            return []
        finally:
            client.close()
        return [container.id for container in containers]

    def teardown_project(self, project: str) -> None:
        """Remove a compose project's containers, network and volumes.

        Args:
            project: Compose project name.

        Raises:
            RuntimeError: If containers or volumes cannot be removed.
        """
        print(f"  docker compose -p {project} down -v --remove-orphans")
        try:
            self._compose.compose.down(volumes=True, remove_orphans=True)
        except DockerException as exc:
            print(
                f"  WARNING: docker compose down returned an error: {exc.stderr or exc}"
            )

        # Volumes of services no longer defined in the current compose file are not
        # covered by `down -v`; remove any that still carry the project label.
        for volume in self.project_volumes(project):
            print(f"  Removing leftover volume {volume}")

        containers = self.project_containers(project)
        volumes = self.project_volumes(project)
        if containers or volumes:
            msg = f"could not remove project '{project}': containers={containers}, volumes={volumes}"
            raise RuntimeError(msg)
        print(f"  Project '{project}' removed (containers + volumes)")

    def handle_existing_deployment(
        self, auto_yes: bool, allow_reset: bool
    ) -> bool:
        """Detect an existing deployment and, if confirmed, tear it down.

        Args:
            auto_yes: When True, non-reset prompts are answered with defaults.
            allow_reset: When True, teardown happens without asking.

        Returns:
            True to continue with a fresh setup, False when the user aborted.
        """
        project = self.find_matching_project(
            self.list_compose_projects(), self._compose_file
        )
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

    def json_compose_port(self, service: str, container_port: int) -> str | None:
        """Get host port mapping via docker-py container inspection.

        Parses container labels and ``NetworkSettings.Ports`` instead of
        parsing ``docker compose port`` output.

        Args:
            service: Compose service name.
            container_port: Container port to resolve.

        Returns:
            ``host:port`` string, or None when unresolvable.
        """
        project = self.sanitize_project_name(self._compose_file.parent)
        try:
            client = docker.from_env()
        except DockerException:
            return None
        try:
            containers = client.containers.list(
                all=True,
                filters={"label": f"com.docker.compose.project={project}"},
            )
        except DockerAPIError:
            return None
        finally:
            client.close()
        for container in containers:
            if container.labels.get("com.docker.compose.service") != service:
                continue
            ports = (container.attrs.get("NetworkSettings") or {}).get("Ports") or {}
            bindings = ports.get(f"{container_port}/tcp") or []
            if bindings:
                host = bindings[0].get("HostIp") or "0.0.0.0"
                port = bindings[0].get("HostPort")
                if port:
                    return f"{host}:{port}"
        return None

"""Gitea Admin Setup Script (Python Version).

Creates admin user, generates access token, updates .env, and restarts ai-orchestra-runner.
Uses GiteaClient for API interactions instead of CLI.
"""

from __future__ import annotations

import asyncio
import os
import re
import shutil
import sys
from pathlib import Path
from typing import Any, cast

import docker
import httpx
from docker.errors import DockerException as DockerError
from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.config import Settings, SettingsValidationError, get_settings
from src.gitea_client.client import GiteaClient
from src.gitea_client.errors import GiteaAPIError
from src.observability.logging import LoggingConfig

LoggingConfig.setup_logging()
logger = LoggingConfig.get_logger(__name__)

DEFAULT_GITEA_URL = "http://gitea:3000"
DEFAULT_ADMIN_USER = "gitea_admin"
DEFAULT_ADMIN_PASSWORD = "admin123"
DEFAULT_ADMIN_EMAIL = "admin@localhost"
DEFAULT_TOKEN_NAME = "ai-orchestra-runner"
DEFAULT_ENV_FILE = ".env"
DEFAULT_ENV_EXAMPLE_FILE = ".env.example"
DEFAULT_COMPOSE_FILE = "docker-compose.yml"
DEFAULT_RUNNER_SERVICE = "ai-orchestra-runner"
MAX_HEALTH_ATTEMPTS = 60
HEALTH_CHECK_INTERVAL = 2
HTTP_OK = 200
HTTP_NOT_FOUND = 404
HTTP_CONFLICT = 409


class GiteaAdminSetup:
    """Gitea admin setup orchestration."""

    class SetupConfig:
        """Configuration for admin setup."""

        def __init__(
            self,
            gitea_url: str,
            admin_user: str,
            admin_password: str,
            admin_email: str,
            token_name: str,
            env_file: Path,
            env_example_file: Path,
            compose_file: Path,
            runner_service: str,
        ) -> None:
            self.gitea_url = gitea_url
            self.admin_user = admin_user
            self.admin_password = admin_password
            self.admin_email = admin_email
            self.token_name = token_name
            self.env_file = env_file
            self.env_example_file = env_example_file
            self.compose_file = compose_file
            self.runner_service = runner_service

    class AdminAuth:
        """Admin authentication credentials."""

        def __init__(
            self,
            gitea_url: str,
            initial_token: str,
            admin_user: str,
            admin_password: str,
            admin_email: str,
            token_name: str,
        ) -> None:
            self.gitea_url = gitea_url
            self.initial_token = initial_token
            self.admin_user = admin_user
            self.admin_password = admin_password
            self.admin_email = admin_email
            self.token_name = token_name

    class PostSetupConfig:
        """Configuration for post-setup operations."""

        def __init__(
            self,
            env_file: Path,
            compose_file: Path,
            runner_service: str,
            gitea_url: str,
            token: str,
            admin_user: str,
        ) -> None:
            self.env_file = env_file
            self.compose_file = compose_file
            self.runner_service = runner_service
            self.gitea_url = gitea_url
            self.token = token
            self.admin_user = admin_user

    class SetupError(Exception):
        """Custom exception for setup failures."""

        def __init__(self, message: str) -> None:
            super().__init__(message)
            self.message = message

    class _SetupErrorMessages:
        """Error message constants."""

        GITEA_NOT_READY = "Gitea did not become ready after {attempts} attempts"
        CHECK_USER_FAILED = "Failed to check user existence: {error}"
        CREATE_USER_FAILED = "Failed to create admin user: {error}"
        TOKEN_NOT_FOUND = "Token generated but not found in response"
        GENERATE_TOKEN_FAILED = "Failed to generate access token: {error}"
        UPDATE_ENV_FAILED = "Failed to update .env file: {error}"
        TOKEN_UNEXPECTED_USER = "Token verification failed - unexpected user: {username}"
        TOKEN_HTTP_ERROR = "Token verification failed - HTTP {status}"
        TOKEN_REQUEST_ERROR = "Token verification failed - request error: {error}"

    @staticmethod
    async def wait_for_gitea(gitea_url: str) -> None:
        logger.info("Waiting for Gitea to be ready", url=f"{gitea_url}/api/healthz")
        async with httpx.AsyncClient(timeout=5.0) as client:
            for attempt in range(1, MAX_HEALTH_ATTEMPTS + 1):
                try:
                    response = await client.get(f"{gitea_url}/api/healthz")
                    if response.status_code == HTTP_OK:
                        logger.info("Gitea is ready!")
                        return
                except httpx.RequestError:
                    logger.info("Gitea not ready yet", attempt=attempt, max_attempts=MAX_HEALTH_ATTEMPTS)
                else:
                    logger.info("Gitea not ready yet", attempt=attempt, max_attempts=MAX_HEALTH_ATTEMPTS)
                await asyncio.sleep(HEALTH_CHECK_INTERVAL)
        raise GiteaAdminSetup.SetupError(
            GiteaAdminSetup._SetupErrorMessages.GITEA_NOT_READY.format(attempts=MAX_HEALTH_ATTEMPTS)
        )

    @staticmethod
    async def create_admin_user(client: GiteaClient, username: str, password: str, email: str) -> dict[str, Any] | None:
        logger.info("Checking if admin user exists", username=username)
        try:
            existing_user = await client.users.get_user(username)
        except GiteaAPIError as e:
            if e.status_code != HTTP_NOT_FOUND:
                raise GiteaAdminSetup.SetupError(GiteaAdminSetup._SetupErrorMessages.CHECK_USER_FAILED.format(error=e)) from e
        else:
            logger.info("Admin user already exists", username=username)
            return existing_user
        logger.info("Creating admin user", username=username)
        try:
            # shortcut: admin API not modeled as a subclient method; upgrade when a GiteaAdminClient is added.
            response = await client.users._request(
                "POST",
                "/api/v1/admin/users",
                json={
                    "username": username,
                    "password": password,
                    "email": email,
                    "admin": True,
                    "must_change_password": False,
                },
            )
        except GiteaAPIError as e:
            if e.status_code == HTTP_CONFLICT:
                logger.info("Admin user already exists (race condition)", username=username)
                return await client.users.get_user(username)
            raise GiteaAdminSetup.SetupError(GiteaAdminSetup._SetupErrorMessages.CREATE_USER_FAILED.format(error=e)) from e
        else:
            user_data = cast("dict[str, Any] | None", response.json())
            logger.info("Admin user created successfully", username=username)
            return user_data

    @staticmethod
    async def generate_access_token(client: GiteaClient, username: str, token_name: str) -> str:
        logger.info("Generating access token", username=username, token_name=token_name)
        try:
            # shortcut: admin API not modeled as a subclient method; upgrade when a GiteaAdminClient is added.
            response = await client.users._request(
                "POST",
                f"/api/v1/admin/users/{username}/tokens",
                json={"name": token_name, "scopes": ["all"]},
            )
        except GiteaAPIError as e:
            raise GiteaAdminSetup.SetupError(GiteaAdminSetup._SetupErrorMessages.GENERATE_TOKEN_FAILED.format(error=e)) from e
        else:
            token_data = cast("dict[str, Any]", response.json())
            token = token_data.get("sha1") or token_data.get("token")
            if not token:
                raise GiteaAdminSetup.SetupError(GiteaAdminSetup._SetupErrorMessages.TOKEN_NOT_FOUND)
            logger.info("Access token generated successfully")
            return cast(str, token)

    @staticmethod
    def update_env_file(env_file: Path, token: str) -> None:
        logger.info("Updating .env file", path=str(env_file))
        try:
            content = env_file.read_text(encoding="utf-8") if env_file.exists() else ""
            new_lines: list[str] = []
            runner_token_found = False
            token_found = False
            for line in content.splitlines():
                if line.startswith("GITEA_RUNNER_TOKEN="):
                    new_lines.append(f"GITEA_RUNNER_TOKEN={token}")
                    runner_token_found = True
                elif line.startswith("GITEA_TOKEN="):
                    new_lines.append(f"GITEA_TOKEN={token}")
                    token_found = True
                else:
                    new_lines.append(line)
            if not runner_token_found:
                new_lines.append(f"GITEA_RUNNER_TOKEN={token}")
            if not token_found:
                new_lines.append(f"GITEA_TOKEN={token}")
            env_file.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
            logger.info("Updated .env file with new token")
        except OSError as e:
            raise GiteaAdminSetup.SetupError(GiteaAdminSetup._SetupErrorMessages.UPDATE_ENV_FAILED.format(error=e)) from e

    @staticmethod
    async def verify_token(gitea_url: str, token: str, expected_username: str) -> None:
        logger.info("Verifying token with Gitea API")
        async with httpx.AsyncClient(timeout=10.0) as client:
            try:
                response = await client.get(f"{gitea_url}/api/v1/user", headers={"Authorization": f"token {token}"})
                response.raise_for_status()
                actual_username = response.json().get("login")
                if actual_username == expected_username:
                    logger.info("Token verified successfully", username=actual_username)
                else:
                    raise GiteaAdminSetup.SetupError(GiteaAdminSetup._SetupErrorMessages.TOKEN_UNEXPECTED_USER.format(username=actual_username))
            except httpx.HTTPStatusError as e:
                raise GiteaAdminSetup.SetupError(GiteaAdminSetup._SetupErrorMessages.TOKEN_HTTP_ERROR.format(status=e.response.status_code)) from e
            except httpx.RequestError as e:
                raise GiteaAdminSetup.SetupError(GiteaAdminSetup._SetupErrorMessages.TOKEN_REQUEST_ERROR.format(error=e)) from e

    @staticmethod
    def restart_runner_service(compose_file: Path, service_name: str) -> None:
        logger.info("Recreating runner service", service=service_name)
        project_name = re.sub(r"[^a-z0-9_-]", "", compose_file.parent.name.lower())
        try:
            client = docker.from_env()
        except DockerError as exc:
            logger.warning("Failed to restart runner service via docker-py: cannot reach Docker", error=str(exc))
            return
        try:
            containers = client.containers.list(
                all=True,
                filters={"label": [f"com.docker.compose.project={project_name}", f"com.docker.compose.service={service_name}"]},
            )
        except DockerError as exc:
            logger.warning("Failed to restart runner service via docker-py: cannot list containers", error=str(exc))
            client.close()
            return
        if not containers:
            logger.warning("No runner container found for project '%s' service '%s' — start it with `docker compose up -d`", project_name, service_name)
            client.close()
            return
        for container in containers:
            try:
                container.stop()
            except DockerError as exc:
                logger.warning("Failed to stop runner container", container=container.id, error=str(exc))
            try:
                container.remove(force=True)
            except DockerError as exc:
                logger.warning("Failed to remove runner container", container=container.id, error=str(exc))
        try:
            client.containers.run(
                f"{project_name}-{service_name}",
                detach=True,
                remove=True,
                working_dir="/app",
                mem_limit="512M",
                cpu_quota=100000,
                environment={},
                network=f"{project_name}_orchestra-network",
            )
        except DockerError as exc:
            logger.warning("Failed to restart runner service via docker-py: cannot run container", error=str(exc))
        finally:
            client.close()

    @staticmethod
    async def load_or_create_env(env_file: Path, env_example_file: Path) -> None:
        if env_file.exists():
            return
        if env_example_file.exists():
            shutil.copy2(env_example_file, env_file)
            logger.info("Created .env from .env.example", path=str(env_file))
        else:
            env_file.write_text("", encoding="utf-8")
            logger.info("Created empty .env file", path=str(env_file))

    @staticmethod
    async def _load_settings() -> Settings:
        try:
            return get_settings()
        except ValidationError as e:
            logger.warning("Settings validation failed, using defaults", error=str(e))
            os.environ.setdefault("GITEA_ROOT_URL", DEFAULT_GITEA_URL + "/")
            os.environ.setdefault("GITEA_WEBHOOK_SECRET", "a" * 32)
            os.environ.setdefault("GITEA_RUNNER_TOKEN", "initial-token-for-setup")
            os.environ.setdefault("ANTHROPIC_API_KEY", "test-key-for-setup")
            return Settings()
        except SettingsValidationError as e:
            logger.warning("Settings validation failed (including auth), using defaults", error=str(e))
            os.environ.setdefault("GITEA_ROOT_URL", DEFAULT_GITEA_URL + "/")
            os.environ.setdefault("GITEA_WEBHOOK_SECRET", "a" * 32)
            os.environ.setdefault("GITEA_RUNNER_TOKEN", "initial-token-for-setup")
            os.environ.setdefault("ANTHROPIC_API_KEY", "test-key-for-setup")
            os.environ.setdefault("ANTHROPIC_AUTH_TOKEN", "test-token-for-setup")
            return Settings()

    @staticmethod
    def _get_config(settings: Settings) -> SetupConfig:
        return GiteaAdminSetup.SetupConfig(
            gitea_url=settings.GITEA_ROOT_URL.rstrip("/"),
            admin_user=os.getenv("GITEA_ADMIN_USER", DEFAULT_ADMIN_USER),
            admin_password=os.getenv("GITEA_ADMIN_PASSWORD", DEFAULT_ADMIN_PASSWORD),
            admin_email=os.getenv("GITEA_ADMIN_EMAIL", DEFAULT_ADMIN_EMAIL),
            token_name=os.getenv("GITEA_TOKEN_NAME", DEFAULT_TOKEN_NAME),
            env_file=Path(os.getenv("ENV_FILE", DEFAULT_ENV_FILE)),
            env_example_file=Path(os.getenv("ENV_EXAMPLE_FILE", DEFAULT_ENV_EXAMPLE_FILE)),
            compose_file=Path(os.getenv("COMPOSE_FILE", DEFAULT_COMPOSE_FILE)),
            runner_service=os.getenv("RUNNER_SERVICE", DEFAULT_RUNNER_SERVICE),
        )

    @staticmethod
    async def _wait_and_verify_gitea(gitea_url: str) -> None:
        try:
            await GiteaAdminSetup.wait_for_gitea(gitea_url)
        except GiteaAdminSetup.SetupError as e:
            logger.exception("Failed to connect to Gitea", error=str(e))
            raise

    @staticmethod
    def _get_initial_token(settings: Settings) -> str | None:
        # GITEA_TOKEN was removed in favor of GITEA_RUNNER_TOKEN
        return settings.GITEA_RUNNER_TOKEN

    @staticmethod
    async def _create_admin_and_token(auth: AdminAuth) -> str:
        async with GiteaClient(base_url=auth.gitea_url, token=auth.initial_token) as client:
            try:
                current_user = await client.users.get_current_user()
                logger.info("Authenticated as", user=current_user.get("login"))
                if not current_user.get("is_admin", False):
                    logger.warning("Current token is not for admin user")
                await GiteaAdminSetup.create_admin_user(client, auth.admin_user, auth.admin_password, auth.admin_email)
                token = await GiteaAdminSetup.generate_access_token(client, auth.admin_user, auth.token_name)
            except GiteaAdminSetup.SetupError as e:
                logger.exception("Setup failed", error=str(e))
                raise
            except GiteaAPIError as e:
                logger.exception("Gitea API error", error=str(e), status_code=e.status_code)
                raise
            else:
                return token

    @staticmethod
    async def _update_env_and_verify(config: PostSetupConfig) -> None:
        try:
            GiteaAdminSetup.update_env_file(config.env_file, config.token)
        except GiteaAdminSetup.SetupError as e:
            logger.exception("Failed to update .env", error=str(e))
            raise
        GiteaAdminSetup.restart_runner_service(config.compose_file, config.runner_service)
        logger.info("Waiting for runner to start...")
        await asyncio.sleep(3)
        try:
            await GiteaAdminSetup.verify_token(config.gitea_url, config.token, config.admin_user)
        except GiteaAdminSetup.SetupError as e:
            logger.exception("Token verification failed", error=str(e))
            raise

    @staticmethod
    async def main() -> int:
        logger.info("Starting Gitea admin setup (Python version)")
        try:
            settings = await GiteaAdminSetup._load_settings()
        except ValidationError:
            return 1
        config = GiteaAdminSetup._get_config(settings)
        await GiteaAdminSetup.load_or_create_env(config.env_file, config.env_example_file)
        try:
            await GiteaAdminSetup._wait_and_verify_gitea(config.gitea_url)
        except GiteaAdminSetup.SetupError:
            return 1
        initial_token = GiteaAdminSetup._get_initial_token(settings)
        if not initial_token:
            logger.warning("No initial token available, cannot create user via API")
            logger.info("Falling back to CLI approach or manual setup required")
            return 1
        auth = GiteaAdminSetup.AdminAuth(
            gitea_url=config.gitea_url,
            initial_token=initial_token,
            admin_user=config.admin_user,
            admin_password=config.admin_password,
            admin_email=config.admin_email,
            token_name=config.token_name,
        )
        try:
            token = await GiteaAdminSetup._create_admin_and_token(auth)
        except (GiteaAdminSetup.SetupError, GiteaAPIError):
            return 1
        post_config = GiteaAdminSetup.PostSetupConfig(
            env_file=config.env_file,
            compose_file=config.compose_file,
            runner_service=config.runner_service,
            gitea_url=config.gitea_url,
            token=token,
            admin_user=config.admin_user,
        )
        try:
            await GiteaAdminSetup._update_env_and_verify(post_config)
        except GiteaAdminSetup.SetupError:
            return 1
        logger.info("Gitea admin setup completed successfully!")
        logger.info("Admin user", username=config.admin_user)
        logger.info("Token saved to", path=str(config.env_file))
        return 0


if __name__ == "__main__":
    exit_code = asyncio.run(GiteaAdminSetup.main())
    sys.exit(exit_code)

"""Gitea webhook management (system + repository level)."""

from __future__ import annotations

import base64
from typing import Final

import httpx

HTTP_OK: Final[int] = 200
HTTP_CONFLICT: Final[int] = 409
HTTP_BAD_REQUEST: Final[int] = 400


class GiteaWebhook:
    """Webhook management for Gitea (system and repository level)."""

    def __init__(self, base_url: str, admin_user: str, admin_password: str) -> None:
        """Create a webhook helper for one Gitea instance.

        Args:
            base_url: Gitea base URL.
            admin_user: Admin username.
            admin_password: Admin password.
        """
        self._base_url = base_url
        self._admin_user = admin_user
        self._admin_password = admin_password

    def _auth_header(self) -> str:
        """Return a Basic auth header value for the admin user."""
        raw = f"{self._admin_user}:{self._admin_password}".encode()
        return "Basic " + base64.b64encode(raw).decode()

    def _hook_payload(self, runner_url: str, secret: str) -> dict[str, object]:
        """Build the standard Gitea webhook payload."""
        return {
            "type": "gitea",
            "config": {
                "url": runner_url,
                "content_type": "json",
                "secret": secret,
            },
            "events": [
                "issue_comment",
                "pull_request_comment",
                "issues",
                "pull_request",
                "push",
                "repository",
                "release",
            ],
            "active": True,
        }

    async def create_system_webhook(
        self,
        runner_url: str,
        secret: str,
        recreate_on_conflict: bool = True,
        use_internal_network: bool = True,
    ) -> dict[str, object]:
        """Create a system-level webhook for all repositories.

        Args:
            runner_url: The AI Orchestra runner URL.
            secret: Webhook secret for HMAC verification.
            recreate_on_conflict: Delete and recreate when it already exists.
            use_internal_network: If True, use internal Docker network address
                instead of host.docker.internal for container-to-container traffic.

        Returns:
            The created webhook data.

        Raises:
            RuntimeError: If webhook creation fails or recreation is not allowed.
        """
        if use_internal_network and "host.docker.internal" in runner_url:
            runner_url = runner_url.replace("host.docker.internal", "ai-orchestra-runner")
        if not runner_url.rstrip("/").endswith("/webhook"):
            runner_url = runner_url.rstrip("/") + "/webhook"

        auth = self._auth_header()
        payload = self._hook_payload(runner_url, secret)
        url = f"{self._base_url}/api/v1/admin/hooks"

        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(url, headers={"Authorization": auth}, json=payload)
            text = resp.text
            if resp.status_code == HTTP_CONFLICT or (
                resp.status_code == HTTP_BAD_REQUEST and "already exists" in text
            ):
                if not recreate_on_conflict:
                    msg = (
                        "system webhook already exists; re-run without --no-restart "
                        "so it is recreated with the new configuration"
                    )
                    raise RuntimeError(msg)
                print("  System webhook already exists, deleting and recreating...")
                list_resp = await client.get(
                    f"{self._base_url}/api/v1/admin/hooks",
                    headers={"Authorization": auth},
                )
                if list_resp.status_code == HTTP_OK:
                    for hook in list_resp.json():
                        if hook.get("config", {}).get("url") == runner_url:
                            hook_id = hook.get("id")
                            if hook_id:
                                await client.delete(
                                    f"{self._base_url}/api/v1/admin/hooks/{hook_id}",
                                    headers={"Authorization": auth},
                                )
                resp = await client.post(url, headers={"Authorization": auth}, json=payload)
                text = resp.text

            if resp.status_code >= HTTP_BAD_REQUEST:
                msg = f"system webhook creation failed ({resp.status_code}): {text}"
                raise RuntimeError(msg)
            return resp.json()  # type: ignore[no-any-return]

    async def create_repo_webhook(
        self,
        owner: str,
        repo: str,
        runner_url: str,
        secret: str,
        recreate_on_conflict: bool = True,
    ) -> dict[str, object]:
        """Create a repository-level webhook.

        Args:
            owner: Repository owner.
            repo: Repository name.
            runner_url: The AI Orchestra runner URL.
            secret: Webhook secret for HMAC verification.
            recreate_on_conflict: Delete and recreate when it already exists.

        Returns:
            The created webhook data.

        Raises:
            RuntimeError: If webhook creation fails or recreation is not allowed.
        """
        auth = self._auth_header()
        payload = self._hook_payload(runner_url, secret)
        url = f"{self._base_url}/api/v1/repos/{owner}/{repo}/hooks"

        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(url, headers={"Authorization": auth}, json=payload)
            text = resp.text
            if resp.status_code == HTTP_CONFLICT or (
                resp.status_code == HTTP_BAD_REQUEST and "already exists" in text
            ):
                if not recreate_on_conflict:
                    msg = (
                        f"repo webhook for {owner}/{repo} already exists; "
                        "re-run without --no-restart to recreate"
                    )
                    raise RuntimeError(msg)
                print(f"  Repo webhook for {owner}/{repo} already exists, deleting and recreating...")
                list_resp = await client.get(
                    f"{self._base_url}/api/v1/repos/{owner}/{repo}/hooks",
                    headers={"Authorization": auth},
                )
                if list_resp.status_code == HTTP_OK:
                    for hook in list_resp.json():
                        if hook.get("config", {}).get("url") == runner_url:
                            hook_id = hook.get("id")
                            if hook_id:
                                await client.delete(
                                    f"{self._base_url}/api/v1/repos/{owner}/{repo}/hooks/{hook_id}",
                                    headers={"Authorization": auth},
                                )
                resp = await client.post(url, headers={"Authorization": auth}, json=payload)
                text = resp.text

            if resp.status_code >= HTTP_BAD_REQUEST:
                msg = f"repo webhook creation failed ({resp.status_code}): {text}"
                raise RuntimeError(msg)
            return resp.json()  # type: ignore[no-any-return]

"""Create a Gitea access token via Playwright API context and print its value."""

from __future__ import annotations

import asyncio
import base64

from playwright.async_api import async_playwright

GITEA_URL = "http://localhost:57124"
USER = "gitea_admin2"
PASSWORD = "admin123"
TOKEN_NAME = "orchestra-runner"


async def main() -> None:
    auth = base64.b64encode(f"{USER}:{PASSWORD}".encode()).decode()
    headers = {
        "Authorization": f"Basic {auth}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }

    async with async_playwright() as pw:
        api = await pw.request.new_context(
            base_url=GITEA_URL,
            extra_http_headers=headers,
        )

        # Delete existing token if present (ignore errors)
        del_resp = await api.delete(f"/api/v1/users/{USER}/tokens/{TOKEN_NAME}")
        print("delete existing token status:", del_resp.status)

        # Create new token
        resp = await api.post(
            f"/api/v1/users/{USER}/tokens",
            data={"name": TOKEN_NAME, "scopes": ["all"]},
        )
        print("create token status:", resp.status)
        body = await resp.text()
        print("response body:", body[:1000])

        await api.dispose()


if __name__ == "__main__":
    asyncio.run(main())

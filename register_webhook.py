"""Register Gitea webhook for the demo repo, pointing to Orchestra runner."""

from __future__ import annotations

import asyncio
import base64

from playwright.async_api import APIRequestContext, async_playwright

GITEA_URL = "http://localhost:57124"
RUNNER_INTERNAL_URL = "http://ai-orchestra-runner:5647/webhook/"
USER = "gitea_admin2"
PASSWORD = "admin123"
REPO = "ai-orchestra-demo"
WEBHOOK_SECRET = "983bda727e705f399e5cf8bda1449bf45efabb984f8488801eb9a87c8e39093d"


async def main() -> None:
    auth = base64.b64encode(f"{USER}:{PASSWORD}".encode()).decode()
    headers = {
        "Authorization": f"Basic {auth}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }

    async with async_playwright() as pw:
        api: APIRequestContext = await pw.request.new_context(
            base_url=GITEA_URL,
            extra_http_headers=headers,
        )

        # List existing hooks
        resp = await api.get(f"/api/v1/repos/{USER}/{REPO}/hooks")
        print("List hooks:", resp.status)
        if resp.status < 400:
            hooks = await resp.json()
            for h in hooks:
                print(" existing hook:", h.get("id"), h.get("config", {}).get("url"), h.get("active"))
                if h.get("active"):
                    print("Webhook already active, skipping registration")
                    await api.dispose()
                    return

        # Register webhook
        resp = await api.post(
            f"/api/v1/repos/{USER}/{REPO}/hooks",
            data={
                "type": "gitea",
                "config": {
                    "url": RUNNER_INTERNAL_URL,
                    "content_type": "json",
                    "secret": WEBHOOK_SECRET,
                },
                "events": ["issue_comment", "pull_request_comment", "issues", "pull_request"],
                "active": True,
            },
        )
        print("Register webhook:", resp.status)
        if resp.status >= 400:
            print(await resp.text())
        else:
            hook = await resp.json()
            print("Webhook registered:", hook.get("id"), hook.get("config", {}).get("url"))

        await api.dispose()


if __name__ == "__main__":
    asyncio.run(main())

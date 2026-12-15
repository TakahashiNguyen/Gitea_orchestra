"""Interact with Gitea Orchestra via issues/PRs to build a todo list app."""

from __future__ import annotations

import asyncio
import base64

from playwright.async_api import APIRequestContext, async_playwright

GITEA_URL = "http://localhost:57124"
USER = "gitea_admin2"
PASSWORD = "admin123"
REPO = "ai-orchestra-demo"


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

        # Verify access
        resp = await api.get("/api/v1/user")
        print("GET /api/v1/user:", resp.status)
        if resp.status >= 400:
            print(await resp.text())
            await api.dispose()
            return
        user = await resp.json()
        print("Logged in as:", user.get("login"))

        # Verify repo access
        resp = await api.get(f"/api/v1/repos/{USER}/{REPO}")
        print("GET repo:", resp.status)
        repo = await resp.json()
        print("Repo:", repo.get("full_name"), "html_url:", repo.get("html_url"))

        # Create an issue asking orchestra to build a todo list app
        issue_title = "[Todo] Build a simple todo list application"
        issue_body = """Please build a simple todo list application with the following features:

1. Add a new todo item
2. List all todo items
3. Mark a todo item as completed
4. Delete a todo item

The app should be a simple web application (Python/Flask or plain HTML+JS) with a clean UI.
"""
        resp = await api.post(
            f"/api/v1/repos/{USER}/{REPO}/issues",
            data={"title": issue_title, "body": issue_body},
        )
        print("Create issue:", resp.status)
        if resp.status >= 400:
            print(await resp.text())
            await api.dispose()
            return
        issue = await resp.json()
        issue_number = issue["number"]
        print(f"Created issue #{issue_number}: {issue_title}")
        print("Issue URL:", issue.get("html_url"))

        # Post trigger comment to start orchestra
        trigger = "/orchestra propose Build a simple todo list application with add, list, complete, delete features"
        resp = await api.post(
            f"/api/v1/repos/{USER}/{REPO}/issues/{issue_number}/comments",
            data={"body": trigger},
        )
        print("Post trigger comment:", resp.status)
        if resp.status >= 400:
            print(await resp.text())
        else:
            print("Trigger comment posted successfully")

        await api.dispose()
        print("\nDone. Check the issue page:", f"{GITEA_URL}/{USER}/{REPO}/issues/{issue_number}")


if __name__ == "__main__":
    asyncio.run(main())

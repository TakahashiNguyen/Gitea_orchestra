"""Get Gitea access token via Playwright browser session."""

from __future__ import annotations

import asyncio
import re
import sys

from playwright.async_api import async_playwright

GITEA_URL = "http://localhost:57124"
USER = "gitea_admin2"
PASSWORD = "admin123"


async def main() -> None:
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        context = await browser.new_context()
        page = await context.new_page()

        # Log in
        await page.goto(f"{GITEA_URL}/user/login")
        await page.fill('input[name="user_name"]', USER)
        await page.fill('input[name="password"]', PASSWORD)
        await page.click('button:has-text("Sign In")')
        await page.wait_for_url(f"{GITEA_URL}/", timeout=30000)
        print("Logged in as", USER)

        # Go to applications/tokens page (try a few known paths)
        for path in ["/user/settings/applications", "/user/settings/tokens", "/user/settings"]:
            try:
                await page.goto(f"{GITEA_URL}{path}")
                await page.wait_for_selector('input[name="token_name"]', timeout=5000)
                print(f"Found token form at {path}")
                break
            except Exception:
                print(f"Not at {path}")
                continue
        else:
            content = await page.content()
            await page.screenshot(path="token_page.png")
            print("Could not find token form. Saved screenshot to token_page.png")
            print("Page title:", await page.title())
            print("URL:", page.url)
            sys.exit(1)

        # Create a new token
        await page.fill('input[name="token_name"]', "orchestra-runner")
        await page.click('button:has-text("Generate Token")')

        # Wait for token to appear
        await page.wait_for_timeout(2000)
        content = await page.content()

        # Try to find the token value in the page
        match = re.search(r'[a-f0-9]{40,}', content)
        if match:
            print(f"TOKEN={match.group(0)}")
        else:
            # Print a portion around "Generate Token" or token display
            print("Could not find token in page content")
            # Look for any long hex string
            tokens = re.findall(r'[A-Za-z0-9]{32,}', content)
            for t in tokens[:10]:
                print("candidate:", t)

        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())

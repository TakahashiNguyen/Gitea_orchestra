---
name: run-playwright-tests
description: "Run Playwright tests with Edge browser"
disable-model-invocation: true
---

# Run Playwright Tests Skill

Runs the Playwright E2E test suite with Microsoft Edge browser configuration.

## Usage

```
/run-playwright-tests
```

## What it does

1. Ensures Playwright is installed with Chromium/Edge
2. Runs Playwright tests with `--browser=chromium --browser-channel=msedge`
3. Uses pytest configuration from `pytest.ini`:
   - `asyncio_mode=strict`
   - `asyncio_default_test_loop_scope=session`
4. Reports test results

## Prerequisites

- Playwright installed: `playwright install chromium`
- Microsoft Edge browser available
- Gitea instance running (for integration tests)
- Test database/services configured

## Test Categories

- `tests/e2e/test_gitea_login_playwright.py` - Login flow tests (8 tests with parametrization)
- `tests/e2e/test_gitea_admin_flow.py` - Full admin flow tests (44 tests with parametrization)
- `tests/e2e/test_openai_webhook.py` - OpenAI webhook integration tests (5 tests)
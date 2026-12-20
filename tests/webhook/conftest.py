"""Conftest fixtures for webhook tests.

NOTE: This module provides test fixtures. The module-level functions are
deliberately not prefixed with _ to match the pattern in tests/conftest.py
for pytest fixtures that need to be importable by tests.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
from typing import TYPE_CHECKING

import pytest_asyncio
from httpx import ASGITransport, AsyncClient

# Set test environment variables BEFORE importing src modules
os.environ.setdefault("GITEA_WEBHOOK_SECRET", "test-webhook-secret-32-chars-long")
os.environ.setdefault("ANTHROPIC_API_KEY", "test-anthropic-key-32-chars-long")
os.environ.setdefault("GITEA_RUNNER_TOKEN", "runner-token-16-chars")
os.environ.setdefault("GITEA_ROOT_URL", "http://localhost:3000/")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379")
os.environ.setdefault("LOG_LEVEL", "DEBUG")
os.environ.setdefault("SANDBOX_RUNTIME", "runsc")
os.environ.pop("GITEA_TOKEN", None)

# Must come after env setup for settings validation
from fastapi import FastAPI

from src.webhook.claude_hook import claude_hook_router
from src.webhook.webhook import webhook_router


def webhook_headers(
    payload: dict[str, str | int | dict[str, str | int]],
) -> dict[str, str]:
    """Generate webhook headers with valid HMAC signature for a given payload."""
    secret = "test-webhook-secret-32-chars-long"
    body = json.dumps(payload).encode()
    signature = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return {
        "X-Gitea-Signature": signature,
        "X-Gitea-Delivery": "test-delivery-123",
        "Content-Type": "application/json",
    }


def webhook_headers_raw(payload: dict[str, str | int | dict[str, str | int]]) -> dict[str, str]:
    """Generate webhook headers with raw hex HMAC signature (no sha256= prefix)."""
    from src.config import settings  # noqa: PLC0415

    secret = settings.GITEA_WEBHOOK_SECRET
    body = json.dumps(payload).encode()
    signature = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return {
        "X-Gitea-Signature": signature,
        "X-Gitea-Delivery": "test-delivery-123",
        "Content-Type": "application/json",
    }


if TYPE_CHECKING:
    from collections.abc import AsyncGenerator


@pytest_asyncio.fixture(scope="function")
async def async_client() -> AsyncGenerator[AsyncClient, None]:
    """Async HTTP client for API testing with webhook router."""
    # Create a minimal FastAPI app for testing
    app = FastAPI(title="AI Orchestra Runner", version="1.0.0")

    # Include the webhook router directly
    app.include_router(webhook_router, prefix="/webhook", tags=["webhook"])
    app.include_router(claude_hook_router, prefix="/claude-hook", tags=["claude-hook"])

    @app.get("/healthz", tags=["health"])
    async def health_check() -> dict[str, str]:
        """Health check endpoint."""
        return {"status": "healthy", "service": "ai-orchestra-runner", "version": "1.0.0"}

    @app.get("/readyz", tags=["health"])
    async def readiness_check() -> dict[str, str]:
        """Read readiness check endpoint."""
        return {"status": "ready", "service": "ai-orchestra-runner"}

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client

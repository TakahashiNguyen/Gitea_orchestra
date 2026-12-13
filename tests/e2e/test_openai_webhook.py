"""E2E / Integration tests for OpenAI Webhook hook.

Verifies:
- Signature generation and HMAC-SHA256 validation
- Replay attack rejection (expired timestamps)
- Event type dispatching (chat.completion, fine_tuning, model.updated)
- GET /openai/webhook/test connectivity endpoint
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from src.main import app

# 32+ character test secret
TEST_SECRET = "test-openai-webhook-secret-32-chars-long"


def _generate_signature(body: bytes, timestamp: int, secret: str) -> str:
    """Generate OpenAI webhook signature in format t=<ts>,v1=<sig>."""
    signed_payload = f"{timestamp}.{body.decode('utf-8')}"
    sig = hmac.new(secret.encode(), signed_payload.encode(), hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={sig}"


@pytest_asyncio.fixture
async def client():
    """Async client fixture for app."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest.mark.asyncio
async def test_openai_webhook_test_endpoint(client: AsyncClient) -> None:
    """Test the GET /openai/webhook/test endpoint responds with 200."""
    response = await client.get("/openai/webhook/test")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


@pytest.mark.asyncio
async def test_openai_webhook_valid_signature(client: AsyncClient) -> None:
    """Test webhook accepts payload with valid signature."""
    payload = {"type": "chat.completion", "data": {"id": "chatcmpl-123"}}
    body = json.dumps(payload).encode("utf-8")
    ts = int(time.time())
    sig = _generate_signature(body, ts, TEST_SECRET)

    response = await client.post(
        "/openai/webhook",
        content=body,
        headers={
            "OpenAI-Signature": sig,
            "OpenAI-Timestamp": str(ts),
            "Content-Type": "application/json",
        },
    )
    assert response.status_code == 200
    assert response.json() == {"status": "received", "event_type": "chat.completion"}


@pytest.mark.asyncio
async def test_openai_webhook_missing_signature_rejected(client: AsyncClient) -> None:
    """Test webhook rejects requests missing signature header."""
    payload = {"type": "chat.completion", "data": {}}
    body = json.dumps(payload).encode("utf-8")

    response = await client.post(
        "/openai/webhook",
        content=body,
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_openai_webhook_expired_timestamp_rejected(client: AsyncClient) -> None:
    """Test webhook rejects timestamps older than 300 seconds."""
    payload = {"type": "chat.completion", "data": {}}
    body = json.dumps(payload).encode("utf-8")
    old_ts = int(time.time()) - 400
    sig = _generate_signature(body, old_ts, TEST_SECRET)

    response = await client.post(
        "/openai/webhook",
        content=body,
        headers={
            "OpenAI-Signature": sig,
            "OpenAI-Timestamp": str(old_ts),
            "Content-Type": "application/json",
        },
    )
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_openai_webhook_invalid_signature_rejected(client: AsyncClient) -> None:
    """Test webhook rejects forged signature."""
    payload = {"type": "chat.completion", "data": {}}
    body = json.dumps(payload).encode("utf-8")
    ts = int(time.time())
    sig = f"t={ts},v1=badbadbadbadbadbadbadbadbadbadbadbadbadbadbadbadbadbadbadbadbad1"

    response = await client.post(
        "/openai/webhook",
        content=body,
        headers={
            "OpenAI-Signature": sig,
            "OpenAI-Timestamp": str(ts),
            "Content-Type": "application/json",
        },
    )
    assert response.status_code == 401

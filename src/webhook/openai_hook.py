"""OpenAI Webhook Handler.

Handles incoming webhooks from OpenAI (e.g., chat completion callbacks,
fine-tuning events) with signature verification.
"""

import hashlib
import hmac
import json
import time
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status

from src.config import settings
from src.observability.logging import get_logger

logger = get_logger(__name__)

router = APIRouter()

# OpenAI webhook signature header
_OPENAI_SIGNATURE_HEADER = "OpenAI-Signature"
# OpenAI webhook timestamp header
_OPENAI_TIMESTAMP_HEADER = "OpenAI-Timestamp"
# Max age of webhook in seconds (5 minutes default)
_MAX_WEBHOOK_AGE = 300

# Error messages (TRY003: long messages must not be inline)
_MSG_MISSING_SIGNATURE = "Missing t or v1 in signature"
_MSG_MISSING_T_HEADER = "Missing OpenAI webhook signature"
_MSG_MISSING_TS_HEADER = "Missing OpenAI webhook timestamp"
_MSG_INVALID_TS_FORMAT = "Invalid timestamp format"
_MSG_WEBHOOK_TOO_OLD = "Webhook timestamp too old"
_MSG_TIMESTAMP_MISMATCH = "Timestamp mismatch in signature"
_MSG_INVALID_SIG_FORMAT = "Invalid signature format"
_MSG_INVALID_SIGNATURE = "Invalid OpenAI webhook signature"


async def verify_openai_signature(
    request: Request,
    openai_signature: str | None = Header(None, alias=_OPENAI_SIGNATURE_HEADER),
    openai_timestamp: str | None = Header(None, alias=_OPENAI_TIMESTAMP_HEADER),
) -> bytes:
    """Verify OpenAI webhook signature.

    OpenAI sends the signature in the OpenAI-Signature header as:
    t=<timestamp>,v1=<signature>

    Args:
        request: FastAPI request object.
        openai_signature: The OpenAI-Signature header value.
        openai_timestamp: The OpenAI-Timestamp header value.

    Returns:
        The raw request body bytes.

    Raises:
        HTTPException: If signature verification fails.
    """
    body = await request.body()

    if not settings.OPENAI_WEBHOOK_SECRET:
        logger.warning("OpenAI webhook secret not configured, skipping verification")
        return body

    if not openai_signature:
        logger.warning("Missing OpenAI-Signature header")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=_MSG_MISSING_T_HEADER,
        )

    if not openai_timestamp:
        logger.warning("Missing OpenAI-Timestamp header")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=_MSG_MISSING_TS_HEADER,
        )

    # Verify timestamp is not too old (replay attack protection)
    try:
        timestamp = int(openai_timestamp)
    except ValueError:
        logger.warning("Invalid OpenAI-Timestamp format")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=_MSG_INVALID_TS_FORMAT,
        ) from None

    current_time = int(time.time())
    if abs(current_time - timestamp) > _MAX_WEBHOOK_AGE:
        logger.warning("OpenAI webhook timestamp too old", age=abs(current_time - timestamp))
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=_MSG_WEBHOOK_TOO_OLD,
        )

    # Parse signature: "t=<timestamp>,v1=<signature>"
    try:
        parts = dict(part.split("=", 1) for part in openai_signature.split(","))
        provided_timestamp = parts.get("t")
        provided_signature = parts.get("v1")

        if not provided_timestamp or not provided_signature:
            raise ValueError(_MSG_MISSING_SIGNATURE)

        if provided_timestamp != openai_timestamp:
            logger.warning("Timestamp mismatch in OpenAI signature")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=_MSG_TIMESTAMP_MISMATCH,
            )
    except (ValueError, AttributeError) as e:
        logger.warning("Invalid OpenAI signature format", error=str(e))
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=_MSG_INVALID_SIG_FORMAT,
        ) from e

    # Compute expected signature: HMAC-SHA256 of "timestamp.body"
    signed_payload = f"{openai_timestamp}.{body.decode('utf-8')}"
    expected_signature = hmac.new(
        settings.OPENAI_WEBHOOK_SECRET.encode(),
        signed_payload.encode(),
        hashlib.sha256,
    ).hexdigest()

    # Compare signatures (constant time comparison)
    if not hmac.compare_digest(provided_signature, expected_signature):
        logger.warning("Invalid OpenAI webhook signature")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=_MSG_INVALID_SIGNATURE,
        )

    logger.debug("OpenAI webhook signature verified successfully")
    return body


@router.post("", status_code=status.HTTP_200_OK)
async def handle_openai_webhook(
    _request: Request,
    body: bytes = Depends(verify_openai_signature),
) -> dict[str, str]:
    """Handle incoming OpenAI webhook.

    OpenAI webhook events include:
    - chat.completion (for streaming responses)
    - fine_tuning.job.* (for fine-tuning events)
    - model.updated (for model changes)

    Returns:
        Acknowledgment response.
    """
    try:
        payload = json.loads(body.decode("utf-8"))
    except json.JSONDecodeError as e:
        logger.exception("Invalid JSON payload", error=str(e))
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid JSON payload",
        ) from e

    event_type = payload.get("type", "unknown")
    logger.info("Received OpenAI webhook", event_type=event_type)

    # Process based on event type
    if event_type == "chat.completion":
        await _handle_chat_completion(payload)
    elif event_type.startswith("fine_tuning.job."):
        await _handle_fine_tuning_event(payload)
    elif event_type == "model.updated":
        await _handle_model_updated(payload)
    else:
        logger.info("Unhandled OpenAI event type", event_type=event_type)

    return {"status": "received", "event_type": event_type}


async def _handle_chat_completion(payload: dict[str, Any]) -> None:
    """Handle chat completion webhook from OpenAI."""
    data = payload.get("data", {})
    completion_id = data.get("id")
    logger.info("Processing chat completion", completion_id=completion_id)
    # In production, this would forward to the orchestra for response processing
    # For now, we just log and acknowledge


async def _handle_fine_tuning_event(payload: dict[str, Any]) -> None:
    """Handle fine-tuning job events from OpenAI."""
    data = payload.get("data", {})
    job_id = data.get("id")
    status_value = data.get("status")
    logger.info("Processing fine-tuning event", job_id=job_id, status=status_value)
    # In production, this could trigger model update in the system


async def _handle_model_updated(payload: dict[str, Any]) -> None:
    """Handle model updated event from OpenAI."""
    data = payload.get("data", {})
    model_id = data.get("id")
    logger.info("Processing model updated event", model_id=model_id)
    # In production, this could refresh model cache


@router.get("/test", tags=["openai-webhook"])
async def test_openai_webhook() -> dict[str, str]:
    """Test endpoint to verify OpenAI webhook endpoint is reachable."""
    return {
        "status": "ok",
        "message": "OpenAI webhook endpoint is reachable",
        "service": "ai-orchestra-runner",
    }

"""Webhook signature verification for Gitea webhooks.

Provides HMAC-SHA256 verification of incoming webhook signatures.
"""

from __future__ import annotations

import hashlib
import hmac
from typing import TYPE_CHECKING

from fastapi import Header, HTTPException, Request, status

from src.config import settings
from src.observability.logging import LoggingConfig

if TYPE_CHECKING:
    from structlog.stdlib import BoundLogger


class WebhookSignatureVerifier:
    """Verifies Gitea webhook HMAC signatures."""

    @staticmethod
    async def verify(
        request: Request,
        x_gitea_signature: str | None = Header(None, alias="X-Gitea-Signature"),
    ) -> bytes:
        """Verify Gitea webhook HMAC signature.

        Gitea sends signature as `sha256=<hex_digest>` or raw hex digest.

        Args:
            request: FastAPI request object.
            x_gitea_signature: X-Gitea-Signature header value.

        Returns:
            Request body bytes if verification passes.

        Raises:
            HTTPException: If signature is missing or invalid.
        """
        logger: BoundLogger = LoggingConfig.get_logger(__name__)
        body = await request.body()

        # No secret configured -> local dev, accept without verification
        if not settings.GITEA_WEBHOOK_SECRET:
            logger.debug("Webhook secret not configured, skipping verification")
            return body

        if not x_gitea_signature:
            logger.warning("Missing X-Gitea-Signature header")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Missing webhook signature",
            )

        # Gitea's X-Gitea-Signature is bare lowercase hex digest (no prefix)
        # X-Hub-Signature-256 uses "sha256=" prefix but we prefer X-Gitea-Signature
        signature = x_gitea_signature.strip()
        if signature.lower().startswith("sha256="):
            signature = signature.split("=", 1)[1]

        # Compute expected HMAC-SHA256
        expected_signature = hmac.new(
            settings.GITEA_WEBHOOK_SECRET.encode(),
            body,
            hashlib.sha256,
        ).hexdigest()

        # Constant-time comparison
        if not hmac.compare_digest(signature, expected_signature):
            logger.warning(
                "Invalid webhook signature - mismatch",
                received_preview=signature[:16],
            )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid webhook signature",
            )

        logger.debug("Webhook signature verified successfully")
        return body

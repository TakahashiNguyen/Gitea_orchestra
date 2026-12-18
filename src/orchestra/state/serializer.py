"""State serializer for encoding/decoding orchestra state to/from Gitea comments.

Uses gzip + base64url + HMAC-SHA256 for integrity and tamper detection.
Format: v1:<base64_payload>:<signature>
"""

from __future__ import annotations

import base64
import gzip
import hashlib
import hmac
import json
import re
from typing import TYPE_CHECKING

from src.config import settings

if TYPE_CHECKING:
    from src.orchestra.state.serialization import MinimalOrchestraState


class StateSerializer:
    """State serializer for encoding/decoding orchestra state to/from Gitea comments.

    Uses gzip + base64url + HMAC-SHA256 for integrity and tamper detection.
    Format: v1:<base64_payload>:<signature>
    """

    _WEBHOOK_SECRET_MISSING = "GITEA_WEBHOOK_SECRET not configured"

    @staticmethod
    def _get_hmac_key() -> bytes:
        """Get HMAC key from settings.

        Returns:
            HMAC key as bytes.
        """
        secret = settings.GITEA_WEBHOOK_SECRET
        if not secret:
            raise ValueError(StateSerializer._WEBHOOK_SECRET_MISSING)
        return secret.encode("utf-8")

    @staticmethod
    def _sign_data(data: bytes) -> str:
        """Sign data with HMAC-SHA256.

        Args:
            data: Data to sign.

        Returns:
            Base64url-encoded signature.
        """
        key = StateSerializer._get_hmac_key()
        signature = hmac.new(key, data, hashlib.sha256).digest()
        return base64.urlsafe_b64encode(signature).decode("ascii").rstrip("=")

    @staticmethod
    def _verify_signature(data: bytes, signature: str) -> bool:
        """Verify HMAC-SHA256 signature.

        Args:
            data: Data that was signed.
            signature: Base64url-encoded signature to verify.

        Returns:
            True if signature is valid.
        """
        expected = StateSerializer._sign_data(data)
        return hmac.compare_digest(expected, signature)

    @staticmethod
    def encode_state_for_comment(state: MinimalOrchestraState) -> str:
        """Encode minimal state for embedding in a Gitea comment.

        Process: JSON -> gzip -> base64url -> HMAC signature
        Format: v1:<base64_payload>:<signature>

        Args:
            state: Minimal orchestra state to encode.

        Returns:
            Encoded string ready for comment embedding.
        """
        # Serialize to JSON
        json_str = state.model_dump_json(exclude_none=True)
        json_bytes = json_str.encode("utf-8")

        # Compress with gzip
        compressed = gzip.compress(json_bytes)

        # Base64url encode
        payload_b64 = base64.urlsafe_b64encode(compressed).decode("ascii").rstrip("=")

        # Sign the payload
        signature = StateSerializer._sign_data(payload_b64.encode("ascii"))

        # Combine: version:payload:signature
        return f"v1:{payload_b64}:{signature}"

    @staticmethod
    def decode_state_from_comment(encoded: str) -> MinimalOrchestraState | None:
        """Decode state from comment marker.

        Validates HMAC signature, decompresses, and parses JSON.

        Args:
            encoded: Encoded string from comment (format: v1:<payload>:<signature>).

        Returns:
            MinimalOrchestraState if valid, None if invalid/tampered.
        """
        try:
            # Parse format: v1:payload:signature
            _EXPECTED_PARTS = 3
            parts = encoded.split(":")
            if len(parts) != _EXPECTED_PARTS:
                return None
            version, payload_b64, signature = parts

            if version != "v1":
                return None

            # Verify signature
            if not StateSerializer._verify_signature(payload_b64.encode("ascii"), signature):
                return None

            # Decode base64url
            # Add padding if needed
            padding = "=" * (-len(payload_b64) % 4)
            compressed = base64.urlsafe_b64decode(payload_b64 + padding)

            # Decompress
            json_bytes = gzip.decompress(compressed)

            # Parse JSON
            json_str = json_bytes.decode("utf-8")
            data = json.loads(json_str)

            # Import here to avoid circular import
            from src.orchestra.state.serialization import MinimalOrchestraState

            return MinimalOrchestraState(**data)

        except (ValueError, TypeError, json.JSONDecodeError, KeyError, OSError):
            # Invalid encoding, base64, gzip, JSON, signature, or validation error.
            # Do not catch KeyboardInterrupt/SystemExit (allows clean shutdown).
            return None

    @staticmethod
    def extract_state_marker(comment_body: str) -> str | None:
        """Extract ORCHESTRA_STATE marker from comment body.

        Args:
            comment_body: Full comment text.

        Returns:
            Encoded state string if found, None otherwise.
        """
        # Pattern: <!-- ORCHESTRA_STATE:v1:... -->
        pattern = r"<!--\s*ORCHESTRA_STATE:([^>]+)\s*-->"
        match = re.search(pattern, comment_body)
        if match:
            return match.group(1).strip()
        return None

    @staticmethod
    def embed_state_marker(comment_body: str, encoded_state: str) -> str:
        """Embed or update ORCHESTRA_STATE marker in comment body.

        Args:
            comment_body: Original comment body.
            encoded_state: Encoded state string.

        Returns:
            Updated comment body with marker.
        """
        marker = f"<!-- ORCHESTRA_STATE:{encoded_state} -->"

        # Try to replace existing marker
        pattern = r"<!--\s*ORCHESTRA_STATE:[^>]+\s*-->"
        if re.search(pattern, comment_body):
            return re.sub(pattern, marker, comment_body)

        # Append new marker at the end
        return comment_body.rstrip() + "\n\n" + marker

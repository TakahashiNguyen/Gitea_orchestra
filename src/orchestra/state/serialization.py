"""State serialization for stateless orchestra.

Encodes minimal OrchestraState to hidden comment markers and decodes back.
Uses gzip + base64url + HMAC-SHA256 for integrity and tamper detection.
"""

from __future__ import annotations

import base64
import contextlib
import gzip
import hashlib
import hmac
import json
import re
from typing import Any

from pydantic import BaseModel, Field

from src.config import settings
from src.orchestra.state.agent_role import AgentRole
from src.orchestra.state.orchestra_state import OrchestraState
from src.orchestra.state.solution_proposal import SolutionProposal
from src.webhook.models import (
    AnyPayload,
    IssueCommentPayload,
    IssuesPayload,
    PullRequestCommentPayload,
    PullRequestPayload,
)


class MinimalOrchestraState(BaseModel):
    """Minimal state needed to resume orchestra workflow from a comment.

    Only includes fields required for resumption - excludes thinking_logs,
    execution_result, and other transient/verbose data.
    """

    delivery_id: str = Field(..., description="Unique delivery identifier")
    event_type: str = Field(..., description="Webhook event type")
    trigger_command: str | None = Field(
        None, description="Trigger command that started this orchestration"
    )
    status: str = Field(..., description="Current workflow status")
    agent_roles: list[str] = Field(
        default_factory=list, description="Agent roles that have been invoked"
    )
    proposals: list[dict[str, Any]] = Field(default_factory=list, description="Solution proposals")
    human_selection: dict[str, Any] | None = Field(
        None, description="Human selection for execution"
    )
    repo_info: dict[str, Any] = Field(
        default_factory=dict, description="Repository info (owner, name)"
    )
    issue_or_pr_info: dict[str, Any] = Field(
        default_factory=dict, description="Issue/PR info (type, number)"
    )

    # Persisted Gitea context for checkpoint recovery (when payload is lost)
    gitea_owner: str = Field(default="", description="Repository owner login")
    gitea_repo: str = Field(default="", description="Repository name")
    gitea_issue_number: int | None = Field(default=None, description="Issue number")
    gitea_pr_number: int | None = Field(default=None, description="Pull request number")

    @classmethod
    def from_orchestra_state(cls, state: OrchestraState) -> MinimalOrchestraState:
        """Create minimal state from full OrchestraState.

        Args:
            state: Full orchestra state.

        Returns:
            MinimalOrchestraState with only resumable fields.
        """
        # Use already-populated repo_info and issue_or_pr_info from state
        # (set by supervisor during routing) instead of re-extracting from payload
        proposals_dict = cls._convert_proposals(state.proposals)
        agent_roles_str = cls._convert_agent_roles(state.agent_roles)

        # Convert repo_info and issue_or_pr_info if they are already dicts
        repo_info = state.repo_info or {}
        issue_or_pr_info = state.issue_or_pr_info or {}

        # Include persisted Gitea context for checkpoint recovery
        return cls(
            delivery_id=state.delivery_id,
            event_type=state.event_type,
            trigger_command=state.trigger_command,
            status=state.status,
            agent_roles=agent_roles_str,
            proposals=proposals_dict,
            human_selection=state.human_selection,
            repo_info=repo_info,
            issue_or_pr_info=issue_or_pr_info,
            # Persisted Gitea fields for fallback when payload is lost
            gitea_owner=state.gitea_owner or "",
            gitea_repo=state.gitea_repo or "",
            gitea_issue_number=state.gitea_issue_number,
            gitea_pr_number=state.gitea_pr_number,
        )

    @staticmethod
    def _extract_repo_info(payload: AnyPayload | None) -> dict[str, Any]:
        """Extract repository info from payload."""
        repo_info: dict[str, Any] = {}
        if payload and getattr(payload, "repository", None):
            owner = payload.repository.owner
            if hasattr(owner, "login") and owner is not None:
                repo_info["owner"] = owner.login
            else:
                repo_info["owner"] = str(owner) if owner else ""
            repo_info["name"] = payload.repository.name
        return repo_info

    @staticmethod
    def _extract_issue_pr_info(payload: AnyPayload | None, event_type: str) -> dict[str, Any]:
        """Extract issue/PR info from payload."""
        if payload is None:
            return {}
        if event_type in ["issue_comment", "issues"] and isinstance(
            payload, (IssueCommentPayload, IssuesPayload)
        ):
            return {"type": "issue", "number": payload.issue.number}
        if event_type in ["pull_request_comment", "pull_request"] and isinstance(
            payload, (PullRequestCommentPayload, PullRequestPayload)
        ):
            return {"type": "pull_request", "number": payload.pull_request.number}
        return {}

    @staticmethod
    def _convert_proposals(proposals: list[Any]) -> list[dict[str, Any]]:
        """Convert proposals to dicts."""
        result = []
        for p in proposals:
            if hasattr(p, "model_dump"):
                result.append(p.model_dump())
            elif isinstance(p, dict):
                result.append(p)
            else:
                result.append(p.__dict__)
        return result

    @staticmethod
    def _convert_agent_roles(agent_roles: list[Any]) -> list[str]:
        """Convert agent roles to strings."""
        result = []
        for role in agent_roles:
            if hasattr(role, "value"):
                result.append(role.value)
            else:
                result.append(str(role))
        return result

    def to_orchestra_state(self) -> OrchestraState:
        """Convert back to OrchestraState (with defaults for missing fields).

        Returns:
            OrchestraState reconstructed from minimal state.
        """
        # Convert agent_roles back to enum
        agent_roles = []
        for role_str in self.agent_roles:
            with contextlib.suppress(ValueError):
                agent_roles.append(AgentRole(role_str))

        # Convert proposals back to SolutionProposal objects
        proposals = []
        for p in self.proposals:
            if isinstance(p, dict):
                proposals.append(SolutionProposal(**p))
            elif hasattr(p, "model_dump"):
                proposals.append(p)
            else:
                proposals.append(SolutionProposal(**p.__dict__))

        return OrchestraState(
            event_type=self.event_type,
            payload=None,
            trigger_command=self.trigger_command,
            delivery_id=self.delivery_id,
            agent_roles=agent_roles,
            agent_outputs={},
            proposals=proposals,
            human_selection=self.human_selection,
            selected_proposal=None,
            execution_result=None,
            status=self.status,
            error=None,
            thinking_logs=[],
            repo_info=self.repo_info,
            issue_or_pr_info=self.issue_or_pr_info,
            # Restore persisted Gitea context so downstream nodes (proposal
            # posting, sandbox clone) can resolve the target without the payload.
            gitea_owner=self.gitea_owner,
            gitea_repo=self.gitea_repo,
            gitea_issue_number=self.gitea_issue_number,
            gitea_pr_number=self.gitea_pr_number,
        )


_WEBHOOK_SECRET_MISSING = "GITEA_WEBHOOK_SECRET not configured"


def _get_hmac_key() -> bytes:
    """Get HMAC key from settings.

    Returns:
        HMAC key as bytes.
    """
    secret = settings.GITEA_WEBHOOK_SECRET
    if not secret:
        raise ValueError(_WEBHOOK_SECRET_MISSING)
    return secret.encode("utf-8")


def _sign_data(data: bytes) -> str:
    """Sign data with HMAC-SHA256.

    Args:
        data: Data to sign.

    Returns:
        Base64url-encoded signature.
    """
    key = _get_hmac_key()
    signature = hmac.new(key, data, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(signature).decode("ascii").rstrip("=")


def _verify_signature(data: bytes, signature: str) -> bool:
    """Verify HMAC-SHA256 signature.

    Args:
        data: Data that was signed.
        signature: Base64url-encoded signature to verify.

    Returns:
        True if signature is valid.
    """
    expected = _sign_data(data)
    return hmac.compare_digest(expected, signature)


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
    signature = _sign_data(payload_b64.encode("ascii"))

    # Combine: version:payload:signature
    return f"v1:{payload_b64}:{signature}"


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
        if not _verify_signature(payload_b64.encode("ascii"), signature):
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

        return MinimalOrchestraState(**data)

    except (ValueError, TypeError, json.JSONDecodeError, KeyError, OSError):
        # Invalid encoding, base64, gzip, JSON, signature, or validation error.
        # Do not catch KeyboardInterrupt/SystemExit (allows clean shutdown).
        return None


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

"""State serialization for stateless orchestra.

Encodes minimal OrchestraState to hidden comment markers and decodes back.
Uses gzip + base64url + HMAC-SHA256 for integrity and tamper detection.
"""

from __future__ import annotations

import contextlib
import importlib
from typing import TYPE_CHECKING, Any, cast

from pydantic import BaseModel, Field

from src.orchestra.state.agent_role import AgentRole
from src.orchestra.state.orchestra_state import OrchestraState
from src.orchestra.state.solution_proposal import SolutionProposal
from src.webhook.models.payloads.issue_comment_payload import IssueCommentPayload
from src.webhook.models.payloads.issues_payload import IssuesPayload
from src.webhook.models.payloads.pull_request_comment_payload import PullRequestCommentPayload
from src.webhook.models.payloads.pull_request_payload import PullRequestPayload

if TYPE_CHECKING:
    from src.orchestra.state.serializer import StateSerializer
    from src.webhook.models.types import AnyPayload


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
            proposals.append(SolutionProposal(**p))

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

    @staticmethod
    def encode_state_for_comment(state: MinimalOrchestraState) -> str:
        """Encode minimal state for embedding in a Gitea comment.

        Args:
            state: Minimal orchestra state to encode.

        Returns:
            Encoded string ready for comment embedding.
        """
        return _serializer().encode_state_for_comment(state)

    @staticmethod
    def decode_state_from_comment(encoded: str) -> MinimalOrchestraState | None:
        """Decode state from comment marker.

        Args:
            encoded: Encoded string from comment (format: v1:<payload>:<signature>).

        Returns:
            MinimalOrchestraState if valid, None if invalid/tampered.
        """
        return _serializer().decode_state_from_comment(encoded)

    @staticmethod
    def extract_state_marker(comment_body: str) -> str | None:
        """Extract ORCHESTRA_STATE marker from comment body.

        Args:
            comment_body: Full comment text.

        Returns:
            Encoded state string if found, None otherwise.
        """
        return _serializer().extract_state_marker(comment_body)

    @staticmethod
    def embed_state_marker(comment_body: str, encoded_state: str) -> str:
        """Embed or update ORCHESTRA_STATE marker in comment body.

        Args:
            comment_body: Original comment body.
            encoded_state: Encoded state string.

        Returns:
            Updated comment body with marker.
        """
        return _serializer().embed_state_marker(comment_body, encoded_state)


def _serializer() -> type[StateSerializer]:
    """Return StateSerializer imported lazily (avoids circular import)."""
    module = importlib.import_module("src.orchestra.state.serializer")
    return cast("type[StateSerializer]", module.StateSerializer)

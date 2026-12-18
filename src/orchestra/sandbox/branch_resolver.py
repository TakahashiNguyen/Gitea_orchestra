"""Branch Resolver.

Resolves target branch from webhook payload or orchestra state.
All classes use strict typing with full type annotations and Google-style docstrings.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.orchestra.state.orchestra_state import OrchestraState
    from src.webhook.models.types import AnyPayload


class BranchResolver:
    """Resolves target branch from webhook payload or orchestra state.

    Attributes:
        default_branch: Default branch name when none can be determined.
    """

    _DEFAULT_BRANCH: str = "main"

    def __init__(self, default_branch: str = "main") -> None:
        """Initialize the branch resolver.

        Args:
            default_branch: Default branch name when none can be determined.
        """
        self._default_branch = default_branch

    def resolve(
        self, payload: AnyPayload | None, state: OrchestraState | None = None
    ) -> str | None:
        """Get target branch from payload or state.

        Args:
            payload: Webhook payload object (may be None during checkpoint recovery).
            state: Orchestra state with persisted Gitea context (used when payload is None).

        Returns:
            Target branch name or None.
        """
        if payload is not None:
            if hasattr(payload, "pull_request") and payload.pull_request:
                head = payload.pull_request.head
                return str(head.get("ref", "") if isinstance(head, dict) else head.ref)
            if hasattr(payload, "repository") and payload.repository:
                return str(payload.repository.default_branch)

        # Fallback from state
        if state is not None and state.gitea_pr_number is not None:
            return self._default_branch  # PR target branch
        if state is not None and state.gitea_issue_number is not None:
            return self._default_branch  # Default branch for issue

        return None

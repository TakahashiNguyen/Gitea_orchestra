"""Gitea Create PR Review Request Model.

Pydantic model for creating a PR review request.
"""

from __future__ import annotations

from pydantic import BaseModel


class CreatePRReviewRequest(BaseModel):
    """Request to create a PR review.

    Attributes:
        body: Review body text.
        event: Review event type (COMMENT, APPROVE, REQUEST_CHANGES).
    """

    body: str
    event: str = "COMMENT"  # COMMENT, APPROVE, REQUEST_CHANGES

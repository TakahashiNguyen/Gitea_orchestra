"""Gitea Create Issue Comment Request Model.

Pydantic model for creating an issue comment request.
"""

from __future__ import annotations

from pydantic import BaseModel


class CreateIssueCommentRequest(BaseModel):
    """Request to create an issue comment.

    Attributes:
        body: Comment body text.
    """

    body: str

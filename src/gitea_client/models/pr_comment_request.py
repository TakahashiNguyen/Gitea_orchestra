"""Gitea Create PR Comment Request Model.

Pydantic model for creating a PR comment request.
"""

from __future__ import annotations

from pydantic import BaseModel


class CreatePRCommentRequest(BaseModel):
    """Request to create a PR comment.

    Attributes:
        body: Comment body text.
    """

    body: str

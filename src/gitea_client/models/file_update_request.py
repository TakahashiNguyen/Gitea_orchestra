"""Gitea Update File Request Model.

Pydantic model for updating a file request.
"""

from __future__ import annotations

from pydantic import BaseModel


class UpdateFileRequest(BaseModel):
    """Request to update a file.

    Attributes:
        content: Base64 encoded file content.
        message: Commit message.
        sha: Current file SHA.
        branch: Target branch.
    """

    content: str  # base64 encoded
    message: str
    sha: str
    branch: str = "main"

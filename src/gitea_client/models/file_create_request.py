"""Gitea Create File Request Model.

Pydantic model for creating a file request.
"""

from __future__ import annotations

from pydantic import BaseModel


class CreateFileRequest(BaseModel):
    """Request to create a file.

    Attributes:
        content: Base64 encoded file content.
        message: Commit message.
        branch: Target branch.
    """

    content: str  # base64 encoded
    message: str
    branch: str = "main"

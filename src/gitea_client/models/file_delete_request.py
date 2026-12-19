"""Gitea Delete File Request Model.

Pydantic model for deleting a file request.
"""

from __future__ import annotations

from pydantic import BaseModel


class DeleteFileRequest(BaseModel):
    """Request to delete a file.

    Attributes:
        message: Commit message.
        sha: Current file SHA.
        branch: Target branch.
    """

    message: str
    sha: str
    branch: str = "main"

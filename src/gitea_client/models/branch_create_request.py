"""Gitea Create Branch Request Model.

Pydantic model for creating a branch request.
"""

from __future__ import annotations

from pydantic import BaseModel


class CreateBranchRequest(BaseModel):
    """Request to create a branch.

    Attributes:
        ref: Git ref (e.g., refs/heads/branch-name).
        sha: Commit SHA to branch from.
    """

    ref: str  # refs/heads/branch-name
    sha: str

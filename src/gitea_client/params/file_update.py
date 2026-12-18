"""Gitea Update File Parameters.

Data class for Gitea update file operation parameters.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class UpdateFileParams:
    """Parameters for updating a file.

    Attributes:
        owner: Repository owner.
        repo: Repository name.
        filepath: File path.
        content: New file content.
        message: Commit message.
        sha: File SHA.
        branch: Target branch.
    """

    owner: str
    repo: str
    filepath: str
    content: str
    message: str
    sha: str
    branch: str = "main"

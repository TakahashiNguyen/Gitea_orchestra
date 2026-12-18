"""Gitea Delete File Parameters.

Data class for Gitea delete file operation parameters.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class DeleteFileParams:
    """Parameters for deleting a file.

    Attributes:
        owner: Repository owner.
        repo: Repository name.
        filepath: File path.
        message: Commit message.
        sha: File SHA.
        branch: Target branch.
    """

    owner: str
    repo: str
    filepath: str
    message: str
    sha: str
    branch: str = "main"

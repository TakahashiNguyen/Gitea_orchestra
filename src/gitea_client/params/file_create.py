"""Gitea Create File Parameters.

Data class for Gitea create file operation parameters.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class CreateFileParams:
    """Parameters for creating a file.

    Attributes:
        owner: Repository owner.
        repo: Repository name.
        filepath: File path.
        content: File content.
        message: Commit message.
        branch: Target branch.
    """

    owner: str
    repo: str
    filepath: str
    content: str
    message: str
    branch: str = "main"

"""Gitea Tree Model.

Pydantic model for Gitea tree data.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import BaseModel

if TYPE_CHECKING:
    from src.gitea_client.models.file import GiteaFile


class GiteaTree(BaseModel):
    """Gitea tree model.

    Attributes:
        sha: Tree SHA.
        url: Tree API URL.
        tree: List of files/directories.
        truncated: Whether tree is truncated.
    """

    sha: str
    url: str
    tree: list[GiteaFile]
    truncated: bool = False

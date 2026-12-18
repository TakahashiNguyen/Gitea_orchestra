"""Gitea Branch Model.

Pydantic model for Gitea branch data.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import BaseModel

if TYPE_CHECKING:
    from src.gitea_client.models.commit import GiteaCommit


class GiteaBranch(BaseModel):
    """Gitea branch model.

    Attributes:
        name: Branch name.
        commit: Latest commit on branch.
        protected: Whether branch is protected.
    """

    name: str
    commit: GiteaCommit
    protected: bool = False

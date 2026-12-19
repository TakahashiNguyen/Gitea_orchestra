"""Gitea List PRs Parameters.

Data class for Gitea list pull requests operation parameters.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class ListPRsParams:
    """Parameters for listing pull requests.

    Attributes:
        owner: Repository owner.
        repo: Repository name.
        state: PR state (open, closed, all).
        page: Page number.
        limit: Items per page.
    """

    owner: str
    repo: str
    state: str = "open"
    page: int = 1
    limit: int = 20

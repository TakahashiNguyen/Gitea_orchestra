"""Gitea List Issues Parameters.

Data class for Gitea list issues operation parameters.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class ListIssuesParams:
    """Parameters for listing issues.

    Attributes:
        owner: Repository owner.
        repo: Repository name.
        state: Issue state (open, closed, all).
        labels: Comma-separated label names.
        page: Page number.
        limit: Items per page.
    """

    owner: str
    repo: str
    state: str = "open"
    labels: str | None = None
    page: int = 1
    limit: int = 20

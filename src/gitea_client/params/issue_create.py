"""Gitea Create Issue Parameters.

Data class for Gitea create issue operation parameters.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class CreateIssueParams:
    """Parameters for creating an issue.

    Attributes:
        owner: Repository owner.
        repo: Repository name.
        title: Issue title.
        body: Issue body (optional).
        assignees: List of assignee usernames (optional).
        labels: List of label names (optional).
    """

    owner: str
    repo: str
    title: str
    body: str | None = None
    assignees: list[str] | None = None
    labels: list[str] | None = None

"""MCP Gitea Parameter Models.

Data classes for MCP Gitea tool parameters.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class CreateIssueParams:
    """Parameters for creating an issue.

    Attributes:
        owner: Repository owner.
        repo: Repository name.
        title: Issue title.
        body: Issue body content.
        labels: Optional list of labels.
        assignees: Optional list of assignees.
    """

    owner: str
    repo: str
    title: str
    body: str
    labels: list[str] | None = None
    assignees: list[str] | None = None


@dataclass
class CreatePullRequestParams:
    """Parameters for creating a pull request.

    Attributes:
        owner: Repository owner.
        repo: Repository name.
        title: PR title.
        body: PR body content.
        head: Head branch name.
        base: Base branch name (default: develop).
        draft: Whether the PR is a draft.
    """

    owner: str
    repo: str
    title: str
    body: str
    head: str
    base: str = "develop"
    draft: bool = False


@dataclass
class UpdatePullRequestParams:
    """Parameters for updating a pull request.

    Attributes:
        owner: Repository owner.
        repo: Repository name.
        number: PR number.
        title: Optional new title.
        body: Optional new body.
        state: Optional new state.
    """

    owner: str
    repo: str
    number: int
    title: str | None = None
    body: str | None = None
    state: str | None = None


@dataclass
class CreatePullRequestReviewParams:
    """Parameters for creating a pull request review.

    Attributes:
        owner: Repository owner.
        repo: Repository name.
        number: PR number.
        event: Review event (APPROVE, REQUEST_CHANGES, COMMENT).
        body: Review body.
        comments: Optional list of inline comments.
    """

    owner: str
    repo: str
    number: int
    event: str
    body: str
    comments: list[dict[str, Any]] | None = None


@dataclass
class CreateOrUpdateFileParams:
    """Parameters for creating or updating a file.

    Attributes:
        owner: Repository owner.
        repo: Repository name.
        path: File path.
        content: File content.
        message: Commit message.
        branch_name: Branch name.
        sha: Optional file SHA for updates.
    """

    owner: str
    repo: str
    path: str
    content: str
    message: str
    branch_name: str
    sha: str | None = None


@dataclass
class DeleteFileParams:
    """Parameters for deleting a file.

    Attributes:
        owner: Repository owner.
        repo: Repository name.
        path: File path.
        message: Commit message.
        branch_name: Branch name.
        sha: File SHA.
    """

    owner: str
    repo: str
    path: str
    message: str
    branch_name: str
    sha: str

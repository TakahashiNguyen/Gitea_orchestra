"""MCP Gitea Parameter Models.

Data classes for MCP Gitea tool parameters, grouped under a single
:class:`MCPParams` namespace to satisfy the project OOP file organization
rule (one class per file).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


class MCPParams:
    """Namespace for all MCP Gitea parameter dataclasses."""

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
            base: Base branch name (default: main).
            draft: Whether the PR is a draft.
        """

        owner: str
        repo: str
        title: str
        body: str
        head: str
        base: str = "main"
        draft: bool = False

    @dataclass
    class UpdatePullRequestParams:
        """Parameters for updating a pull request.

        Attributes:
            owner: Repository owner.
            repo: Repository name.
            pull_number: PR number.
            number: Deprecated alias for pull_number (kept for backward compat).
            title: Optional new title.
            body: Optional new body.
            state: Optional new state.
        """

        owner: str
        repo: str
        pull_number: int | None = None
        number: int | None = None
        title: str | None = None
        body: str | None = None
        state: str | None = None

        @property
        def pr_number(self) -> int:
            """Resolve the PR number from pull_number or the deprecated number."""
            return (
                self.pull_number
                if self.pull_number is not None
                else (self.number or 0)
            )

    @dataclass
    class CreatePullRequestReviewParams:
        """Parameters for creating a pull request review.

        Attributes:
            owner: Repository owner.
            repo: Repository name.
            pull_number: PR number.
            number: Deprecated alias for pull_number (kept for backward compat).
            state: Review event (APPROVED, REQUEST_CHANGES, COMMENT, PENDING).
            body: Review body.
            comments: Optional list of inline comments.
        """

        owner: str
        repo: str
        pull_number: int | None = None
        number: int | None = None
        state: str = "COMMENT"
        body: str = ""
        comments: list[dict[str, Any]] | None = None

        @property
        def pr_number(self) -> int:
            """Resolve the PR number from pull_number or the deprecated number."""
            return (
                self.pull_number
                if self.pull_number is not None
                else (self.number or 0)
            )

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


# Backward-compatible aliases for existing module-level imports.
CreateIssueParams = MCPParams.CreateIssueParams
CreatePullRequestParams = MCPParams.CreatePullRequestParams
UpdatePullRequestParams = MCPParams.UpdatePullRequestParams
CreatePullRequestReviewParams = MCPParams.CreatePullRequestReviewParams
CreateOrUpdateFileParams = MCPParams.CreateOrUpdateFileParams
DeleteFileParams = MCPParams.DeleteFileParams

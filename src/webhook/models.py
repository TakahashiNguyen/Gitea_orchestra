"""Gitea Webhook Payload Models.

Pydantic models for parsing and validating Gitea webhook events.
All models use strict typing with full type annotations and Google-style docstrings.
"""

from __future__ import annotations

from datetime import datetime  # noqa: TC003  # required at runtime by Pydantic v2
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class GiteaEventType(StrEnum):
    """Gitea webhook event types.

    Values:
        ISSUE_COMMENT: Comment on an issue.
        PULL_REQUEST_COMMENT: Comment on a pull request.
        ISSUES: Issue lifecycle events.
        PULL_REQUEST: Pull request lifecycle events.
        PUSH: Push events.
        REPOSITORY: Repository lifecycle events.
        RELEASE: Release events.
    """

    ISSUE_COMMENT = "issue_comment"
    PULL_REQUEST_COMMENT = "pull_request_comment"
    ISSUES = "issues"
    PULL_REQUEST = "pull_request"
    PUSH = "push"
    REPOSITORY = "repository"
    RELEASE = "release"


class ActionType(StrEnum):
    """Action types for issue/PR events.

    Values:
        CREATED: Resource was created.
        UPDATED: Resource was updated.
        CLOSED: Resource was closed.
        REOPENED: Resource was reopened.
        EDITED: Resource was edited.
        DELETED: Resource was deleted.
        ASSIGNED: Resource was assigned.
        UNASSIGNED: Resource was unassigned.
        LABELED: Label was added.
        UNLABELED: Label was removed.
        SYNCHRONIZE: PR was synchronized (new commits).
        OPENED: PR was opened.
        MERGED: PR was merged.
    """

    CREATED = "created"
    UPDATED = "updated"
    CLOSED = "closed"
    REOPENED = "reopened"
    EDITED = "edited"
    DELETED = "deleted"
    ASSIGNED = "assigned"
    UNASSIGNED = "unassigned"
    LABELED = "labeled"
    UNLABELED = "unlabeled"
    SYNCHRONIZE = "synchronize"
    OPENED = "opened"
    MERGED = "merged"


class User(BaseModel):
    """Gitea user model.

    Attributes:
        id: Unique user ID.
        login: Username/login (required).
        full_name: Full name (optional).
        email: Email address (optional).
        avatar_url: Avatar image URL (optional).
        html_url: Profile page URL (optional in webhook payloads).
        type: User type (typically "User").
        site_admin: Whether user is a site administrator.
    """

    id: int | None = None
    login: str = Field(..., description="Username/login")
    full_name: str | None = None
    email: str | None = None
    avatar_url: str | None = None
    html_url: str | None = None
    type: str = "User"
    site_admin: bool = False


class Repository(BaseModel):
    """Gitea repository model.

    Attributes:
        id: Unique repository ID.
        name: Repository name.
        full_name: Full name (owner/repo).
        description: Repository description (optional).
        private: Whether repository is private.
        html_url: Repository web URL (optional in webhook).
        clone_url: HTTPS clone URL (optional in webhook).
        ssh_url: SSH clone URL (optional in webhook).
        default_branch: Default branch name.
        owner: Repository owner (may be string or User in webhook).
        created_at: Creation timestamp (optional in webhook).
        updated_at: Last update timestamp (optional in webhook).
        language: Primary language (optional).
    """

    id: int | None = None
    name: str | None = None
    full_name: str | None = None
    description: str | None = None
    private: bool = False
    html_url: str | None = None
    clone_url: str | None = None
    ssh_url: str | None = None
    default_branch: str = "main"
    owner: User | str | dict[str, Any] | None = None  # Webhook may send string or dict
    created_at: datetime | None = None
    updated_at: datetime | None = None
    language: str | None = None


class Label(BaseModel):
    """Gitea label model.

    Attributes:
        id: Unique label ID.
        name: Label name.
        color: Label color (hex).
        description: Label description (optional).
    """

    id: int
    name: str
    color: str
    description: str | None = None


class Issue(BaseModel):
    """Gitea issue model.

    Attributes:
        id: Unique issue ID.
        number: Issue number in repository.
        title: Issue title.
        body: Issue body/description (optional).
        state: Issue state (open, closed).
        labels: List of labels.
        assignee: Primary assignee (optional).
        assignees: List of assignees (may be null in webhook).
        milestone: Milestone data (optional).
        comments: Number of comments.
        created_at: Creation timestamp.
        updated_at: Last update timestamp.
        closed_at: Close timestamp (optional).
        user: Issue author (Gitea uses 'user' not 'author' in webhook).
        repository: Parent repository (may have partial fields in webhook).
        html_url: Issue web URL.
    """

    id: int
    number: int
    title: str
    body: str | None = None
    state: str | None = None
    labels: list[Label] = Field(default_factory=list)
    assignee: User | None = None
    assignees: list[User] | None = None
    milestone: dict[str, Any] | None = None
    comments: int = 0
    created_at: datetime | None = None
    updated_at: datetime | None = None
    closed_at: datetime | None = None
    user: User | dict[str, Any] | None = None  # Gitea uses 'user' field, may be minimal dict
    repository: Repository | dict[str, Any] | None = None  # Webhook may send partial repo
    html_url: str | None = None

    # Alias for compatibility
    @property
    def author(self) -> User | dict[str, Any] | None:
        """Alias for 'user' field for backward compatibility.

        Returns:
            The user who created the issue.
        """
        return self.user


class PullRequest(BaseModel):
    """Gitea pull request model.

    Attributes:
        id: Unique PR ID.
        number: PR number in repository.
        title: PR title.
        body: PR body/description (optional).
        state: PR state (open, closed, merged).
        head: Head branch info.
        base: Base branch info.
        mergeable: Whether PR can be merged (optional).
        merged: Whether PR has been merged.
        merged_at: Merge timestamp (optional).
        merged_by: User who merged (optional).
        labels: List of labels.
        assignee: Primary assignee (optional).
        assignees: List of assignees.
        milestone: Milestone data (optional).
        comments: Number of comments.
        review_comments: Number of review comments.
        created_at: Creation timestamp.
        updated_at: Last update timestamp.
        closed_at: Close timestamp (optional).
        user: PR author (Gitea uses 'user' not 'author' in webhook).
        repository: Parent repository.
        html_url: PR web URL.
        diff_url: Diff URL.
        patch_url: Patch URL.
    """

    id: int
    number: int
    title: str
    body: str | None = None
    state: str
    head: dict[str, Any]
    base: dict[str, Any]
    mergeable: bool | None = None
    merged: bool = False
    merged_at: datetime | None = None
    merged_by: User | None = None
    labels: list[Label] = Field(default_factory=list)
    assignee: User | None = None
    assignees: list[User] | None = None
    milestone: dict[str, Any] | None = None
    comments: int = 0
    review_comments: int = 0
    created_at: datetime
    updated_at: datetime
    closed_at: datetime | None = None
    user: User | dict[str, Any]  # Gitea uses 'user' field, may be minimal dict
    repository: Repository | dict[str, Any]  # Webhook may send partial repo
    html_url: str
    diff_url: str
    patch_url: str

    # Alias for compatibility
    @property
    def author(self) -> User | dict[str, Any]:
        """Alias for 'user' field for backward compatibility.

        Returns:
            The user who created the PR.
        """
        return self.user


class Comment(BaseModel):
    """Gitea comment model.

    Attributes:
        id: Unique comment ID.
        body: Comment body text.
        created_at: Creation timestamp.
        updated_at: Last update timestamp.
        user: Comment author (Gitea uses 'user' not 'author').
        issue_url: Related issue URL (optional).
        html_url: Comment web URL.
    """

    id: int
    body: str
    created_at: datetime | None = None
    updated_at: datetime | None = None
    user: User | dict[str, Any] | None = None
    issue_url: str | None = None
    html_url: str | None = None

    # Alias for compatibility
    @property
    def author(self) -> User | dict[str, Any] | None:
        """Alias for 'user' field for backward compatibility.

        Returns:
            The user who created the comment.
        """
        return self.user


class Commit(BaseModel):
    """Gitea commit model.

    Attributes:
        id: Commit SHA.
        message: Commit message.
        timestamp: Commit timestamp.
        author: Commit author (may be minimal dict from Gitea).
        committer: Commit committer (may be minimal dict from Gitea).
        url: Commit web URL.
    """

    id: str
    message: str
    timestamp: datetime
    author: User | dict[str, Any]
    committer: User | dict[str, Any]
    url: str


class WebhookPayload(BaseModel):
    """Base webhook payload.

    Attributes:
        ref: Git ref (optional).
        before: Previous commit SHA (optional).
        after: New commit SHA (optional).
        commits: List of commits.
        compare_url: Compare URL (optional).
        repository: Repository information.
        sender: Event sender.
        organization: Organization (optional).
    """

    ref: str | None = None
    before: str | None = None
    after: str | None = None
    commits: list[Commit] = Field(default_factory=list)
    compare_url: str | None = None
    repository: Repository
    sender: User
    organization: User | None = None


class IssueCommentPayload(WebhookPayload):
    """Issue comment webhook payload.

    Attributes:
        action: Action performed.
        issue: Related issue.
        comment: The comment.
    """

    action: ActionType
    issue: Issue
    comment: Comment


class PullRequestCommentPayload(WebhookPayload):
    """Pull request comment webhook payload.

    Attributes:
        action: Action performed.
        pull_request: Related pull request.
        comment: The comment.
    """

    action: ActionType
    pull_request: PullRequest
    comment: Comment


class IssuesPayload(WebhookPayload):
    """Issues webhook payload.

    Attributes:
        action: Action performed.
        issue: Related issue.
    """

    action: ActionType
    issue: Issue


class PullRequestPayload(WebhookPayload):
    """Pull request webhook payload.

    Attributes:
        action: Action performed.
        pull_request: Related pull request.
    """

    action: ActionType
    pull_request: PullRequest


class PushPayload(WebhookPayload):
    """Push webhook payload.

    Attributes:
        ref: Git ref that was pushed.
        before: Previous commit SHA.
        after: New commit SHA.
        commits: List of commits.
        compare_url: Compare URL.
        pusher: User who pushed.
    """

    ref: str
    before: str
    after: str
    commits: list[Commit]
    compare_url: str
    pusher: User


# Union of all possible payloads
AnyPayload = (
    IssueCommentPayload
    | PullRequestCommentPayload
    | IssuesPayload
    | PullRequestPayload
    | PushPayload
    | WebhookPayload
)


def parse_webhook_payload(event_type: str, payload: dict[str, Any]) -> AnyPayload:
    """Parse webhook payload based on event type.

    Args:
        event_type: Gitea event type string.
        payload: Raw webhook payload dictionary.

    Returns:
        Parsed payload as appropriate model type.

    Raises:
        ValidationError: If payload doesn't match expected schema.
    """
    if event_type == "issue_comment":
        return IssueCommentPayload(**payload)
    elif event_type == "pull_request_comment":
        return PullRequestCommentPayload(**payload)
    elif event_type == "issues":
        return IssuesPayload(**payload)
    elif event_type == "pull_request":
        return PullRequestPayload(**payload)
    elif event_type == "push":
        return PushPayload(**payload)
    else:
        return WebhookPayload(**payload)

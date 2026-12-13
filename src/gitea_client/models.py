"""Gitea Client Models.

Pydantic models for Gitea API responses and requests.
All models use strict typing with full type annotations and Google-style docstrings.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, Field

if TYPE_CHECKING:
    from datetime import datetime


class GiteaUser(BaseModel):
    """Gitea user model.

    Attributes:
        id: Unique user ID.
        login: Username/login.
        full_name: Full name (optional).
        email: Email address (optional).
        avatar_url: Avatar image URL (optional).
        html_url: Profile page URL.
        type: User type (typically "User").
        site_admin: Whether user is a site administrator.
        created_at: Account creation timestamp (optional).
    """

    id: int
    login: str
    full_name: str | None = None
    email: str | None = None
    avatar_url: str | None = None
    html_url: str
    type: str = "User"
    site_admin: bool = False
    created_at: datetime | None = None


class GiteaRepository(BaseModel):
    """Gitea repository model.

    Attributes:
        id: Unique repository ID.
        name: Repository name.
        full_name: Full name (owner/repo).
        description: Repository description (optional).
        private: Whether repository is private.
        html_url: Repository web URL.
        clone_url: HTTPS clone URL.
        ssh_url: SSH clone URL.
        default_branch: Default branch name.
        owner: Repository owner.
        created_at: Creation timestamp.
        updated_at: Last update timestamp.
        size: Repository size in KB.
        language: Primary language (optional).
        forks_count: Number of forks.
        open_issues_count: Number of open issues.
        watchers_count: Number of watchers.
    """

    id: int
    name: str
    full_name: str
    description: str | None = None
    private: bool = False
    html_url: str
    clone_url: str
    ssh_url: str
    default_branch: str = "main"
    owner: GiteaUser
    created_at: datetime
    updated_at: datetime
    size: int = 0
    language: str | None = None
    forks_count: int = 0
    open_issues_count: int = 0
    watchers_count: int = 0


class GiteaLabel(BaseModel):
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


class GiteaMilestone(BaseModel):
    """Gitea milestone model.

    Attributes:
        id: Unique milestone ID.
        title: Milestone title.
        description: Milestone description (optional).
        state: Milestone state (open, closed).
        due_date: Due date (optional).
        closed_at: Close timestamp (optional).
        created_at: Creation timestamp.
        updated_at: Last update timestamp.
    """

    id: int
    title: str
    description: str | None = None
    state: str
    due_date: datetime | None = None
    closed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class GiteaIssue(BaseModel):
    """Gitea issue model.

    Attributes:
        id: Unique issue ID.
        number: Issue number in repository.
        title: Issue title.
        body: Issue body/description (optional).
        state: Issue state (open, closed).
        labels: List of labels.
        assignee: Primary assignee (optional).
        assignees: List of assignees.
        milestone: Milestone (optional).
        comments: Number of comments.
        created_at: Creation timestamp.
        updated_at: Last update timestamp.
        closed_at: Close timestamp (optional).
        author: Issue author.
        repository: Parent repository.
        html_url: Issue web URL.
        pull_request: PR info if issue is a PR (optional).
    """

    id: int
    number: int
    title: str
    body: str | None = None
    state: str
    labels: list[GiteaLabel] = Field(default_factory=list)
    assignee: GiteaUser | None = None
    assignees: list[GiteaUser] = Field(default_factory=list)
    milestone: GiteaMilestone | None = None
    comments: int = 0
    created_at: datetime
    updated_at: datetime
    closed_at: datetime | None = None
    author: GiteaUser
    repository: GiteaRepository
    html_url: str
    pull_request: dict[str, Any] | None = None


class GiteaPullRequest(BaseModel):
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
        milestone: Milestone (optional).
        comments: Number of comments.
        review_comments: Number of review comments.
        created_at: Creation timestamp.
        updated_at: Last update timestamp.
        closed_at: Close timestamp (optional).
        author: PR author.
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
    merged_by: GiteaUser | None = None
    labels: list[GiteaLabel] = Field(default_factory=list)
    assignee: GiteaUser | None = None
    assignees: list[GiteaUser] = Field(default_factory=list)
    milestone: GiteaMilestone | None = None
    comments: int = 0
    review_comments: int = 0
    created_at: datetime
    updated_at: datetime
    closed_at: datetime | None = None
    author: GiteaUser
    repository: GiteaRepository
    html_url: str
    diff_url: str
    patch_url: str


class GiteaComment(BaseModel):
    """Gitea comment model.

    Attributes:
        id: Unique comment ID.
        body: Comment body text.
        created_at: Creation timestamp.
        updated_at: Last update timestamp.
        author: Comment author.
        issue_url: Related issue URL (optional).
        html_url: Comment web URL.
    """

    id: int
    body: str
    created_at: datetime
    updated_at: datetime
    author: GiteaUser
    issue_url: str | None = None
    html_url: str


class GiteaCommit(BaseModel):
    """Gitea commit model.

    Attributes:
        id: Commit SHA.
        message: Commit message.
        timestamp: Commit timestamp.
        author: Commit author.
        committer: Commit committer.
        url: Commit web URL.
        parents: List of parent commits.
    """

    id: str
    message: str
    timestamp: datetime
    author: GiteaUser
    committer: GiteaUser
    url: str
    parents: list[dict[str, str]] = Field(default_factory=list)


class GiteaFile(BaseModel):
    """Gitea file/content model.

    Attributes:
        name: File name.
        path: File path.
        sha: File SHA.
        size: File size in bytes.
        type: File type (file, dir, symlink, submodule).
        url: API URL.
        html_url: Web URL.
        git_url: Git URL.
        download_url: Download URL (optional).
        content: Base64 encoded content (optional).
        encoding: Content encoding (optional).
    """

    name: str
    path: str
    sha: str
    size: int
    type: str  # file, dir, symlink, submodule
    url: str
    html_url: str
    git_url: str
    download_url: str | None = None
    content: str | None = None  # base64 encoded
    encoding: str | None = None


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


class GiteaWebhook(BaseModel):
    """Gitea webhook model.

    Attributes:
        id: Unique webhook ID.
        type: Webhook type.
        config: Webhook configuration.
        events: List of subscribed events.
        active: Whether webhook is active.
        created_at: Creation timestamp.
        updated_at: Last update timestamp.
        url: Webhook URL.
    """

    id: int
    type: str
    config: dict[str, Any]
    events: list[str]
    active: bool
    created_at: datetime
    updated_at: datetime
    url: str


class GiteaHook(BaseModel):
    """Gitea hook model (for webhook listing).

    Attributes:
        id: Unique hook ID.
        type: Hook type.
        config: Hook configuration.
        events: List of subscribed events.
        active: Whether hook is active.
        created_at: Creation timestamp.
        updated_at: Last update timestamp.
    """

    id: int
    type: str
    config: dict[str, Any]
    events: list[str]
    active: bool
    created_at: datetime
    updated_at: datetime


# Request models
class CreateIssueCommentRequest(BaseModel):
    """Request to create an issue comment.

    Attributes:
        body: Comment body text.
    """

    body: str


class CreatePRCommentRequest(BaseModel):
    """Request to create a PR comment.

    Attributes:
        body: Comment body text.
    """

    body: str


class CreatePRReviewRequest(BaseModel):
    """Request to create a PR review.

    Attributes:
        body: Review body text.
        event: Review event type (COMMENT, APPROVE, REQUEST_CHANGES).
    """

    body: str
    event: str = "COMMENT"  # COMMENT, APPROVE, REQUEST_CHANGES


class CreateFileRequest(BaseModel):
    """Request to create a file.

    Attributes:
        content: Base64 encoded file content.
        message: Commit message.
        branch: Target branch.
    """

    content: str  # base64 encoded
    message: str
    branch: str = "main"


class UpdateFileRequest(BaseModel):
    """Request to update a file.

    Attributes:
        content: Base64 encoded file content.
        message: Commit message.
        sha: Current file SHA.
        branch: Target branch.
    """

    content: str  # base64 encoded
    message: str
    sha: str
    branch: str = "main"


class DeleteFileRequest(BaseModel):
    """Request to delete a file.

    Attributes:
        message: Commit message.
        sha: Current file SHA.
        branch: Target branch.
    """

    message: str
    sha: str
    branch: str = "main"


class CreateBranchRequest(BaseModel):
    """Request to create a branch.

    Attributes:
        ref: Git ref (e.g., refs/heads/branch-name).
        sha: Commit SHA to branch from.
    """

    ref: str  # refs/heads/branch-name
    sha: str


class CreateWebhookRequest(BaseModel):
    """Request to create a webhook.

    Attributes:
        type: Webhook type (default: gitea).
        config: Webhook configuration.
        events: List of events to subscribe to.
        active: Whether webhook is active.
    """

    type: str = "gitea"
    config: dict[str, Any]
    events: list[str]
    active: bool = True

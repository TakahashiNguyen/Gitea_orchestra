"""Data models for Gitea Orchestra."""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class IssueState(StrEnum):
    """Gitea issue states."""

    OPEN = "open"
    CLOSED = "closed"


class PRState(StrEnum):
    """Gitea pull request states."""

    OPEN = "open"
    CLOSED = "closed"
    MERGED = "merged"


class Issue(BaseModel):
    """Gitea issue model."""

    id: int
    number: int
    title: str
    body: str | None = None
    state: IssueState = IssueState.OPEN
    labels: list[str] = Field(default_factory=list)
    assignees: list[str] = Field(default_factory=list)
    author: str
    repository: str
    created_at: datetime
    updated_at: datetime
    url: str


class PullRequest(BaseModel):
    """Gitea pull request model."""

    id: int
    number: int
    title: str
    body: str | None = None
    state: PRState = PRState.OPEN
    head_branch: str
    base_branch: str = "main"
    author: str
    repository: str
    created_at: datetime
    updated_at: datetime
    merged_at: datetime | None = None
    url: str
    draft: bool = False


class Branch(BaseModel):
    """Git branch model."""

    name: str
    commit_sha: str
    repository: str
    protected: bool = False


class AgentAction(BaseModel):
    """Represents an action the agent can take."""

    type: str  # "comment", "create_pr", "create_branch", "close_issue"
    payload: dict[str, object]
    reasoning: str


class AgentState(BaseModel):
    """Current state of the agent."""

    current_issue: Issue | None = None
    processed_issues: set[int] = Field(default_factory=set)
    created_prs: list[int] = Field(default_factory=list)
    last_poll: datetime | None = None
    errors: list[str] = Field(default_factory=list)


class IssueComment(BaseModel):
    """Gitea issue comment model."""

    id: int
    issue_number: int
    author: str
    body: str
    created_at: datetime
    updated_at: datetime


class MCPToolResult(BaseModel):
    """Result from an MCP tool call."""

    success: bool
    data: dict[str, object] | None = None
    error: str | None = None

"""Tests for Gitea Orchestra Models."""

from __future__ import annotations

from datetime import datetime

import pytest
from pydantic import ValidationError

from src.gitea_orchestra.models import (
    AgentAction,
    AgentState,
    Branch,
    Issue,
    IssueComment,
    IssueState,
    MCPToolResult,
    PRState,
    PullRequest,
)

# Test constants
ISSUE_NUMBER = 42
PR_NUMBER = 5
COMMENT_ISSUE_NUMBER = 42


class TestIssueState:
    """Tests for IssueState enum."""

    def test_issue_state_values(self) -> None:
        """Test IssueState enum values."""
        assert IssueState.OPEN == "open"
        assert IssueState.CLOSED == "closed"

    def test_issue_state_from_string(self) -> None:
        """Test creating IssueState from string."""
        assert IssueState("open") == IssueState.OPEN
        assert IssueState("closed") == IssueState.CLOSED


class TestPRState:
    """Tests for PRState enum."""

    def test_pr_state_values(self) -> None:
        """Test PRState enum values."""
        assert PRState.OPEN == "open"
        assert PRState.CLOSED == "closed"
        assert PRState.MERGED == "merged"

    def test_pr_state_from_string(self) -> None:
        """Test creating PRState from string."""
        assert PRState("open") == PRState.OPEN
        assert PRState("closed") == PRState.CLOSED
        assert PRState("merged") == PRState.MERGED


class TestIssue:
    """Tests for Issue model."""

    def test_issue_required_fields(self) -> None:
        """Test creating issue with required fields."""
        issue = Issue(
            id=1,
            number=42,
            title="Test Issue",
            author="testuser",
            repository="owner/repo",
            created_at=datetime.now(),
            updated_at=datetime.now(),
            url="http://gitea/owner/repo/issues/42",
        )

        assert issue.id == 1
        assert issue.number == ISSUE_NUMBER
        assert issue.title == "Test Issue"
        assert issue.body is None
        assert issue.state == IssueState.OPEN
        assert issue.labels == []
        assert issue.assignees == []
        assert issue.author == "testuser"
        assert issue.repository == "owner/repo"
        assert issue.url == "http://gitea/owner/repo/issues/42"

    def test_issue_all_fields(self) -> None:
        """Test creating issue with all fields."""
        now = datetime.now()
        issue = Issue(
            id=1,
            number=42,
            title="Test Issue",
            body="Test body",
            state=IssueState.CLOSED,
            labels=["bug", "high-priority"],
            assignees=["user1", "user2"],
            author="testuser",
            repository="owner/repo",
            created_at=now,
            updated_at=now,
            url="http://gitea/owner/repo/issues/42",
        )

        assert issue.body == "Test body"
        assert issue.state == IssueState.CLOSED
        assert issue.labels == ["bug", "high-priority"]
        assert issue.assignees == ["user1", "user2"]

    def test_issue_validation_missing_required(self) -> None:
        """Test issue validation with missing required fields."""
        with pytest.raises(ValidationError):
            Issue(
                number=42,
                title="Test Issue",
                author="testuser",
                repository="owner/repo",
                created_at=datetime.now(),
                updated_at=datetime.now(),
                url="http://gitea/owner/repo/issues/42",
            )


class TestPullRequest:
    """Tests for PullRequest model."""

    def test_pull_request_required_fields(self) -> None:
        """Test creating PR with required fields."""
        pr = PullRequest(
            id=1,
            number=5,
            title="Test PR",
            head_branch="feature-branch",
            author="testuser",
            repository="owner/repo",
            created_at=datetime.now(),
            updated_at=datetime.now(),
            url="http://gitea/owner/repo/pulls/5",
        )

        assert pr.id == 1
        assert pr.number == PR_NUMBER
        assert pr.title == "Test PR"
        assert pr.body is None
        assert pr.state == PRState.OPEN
        assert pr.head_branch == "feature-branch"
        assert pr.base_branch == "main"
        assert pr.author == "testuser"
        assert pr.repository == "owner/repo"
        assert pr.merged_at is None
        assert pr.url == "http://gitea/owner/repo/pulls/5"
        assert pr.draft is False

    def test_pull_request_all_fields(self) -> None:
        """Test creating PR with all fields."""
        now = datetime.now()
        pr = PullRequest(
            id=1,
            number=5,
            title="Test PR",
            body="PR body",
            state=PRState.MERGED,
            head_branch="feature-branch",
            base_branch="develop",
            author="testuser",
            repository="owner/repo",
            created_at=now,
            updated_at=now,
            merged_at=now,
            url="http://gitea/owner/repo/pulls/5",
            draft=True,
        )

        assert pr.body == "PR body"
        assert pr.state == PRState.MERGED
        assert pr.base_branch == "develop"
        assert pr.merged_at == now
        assert pr.draft is True

    def test_pull_request_validation_missing_required(self) -> None:
        """Test PR validation with missing required fields."""
        with pytest.raises(ValidationError):
            PullRequest(
                number=5,
                title="Test PR",
                head_branch="feature-branch",
                author="testuser",
                repository="owner/repo",
                created_at=datetime.now(),
                updated_at=datetime.now(),
                url="http://gitea/owner/repo/pulls/5",
            )


class TestBranch:
    """Tests for Branch model."""

    def test_branch_required_fields(self) -> None:
        """Test creating branch with required fields."""
        branch = Branch(
            name="feature-branch",
            commit_sha="abc123",
            repository="owner/repo",
        )

        assert branch.name == "feature-branch"
        assert branch.commit_sha == "abc123"
        assert branch.repository == "owner/repo"
        assert branch.protected is False

    def test_branch_with_protected(self) -> None:
        """Test creating branch with protected flag."""
        branch = Branch(
            name="main",
            commit_sha="abc123",
            repository="owner/repo",
            protected=True,
        )

        assert branch.protected is True


class TestAgentAction:
    """Tests for AgentAction model."""

    def test_agent_action_required_fields(self) -> None:
        """Test creating agent action with required fields."""
        action = AgentAction(
            type="create_pr",
            payload={"branch": "feature", "title": "Test PR"},
            reasoning="Creating PR to fix issue",
        )

        assert action.type == "create_pr"
        assert action.payload == {"branch": "feature", "title": "Test PR"}
        assert action.reasoning == "Creating PR to fix issue"

    def test_agent_action_various_types(self) -> None:
        """Test agent action with different types."""
        actions = [
            AgentAction(type="comment", payload={"comment": "Test"}, reasoning="Adding comment"),
            AgentAction(
                type="create_branch", payload={"branch": "feature"}, reasoning="Creating branch"
            ),
            AgentAction(type="close_issue", payload={}, reasoning="Closing issue"),
        ]

        assert actions[0].type == "comment"
        assert actions[1].type == "create_branch"
        assert actions[2].type == "close_issue"


class TestAgentState:
    """Tests for AgentState model."""

    def test_agent_state_defaults(self) -> None:
        """Test agent state with default values."""
        state = AgentState()

        assert state.current_issue is None
        assert state.processed_issues == set()
        assert state.created_prs == []
        assert state.last_poll is None
        assert state.errors == []

    def test_agent_state_with_values(self) -> None:
        """Test agent state with custom values."""
        now = datetime.now()
        issue = Issue(
            id=1,
            number=42,
            title="Test Issue",
            author="testuser",
            repository="owner/repo",
            created_at=now,
            updated_at=now,
            url="http://gitea/owner/repo/issues/42",
        )
        state = AgentState(
            current_issue=issue,
            processed_issues={1, 2, 3},
            created_prs=[5, 6],
            last_poll=now,
            errors=["Error 1", "Error 2"],
        )

        assert state.current_issue == issue
        assert state.processed_issues == {1, 2, 3}
        assert state.created_prs == [5, 6]
        assert state.last_poll == now
        assert state.errors == ["Error 1", "Error 2"]
        assert state.current_issue is not None


class TestIssueComment:
    """Tests for IssueComment model."""

    def test_issue_comment_required_fields(self) -> None:
        """Test creating issue comment with required fields."""
        now = datetime.now()
        comment = IssueComment(
            id=1,
            issue_number=42,
            author="testuser",
            body="Test comment",
            created_at=now,
            updated_at=now,
        )

        assert comment.id == 1
        assert comment.issue_number == COMMENT_ISSUE_NUMBER
        assert comment.author == "testuser"
        assert comment.body == "Test comment"
        assert comment.created_at == now
        assert comment.updated_at == now


class TestMCPToolResult:
    """Tests for MCPToolResult model."""

    def test_mcp_tool_result_success(self) -> None:
        """Test successful MCP tool result."""
        result = MCPToolResult(
            success=True,
            data={"id": 1, "name": "test"},
            error=None,
        )

        assert result.success is True
        assert result.data == {"id": 1, "name": "test"}
        assert result.error is None

    def test_mcp_tool_result_failure(self) -> None:
        """Test failed MCP tool result."""
        result = MCPToolResult(
            success=False,
            data=None,
            error="Tool execution failed",
        )

        assert result.success is False
        assert result.data is None
        assert result.error == "Tool execution failed"

    def test_mcp_tool_result_defaults(self) -> None:
        """Test MCP tool result with defaults."""
        result = MCPToolResult(success=True)

        assert result.success is True
        assert result.data is None
        assert result.error is None

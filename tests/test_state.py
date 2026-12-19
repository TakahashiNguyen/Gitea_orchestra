"""Tests for state models."""

from datetime import datetime

import pytest
from pydantic import ValidationError

from src.orchestra.state.agent_output import AgentOutput
from src.orchestra.state.agent_role import AgentRole
from src.orchestra.state.execution_result import ExecutionResult
from src.orchestra.state.orchestra_state import OrchestraState
from src.orchestra.state.solution_proposal import SolutionProposal
from src.orchestra.state.trigger_type import TriggerType
from src.webhook.models.core.issue import Issue
from src.webhook.models.core.repository import Repository
from src.webhook.models.core.user import User
from src.webhook.models.payloads.issues_payload import IssuesPayload

CONFIDENCE = 0.9
DEFAULT_CONFIDENCE = 0.8
DEFAULT_PROPOSAL_CONFIDENCE = 0.7
NUM_PROS = 2
NUM_ARTIFACTS = 2
EXECUTION_TIME_SECONDS = 45.5


class TestAgentRole:
    """Tests for AgentRole enum."""

    def test_all_roles_exist(self) -> None:
        """Test all agent roles are defined."""
        assert AgentRole.ARCHITECT.value == "architect"
        assert AgentRole.CODER.value == "coder"
        assert AgentRole.REVIEWER.value == "reviewer"
        assert AgentRole.SECURITY.value == "security"
        assert AgentRole.DEVOPS.value == "devops"
        assert AgentRole.TEAM_LEAD.value == "team_lead"

    def test_role_from_string(self) -> None:
        """Test creating role from string."""
        assert AgentRole("architect") == AgentRole.ARCHITECT
        assert AgentRole("coder") == AgentRole.CODER

    def test_invalid_role_raises(self) -> None:
        """Test invalid role raises ValueError."""
        with pytest.raises(ValueError):
            AgentRole("invalid")


class TestTriggerType:
    """Tests for TriggerType enum."""

    def test_all_triggers_exist(self) -> None:
        """Test all trigger types are defined."""
        assert TriggerType.MENTION.value == "mention"
        assert TriggerType.SLASH_COMMAND.value == "slash_command"
        assert TriggerType.LABEL.value == "label"
        assert TriggerType.WEBHOOK_EVENT.value == "webhook_event"


class TestAgentOutput:
    """Tests for AgentOutput model."""

    def test_valid_agent_output(self) -> None:
        """Test creating valid agent output."""
        output = AgentOutput(
            role=AgentRole.ARCHITECT,
            analysis="Design proposal",
            confidence=CONFIDENCE,
            metadata={"key": "value"},
        )

        assert output.role == AgentRole.ARCHITECT
        assert output.analysis == "Design proposal"
        assert output.confidence == CONFIDENCE
        assert output.metadata == {"key": "value"}

    def test_agent_output_defaults(self) -> None:
        """Test agent output with defaults."""
        output = AgentOutput(role=AgentRole.CODER, analysis="Code implementation")

        assert output.confidence == DEFAULT_CONFIDENCE  # default
        assert output.metadata == {}  # default
        assert output.recommendations == []
        assert output.risks == []
        assert output.artifacts == {}

    def test_agent_output_confidence_validation(self) -> None:
        """Test confidence must be between 0 and 1."""
        with pytest.raises(ValidationError):
            AgentOutput(role=AgentRole.ARCHITECT, analysis="Test", confidence=1.5)

        with pytest.raises(ValidationError):
            AgentOutput(role=AgentRole.ARCHITECT, analysis="Test", confidence=-0.1)


class TestSolutionProposal:
    """Tests for SolutionProposal model."""

    def test_valid_proposal(self) -> None:
        """Test creating valid solution proposal."""
        proposal = SolutionProposal(
            index=0,
            title="Test Proposal",
            description="A test proposal",
            pros=["Pro 1", "Pro 2"],
            cons=["Con 1"],
            risks=["Risk 1"],
            estimated_effort="1 week",
            agent_contributions={
                AgentRole.ARCHITECT: "Design system",
                AgentRole.CODER: "Implement API",
            },
        )

        assert proposal.index == 0
        assert proposal.title == "Test Proposal"
        assert len(proposal.pros) == NUM_PROS
        assert len(proposal.cons) == 1
        assert len(proposal.risks) == 1
        assert proposal.agent_contributions[AgentRole.ARCHITECT] == "Design system"

    def test_proposal_defaults(self) -> None:
        """Test proposal with default values."""
        proposal = SolutionProposal(
            index=0,
            title="Test",
            description="Test",
        )

        assert proposal.pros == []
        assert proposal.cons == []
        assert proposal.risks == []
        assert proposal.estimated_effort == "unknown"
        assert proposal.agent_contributions == {}
        assert proposal.implementation_plan == []
        assert proposal.required_skills == []
        assert proposal.affected_files == []
        assert proposal.confidence == DEFAULT_PROPOSAL_CONFIDENCE


class TestExecutionResult:
    """Tests for ExecutionResult model."""

    def test_valid_execution_result(self) -> None:
        """Test creating valid execution result."""
        result = ExecutionResult(
            success=True,
            output="Execution output",
            error=None,
            artifacts={"file1.txt": "content1", "file2.txt": "content2"},
            execution_time_seconds=EXECUTION_TIME_SECONDS,
        )

        assert result.success is True
        assert result.output == "Execution output"
        assert result.error is None
        assert len(result.artifacts) == NUM_ARTIFACTS
        assert result.execution_time_seconds == EXECUTION_TIME_SECONDS
        assert result.dry_run is False
        assert result.changes_summary is None

    def test_failed_execution_result(self) -> None:
        """Test failed execution result."""
        result = ExecutionResult(
            success=False,
            output="",
            error="Command failed with exit code 1",
            artifacts={},
            execution_time_seconds=10.0,
        )

        assert result.success is False
        assert result.error == "Command failed with exit code 1"


class TestOrchestraState:
    """Tests for OrchestraState model."""

    def test_valid_state(self) -> None:
        """Test creating valid orchestra state."""
        # Create a minimal valid payload
        user = User(id=1, login="testuser", html_url="http://gitea/testuser")
        repo = Repository(
            id=1,
            name="test-repo",
            full_name="user/repo",
            html_url="http://gitea/user/repo",
            clone_url="http://gitea/user/repo.git",
            ssh_url="git@gitea:user/repo.git",
            default_branch="main",
            owner=user,
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )
        issue = Issue(
            id=1,
            number=1,
            title="Test Issue",
            body="Test",
            state="open",
            labels=[],
            assignee=None,
            assignees=[],
            milestone=None,
            comments=0,
            created_at=datetime.now(),
            updated_at=datetime.now(),
            closed_at=None,
            user=user,
            repository=repo,
            html_url="http://gitea/user/repo/issues/1",
        )

        payload = IssuesPayload(action="opened", issue=issue, repository=repo, sender=user)

        state = OrchestraState(
            delivery_id="test-123",
            event_type="issues",
            trigger_command="/orchestra architect design system",
            payload=payload,
        )

        assert state.delivery_id == "test-123"
        assert state.event_type == "issues"
        assert state.trigger_command == "/orchestra architect design system"
        assert state.status == "started"  # default
        assert state.agent_outputs == {}  # default
        assert state.proposals == []  # default
        assert state.human_selection is None  # default
        assert state.execution_result is None  # default
        assert state.error is None  # default

    def test_state_with_all_fields(self) -> None:
        """Test state with all fields populated."""
        user = User(id=1, login="testuser", html_url="http://gitea/testuser")
        repo = Repository(
            id=1,
            name="test-repo",
            full_name="user/repo",
            html_url="http://gitea/user/repo",
            clone_url="http://gitea/user/repo.git",
            ssh_url="git@gitea:user/repo.git",
            default_branch="main",
            owner=user,
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )
        issue = Issue(
            id=1,
            number=1,
            title="Test Issue",
            body="Test",
            state="open",
            labels=[],
            assignee=None,
            assignees=[],
            milestone=None,
            comments=0,
            created_at=datetime.now(),
            updated_at=datetime.now(),
            closed_at=None,
            user=user,
            repository=repo,
            html_url="http://gitea/user/repo/issues/1",
        )

        payload = IssuesPayload(action="opened", issue=issue, repository=repo, sender=user)

        state = OrchestraState(
            delivery_id="test-123",
            event_type="issues",
            trigger_command="/orchestra architect design system",
            payload=payload,
            status="proposing",
            agent_outputs={
                AgentRole.ARCHITECT: AgentOutput(role=AgentRole.ARCHITECT, analysis="Design")
            },
            proposals=[SolutionProposal(index=0, title="Test", description="Test")],
            human_selection={"action": "execute", "index": 0},
            execution_result=ExecutionResult(
                success=True, output="Done", error=None, artifacts={}, execution_time_seconds=10.0
            ),
            error=None,
        )

        assert state.status == "proposing"
        assert state.human_selection == {"action": "execute", "index": 0}
        assert AgentRole.ARCHITECT in state.agent_outputs
        assert len(state.proposals) == 1
        assert state.execution_result is not None

    def test_state_requires_delivery_id(self) -> None:
        """Test state requires delivery_id."""
        user = User(id=1, login="testuser", html_url="http://gitea/testuser")
        repo = Repository(
            id=1,
            name="test-repo",
            full_name="user/repo",
            html_url="http://gitea/user/repo",
            clone_url="http://gitea/user/repo.git",
            ssh_url="git@gitea:user/repo.git",
            default_branch="main",
            owner=user,
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )
        issue = Issue(
            id=1,
            number=1,
            title="Test Issue",
            body="Test",
            state="open",
            labels=[],
            assignee=None,
            assignees=[],
            milestone=None,
            comments=0,
            created_at=datetime.now(),
            updated_at=datetime.now(),
            closed_at=None,
            user=user,
            repository=repo,
            html_url="http://gitea/user/repo/issues/1",
        )

        payload = IssuesPayload(action="opened", issue=issue, repository=repo, sender=user)

        # delivery_id is now optional with default empty string
        state = OrchestraState(
            event_type="issues",
            trigger_command="/orchestra architect design system",
            payload=payload,
        )
        assert state.delivery_id == ""

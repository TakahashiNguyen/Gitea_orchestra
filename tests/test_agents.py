"""Tests for AI agents."""

from collections.abc import AsyncIterator, Iterator
from datetime import datetime
from unittest.mock import MagicMock, patch

import pytest
from pydantic import ValidationError

from src.orchestra.agents.architect import ArchitectAgent
from src.orchestra.agents.coder import CoderAgent
from src.orchestra.agents.devops import DevOpsAgent
from src.orchestra.agents.reviewer import ReviewerAgent
from src.orchestra.agents.security import SecurityAgent
from src.orchestra.agents.team_lead import TeamLeadAgent
from src.orchestra.state.agent_output import AgentOutput
from src.orchestra.state.agent_role import AgentRole
from src.orchestra.state.orchestra_state import OrchestraState
from src.webhook.models.core.issue import Issue
from src.webhook.models.core.repository import Repository
from src.webhook.models.core.user import User
from src.webhook.models.payloads.issues_payload import IssuesPayload

DEFAULT_CONFIDENCE: float = 0.8
HIGH_CONFIDENCE: float = 0.9


class TestBaseAgent:
    """Tests for base agent functionality."""

    @pytest.fixture
    def mock_skill_loader(self) -> Iterator[MagicMock]:
        """Mock skill loader."""
        with patch("src.skills.loader.SkillLoader") as mock:
            mock_instance = MagicMock()
            mock_instance.get_skills_for_agent.return_value = []
            mock.return_value = mock_instance
            yield mock_instance

    @pytest.fixture
    def sample_user(self) -> User:
        """Create a sample user."""
        return User(
            id=1,
            login="testuser",
            full_name=None,
            email=None,
            avatar_url=None,
            html_url="http://example.com/testuser",
            type="User",
            site_admin=False,
        )

    @pytest.fixture
    def sample_repo(self, sample_user: User) -> Repository:
        """Create a sample repository."""
        return Repository(
            id=1,
            name="test-repo",
            full_name="user/repo",
            description=None,
            private=False,
            html_url="http://example.com/user/repo",
            clone_url="http://example.com/user/repo.git",
            ssh_url="git@example.com:user/repo.git",
            default_branch="main",
            owner=sample_user,
            created_at=datetime.now(),
            updated_at=datetime.now(),
            language="Python",
        )

    @pytest.fixture
    def sample_issue(self, sample_user: User, sample_repo: Repository) -> Issue:
        """Create a sample issue."""
        return Issue(
            id=1,
            number=1,
            title="Test Issue",
            body="/orchestra architect design a login system",
            state="open",
            labels=[],
            assignee=None,
            assignees=[],
            milestone=None,
            comments=0,
            created_at=datetime.now(),
            updated_at=datetime.now(),
            closed_at=None,
            user=sample_user,
            repository=sample_repo,
            html_url="http://example.com/user/repo/issues/1",
        )

    @pytest.fixture
    def sample_state(
        self, sample_issue: Issue, sample_repo: Repository, sample_user: User
    ) -> OrchestraState:
        """Create a sample orchestra state."""
        return OrchestraState(
            delivery_id="test-123",
            event_type="issues",
            trigger_command="/orchestra architect design a login system",
            payload=IssuesPayload(
                action="opened",
                issue=sample_issue,
                repository=sample_repo,
                sender=sample_user,
            ),
        )

    def test_architect_agent_initialization(self, mock_skill_loader: MagicMock) -> None:
        """Test Architect agent initialization."""
        agent = ArchitectAgent(mock_skill_loader)
        assert agent.role == AgentRole.ARCHITECT
        assert agent.role.value == "architect"

    def test_coder_agent_initialization(self, mock_skill_loader: MagicMock) -> None:
        """Test Coder agent initialization."""
        agent = CoderAgent(mock_skill_loader)
        assert agent.role == AgentRole.CODER
        assert agent.role.value == "coder"

    def test_reviewer_agent_initialization(self, mock_skill_loader: MagicMock) -> None:
        """Test Reviewer agent initialization."""
        agent = ReviewerAgent(mock_skill_loader)
        assert agent.role == AgentRole.REVIEWER
        assert agent.role.value == "reviewer"

    def test_security_agent_initialization(self, mock_skill_loader: MagicMock) -> None:
        """Test Security agent initialization."""
        agent = SecurityAgent(mock_skill_loader)
        assert agent.role == AgentRole.SECURITY
        assert agent.role.value == "security"

    def test_devops_agent_initialization(self, mock_skill_loader: MagicMock) -> None:
        """Test DevOps agent initialization."""
        agent = DevOpsAgent(mock_skill_loader)
        assert agent.role == AgentRole.DEVOPS
        assert agent.role.value == "devops"

    def test_team_lead_agent_initialization(self, mock_skill_loader: MagicMock) -> None:
        """Test Team Lead agent initialization."""
        agent = TeamLeadAgent(mock_skill_loader)
        assert agent.role == AgentRole.TEAM_LEAD
        assert agent.role.value == "team_lead"
        assert "Team Lead" in agent.system_prompt

    @pytest.mark.asyncio
    async def test_architect_agent_build_task_prompt(
        self, mock_skill_loader: MagicMock, sample_state: OrchestraState
    ) -> None:
        """Test Architect agent builds task prompt correctly."""
        agent = ArchitectAgent(mock_skill_loader)
        prompt = agent._build_task_prompt(sample_state)

        assert "Architect" in prompt
        assert "design a login system" in prompt

    @pytest.mark.asyncio
    async def test_coder_agent_build_task_prompt(
        self, mock_skill_loader: MagicMock, sample_state: OrchestraState
    ) -> None:
        """Test Coder agent builds task prompt correctly."""
        agent = CoderAgent(mock_skill_loader)
        # Modify state for coder
        sample_state.trigger_command = "/orchestra coder implement login API"
        prompt = agent._build_task_prompt(sample_state)

        assert "Coder" in prompt or "Implementation" in prompt
        assert "implement login API" in prompt

    @pytest.mark.asyncio
    async def test_agent_run_with_mock_llm(
        self, mock_skill_loader: MagicMock, sample_state: OrchestraState
    ) -> None:
        """Test agent run with mocked Claude SDK."""
        agent = ArchitectAgent(mock_skill_loader)

        # Create an async iterator that yields the expected chunks
        async def mock_invoke_model_stream(
            _messages: list[object], _state: object
        ) -> AsyncIterator[dict[str, str]]:
            yield {"type": "text", "content": "Test analysis response"}
            yield {"type": "result", "content": ""}

        with patch.object(agent, "_invoke_model_stream", new=mock_invoke_model_stream):
            result = await agent.run(sample_state)

        assert result is not None
        assert result.role == AgentRole.ARCHITECT

    @pytest.mark.asyncio
    async def test_agent_skill_loading(
        self, mock_skill_loader: MagicMock, sample_state: OrchestraState
    ) -> None:
        """Test that agents load skills for their role."""
        mock_skill_loader.get_skills_for_agent.return_value = ["architecture-patterns"]

        agent = ArchitectAgent(mock_skill_loader)
        # Call load_skills directly
        agent.load_skills(sample_state.trigger_command, sample_state.payload)

        assert "architecture-patterns" in agent._loaded_skills
        mock_skill_loader.get_skills_for_agent.assert_called_with(
            "architect",
            mock_skill_loader.get_skills_for_agent.call_args[0][1],
            sample_state.trigger_command,
            sample_state.payload,
        )


class TestAgentRoleEnum:
    """Tests for AgentRole enum."""

    def test_agent_roles_exist(self) -> None:
        """Test all agent roles exist."""
        assert AgentRole.ARCHITECT.value == "architect"
        assert AgentRole.CODER.value == "coder"
        assert AgentRole.REVIEWER.value == "reviewer"
        assert AgentRole.SECURITY.value == "security"
        assert AgentRole.DEVOPS.value == "devops"

    def test_agent_role_from_string(self) -> None:
        """Test creating AgentRole from string."""
        assert AgentRole("architect") == AgentRole.ARCHITECT
        assert AgentRole("coder") == AgentRole.CODER
        assert AgentRole("reviewer") == AgentRole.REVIEWER
        assert AgentRole("security") == AgentRole.SECURITY
        assert AgentRole("devops") == AgentRole.DEVOPS

    def test_invalid_role_raises(self) -> None:
        """Test invalid role raises ValueError."""
        with pytest.raises(ValueError):
            AgentRole("invalid")


class TestAgentOutput:
    """Tests for AgentOutput model."""

    def test_valid_agent_output(self) -> None:
        """Test creating valid agent output."""
        output = AgentOutput(
            role=AgentRole.ARCHITECT,
            analysis="Design proposal",
            confidence=HIGH_CONFIDENCE,
            metadata={"key": "value"},
        )

        assert output.role == AgentRole.ARCHITECT
        assert output.analysis == "Design proposal"
        assert output.confidence == HIGH_CONFIDENCE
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

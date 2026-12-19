"""Unit tests for BaseAgent and agent subclasses in src/orchestra/agents/."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import MagicMock, patch

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

import pytest

from src.config import settings
from src.orchestra.agents.architect import ArchitectAgent
from src.orchestra.agents.base import BaseAgent
from src.orchestra.agents.coder import CoderAgent
from src.orchestra.agents.devops import DevOpsAgent
from src.orchestra.agents.reviewer import ReviewerAgent
from src.orchestra.agents.security import SecurityAgent
from src.orchestra.agents.team_lead import TeamLeadAgent
from src.orchestra.state.agent_output import AgentOutput
from src.orchestra.state.agent_role import AgentRole
from src.orchestra.state.orchestra_state import OrchestraState
from src.webhook.models.parser import WebhookPayloadParser

parse_webhook_payload = WebhookPayloadParser.parse_webhook_payload

TEMPERATURE_CUSTOM = 0.7
MAX_TOKENS_DEFAULT = 4096
CONFIDENCE_DEFAULT = 0.8
PROMPT_MIN_LEN = 100
CONFIDENCE_ALT = 0.85
CONFIDENCE_SEVERITY = 0.9


@pytest.fixture
def skill_loader() -> MagicMock:
    """Mock skill loader."""
    return MagicMock()


@pytest.fixture
def sample_state(sample_issue_payload: dict) -> OrchestraState:
    """Create a sample OrchestraState from issue payload."""
    issue_payload = dict(sample_issue_payload)
    issue_payload["comment"] = {
        "id": 1,
        "body": "Test comment",
        "created_at": "2024-01-01T00:00:00Z",
        "updated_at": "2024-01-01T00:00:00Z",
        "user": sample_issue_payload["repository"]["owner"],
        "issue_url": "http://gitea/testuser/test-repo/issues/1",
        "html_url": "http://gitea/testuser/test-repo/issues/1#comment-1",
    }
    payload = parse_webhook_payload("issue_comment", issue_payload)
    return OrchestraState(
        event_type="issue_comment",
        payload=payload,
        trigger_command="@architect analyze this",
        delivery_id="test-delivery-1",
    )


class ConcreteAgent(BaseAgent):
    """Concrete BaseAgent subclass for testing abstract methods."""

    @property
    def system_prompt(self) -> str:
        """Return the system prompt."""
        return "system prompt"

    @property
    def skill_categories(self) -> list[str]:
        """Return the skill categories."""
        return ["cat1"]

    def _build_task_prompt(self, _state: OrchestraState) -> str:
        return "task prompt"


class TestBaseAgent:
    """Tests for BaseAgent core functionality."""

    def test_init(self, skill_loader: MagicMock) -> None:
        """__init__ sets role, skill_loader, model, temperature."""
        agent = ConcreteAgent(AgentRole.ARCHITECT, skill_loader)
        assert agent.role == AgentRole.ARCHITECT
        assert agent.skill_loader is skill_loader
        assert agent.model_name == settings.CLAUDE_MODEL
        assert agent.temperature == 0.0  # Default temperature is 0.0
        assert agent._llm is None
        assert agent._loaded_skills == []
        assert agent._skill_context == ""

    def test_llm_lazy_init(self, skill_loader: MagicMock) -> None:
        """Llm property lazily constructs ChatAnthropic."""
        agent = ConcreteAgent(
            AgentRole.CODER, skill_loader, model="custom-model", temperature=TEMPERATURE_CUSTOM
        )
        with (
            patch("src.orchestra.agents.base.settings.ANTHROPIC_API_KEY", "sk-test-key"),
            patch("src.orchestra.agents.base.settings.CLAUDE_MAX_TOKENS", MAX_TOKENS_DEFAULT),
            patch("src.orchestra.agents.base.settings.ANTHROPIC_BASE_URL", None),
            patch("src.orchestra.agents.base.ChatAnthropic") as mock_chat,
        ):
            mock_instance = MagicMock()
            mock_chat.return_value = mock_instance
            result1 = agent.llm
            result2 = agent.llm
            assert result1 is mock_instance
            assert result2 is mock_instance
            mock_chat.assert_called_once()
            _, kwargs = mock_chat.call_args
            assert kwargs["model"] == "custom-model"
            assert kwargs["temperature"] == TEMPERATURE_CUSTOM
            assert kwargs["max_tokens"] == MAX_TOKENS_DEFAULT

    def test_load_skills(self, skill_loader: MagicMock) -> None:
        """load_skills sets loaded skills and context."""
        skill_loader.get_skills_for_agent.return_value = ["skill-a", "skill-b"]
        skill_loader.format_skills_for_prompt.return_value = "formatted context"
        agent = ConcreteAgent(AgentRole.REVIEWER, skill_loader)
        mock_payload = MagicMock()
        agent.load_skills("@reviewer", mock_payload)
        skill_loader.get_skills_for_agent.assert_called_once()
        assert agent._loaded_skills == ["skill-a", "skill-b"]
        assert agent._skill_context == "formatted context"

    def test_build_messages(self, skill_loader: MagicMock, sample_state: OrchestraState) -> None:
        """_build_messages assembles system + skills + previous outputs + task."""
        agent = ConcreteAgent(AgentRole.ARCHITECT, skill_loader)
        agent._skill_context = "skill context"
        output = AgentOutput(role=AgentRole.CODER, analysis="arch analysis", confidence=0.8)
        sample_state.agent_outputs = {AgentRole.CODER: output}
        messages = agent._build_messages(sample_state)
        contents = [m.content for m in messages]
        assert contents[0] == "system prompt"
        assert "skill context" in contents[1]
        assert "Previous Agent Analyses" in contents[2]
        assert "arch analysis" in contents[2]
        assert contents[3] == "task prompt"

    def test_build_messages_no_skills_no_outputs(
        self, skill_loader: MagicMock, sample_state: OrchestraState
    ) -> None:
        """_build_messages with no skills and no previous outputs."""
        agent = ConcreteAgent(AgentRole.ARCHITECT, skill_loader)
        messages = agent._build_messages(sample_state)
        contents = [m.content for m in messages]
        assert contents == ["system prompt", "task prompt"]

    async def test_run_success(self, skill_loader: MagicMock, sample_state: OrchestraState) -> None:
        """run() invokes LLM and parses response."""
        agent = ConcreteAgent(AgentRole.ARCHITECT, skill_loader)

        # Mock astream to yield content chunks
        async def mock_astream(_messages: list) -> AsyncGenerator[MagicMock, None]:
            yield MagicMock(content="LLM output with a recommendation line")

        agent._llm = MagicMock()
        agent._llm.astream = mock_astream
        result = await agent.run(sample_state)
        assert isinstance(result, AgentOutput)
        assert result.analysis == "LLM output with a recommendation line"
        assert result.role == AgentRole.ARCHITECT

    async def test_run_llm_mock_skips_llm(
        self, skill_loader: MagicMock, sample_state: OrchestraState
    ) -> None:
        """LLM_MOCK=true answers from the canned mock without touching the LLM."""
        agent = ConcreteAgent(AgentRole.ARCHITECT, skill_loader)
        agent._llm = MagicMock()
        agent._llm.astream = MagicMock(side_effect=AssertionError("LLM called"))
        with patch("src.orchestra.agents.base.settings") as mock_settings:
            mock_settings.LLM_MOCK = True
            result = await agent.run(sample_state)
        assert "Recommendations:" in result.analysis
        agent._llm.astream.assert_not_called()

    async def test_run_exception(
        self, skill_loader: MagicMock, sample_state: OrchestraState
    ) -> None:
        """run() catches LLM exception and returns failed output."""
        agent = ConcreteAgent(AgentRole.ARCHITECT, skill_loader)

        # Mock astream to raise exception
        async def mock_astream(_messages: list) -> AsyncGenerator[MagicMock, None]:
            raise RuntimeError
            yield  # Make it an async generator

        agent._llm = MagicMock()
        agent._llm.astream = mock_astream
        result = await agent.run(sample_state)
        assert result.confidence == 0.0
        assert "error" in result.metadata
        assert "Agent failed" in result.analysis

    def test_parse_response_default(self, skill_loader: MagicMock) -> None:
        """_parse_response default extracts sections."""
        agent = ConcreteAgent(AgentRole.ARCHITECT, skill_loader)
        # Use content where bullet items don't contain section keywords
        content = "analysis\nRecommendation:\n- do this\n- do that\nRisks:\n- item one\n"
        result = agent._parse_response(content, sample_state)
        assert result.analysis == content
        assert "- do this" in result.recommendations
        assert "- do that" in result.recommendations
        assert "- item one" in result.risks
        assert result.confidence == CONFIDENCE_DEFAULT

    def test_get_skill_context(self, skill_loader: MagicMock) -> None:
        """get_skill_context returns stored context."""
        agent = ConcreteAgent(AgentRole.ARCHITECT, skill_loader)
        agent._skill_context = "ctx"
        assert agent.get_skill_context() == "ctx"


AGENT_CLASSES = [
    (ArchitectAgent, AgentRole.ARCHITECT),
    (CoderAgent, AgentRole.CODER),
    (ReviewerAgent, AgentRole.REVIEWER),
    (SecurityAgent, AgentRole.SECURITY),
    (DevOpsAgent, AgentRole.DEVOPS),
    (TeamLeadAgent, AgentRole.TEAM_LEAD),
]


class TestAgentSubclasses:
    """Tests shared across all agent subclasses."""

    @pytest.mark.parametrize("agent_cls,expected_role", AGENT_CLASSES)
    def test_init_and_role(
        self, agent_cls: type[BaseAgent], skill_loader: MagicMock, expected_role: AgentRole
    ) -> None:
        """Agent __init__ sets role and skill_loader."""
        agent = agent_cls(skill_loader)
        assert agent.role == expected_role
        assert agent.skill_loader is skill_loader

    @pytest.mark.parametrize("agent_cls,_expected_role", AGENT_CLASSES)
    def test_system_prompt_nonempty(
        self, agent_cls: type[BaseAgent], skill_loader: MagicMock, _expected_role: AgentRole
    ) -> None:
        """system_prompt returns a non-empty string."""
        agent = agent_cls(skill_loader)
        prompt = agent.system_prompt
        assert isinstance(prompt, str)
        assert len(prompt) > PROMPT_MIN_LEN

    @pytest.mark.parametrize("agent_cls,_expected_role", AGENT_CLASSES)
    def test_skill_categories_list(
        self, agent_cls: type[BaseAgent], skill_loader: MagicMock, _expected_role: AgentRole
    ) -> None:
        """skill_categories returns a non-empty list of strings."""
        agent = agent_cls(skill_loader)
        cats = agent.skill_categories
        assert isinstance(cats, list)
        assert len(cats) > 0
        assert all(isinstance(c, str) for c in cats)

    @pytest.mark.parametrize("agent_cls,_expected_role", AGENT_CLASSES)
    def test_build_task_prompt_issue_payload(
        self,
        agent_cls: type[BaseAgent],
        skill_loader: MagicMock,
        sample_state: OrchestraState,
        _expected_role: AgentRole,
    ) -> None:
        """_build_task_prompt with issue payload includes issue context."""
        agent = agent_cls(skill_loader)
        prompt = agent._build_task_prompt(sample_state)
        # ReviewerAgent focuses on PR context, not issue context
        if agent_cls == ReviewerAgent:
            assert "Test comment" in prompt  # comment body
        else:
            assert "Test Issue" in prompt
        assert "@architect analyze this" in prompt

    @pytest.mark.parametrize("agent_cls,_expected_role", AGENT_CLASSES)
    def test_build_task_prompt_pr_payload(
        self,
        agent_cls: type[BaseAgent],
        skill_loader: MagicMock,
        sample_issue_payload: dict,
        _expected_role: AgentRole,
    ) -> None:
        """_build_task_prompt with PR payload includes PR context."""
        # Create PR payload with proper nested structure (dicts with ref keys)
        # Use full repository object from sample_issue_payload
        repo = sample_issue_payload["repository"]
        owner = sample_issue_payload["repository"]["owner"]
        pr_payload = {
            "id": 7,
            "number": 7,
            "title": "Test PR",
            "body": "Test PR body",
            "state": "open",
            "head": {"ref": "feature-branch", "sha": "abc123"},
            "base": {"ref": "main", "sha": "def456"},
            "merged": False,
            "merged_at": None,
            "labels": [],
            "comments": 0,
            "review_comments": 0,
            "created_at": "2024-01-01T00:00:00Z",
            "updated_at": "2024-01-01T00:01:00Z",
            "closed_at": None,
            "user": owner,
            "repository": repo,
            "html_url": "http://gitea/testuser/test-repo/pulls/7",
            "diff_url": "http://gitea/testuser/test-repo/pulls/7.diff",
            "patch_url": "http://gitea/testuser/test-repo/pulls/7.patch",
        }
        payload = parse_webhook_payload(
            "pull_request",
            {
                "action": "opened",
                "pull_request": pr_payload,
                "repository": repo,
                "sender": sample_issue_payload["sender"],
            },
        )
        state = OrchestraState(
            event_type="pull_request",
            payload=payload,
            trigger_command="@coder implement",
            delivery_id="d",
        )
        agent = agent_cls(skill_loader)
        # PullRequest model uses dict for head/base; both object-access and
        # dict-access forms work after the agents were made dict-aware.
        prompt = agent._build_task_prompt(state)
        assert "Test PR" in prompt

    @pytest.mark.parametrize("agent_cls,_expected_role", AGENT_CLASSES)
    def test_build_task_prompt_no_payload_context(
        self,
        agent_cls: type[BaseAgent],
        skill_loader: MagicMock,
        sample_issue_payload: dict,
        _expected_role: AgentRole,
    ) -> None:
        """_build_task_prompt works with minimal payload (push event)."""
        push_payload = dict(sample_issue_payload)
        push_payload.pop("issue", None)
        push_payload.pop("comment", None)
        push_payload["ref"] = "refs/heads/main"
        push_payload["before"] = "a" * 40
        push_payload["after"] = "b" * 40
        push_payload["commits"] = []
        push_payload["compare_url"] = "http://gitea/compare"
        push_payload["pusher"] = sample_issue_payload["sender"]
        payload = parse_webhook_payload("push", push_payload)
        state = OrchestraState(
            event_type="push",
            payload=payload,
            trigger_command="@architect",
            delivery_id="d",
        )
        agent = agent_cls(skill_loader)
        prompt = agent._build_task_prompt(state)
        assert "@architect" in prompt

    @pytest.mark.parametrize("agent_cls,expected_role", AGENT_CLASSES)
    def test_parse_response_returns_agent_output(
        self, agent_cls: type[BaseAgent], skill_loader: MagicMock, expected_role: AgentRole
    ) -> None:
        """_parse_response returns AgentOutput with confidence."""
        agent = agent_cls(skill_loader)
        result = agent._parse_response("some content", MagicMock())
        assert isinstance(result, AgentOutput)
        assert result.role == expected_role
        assert result.analysis == "some content"
        assert result.confidence > 0

    @pytest.mark.parametrize("agent_cls,_expected_role", AGENT_CLASSES)
    async def test_run_success(
        self,
        agent_cls: type[BaseAgent],
        skill_loader: MagicMock,
        sample_state: OrchestraState,
        _expected_role: AgentRole,
    ) -> None:
        """run() with mocked astream returns parsed output."""
        agent = agent_cls(skill_loader)

        async def mock_astream(_messages: list) -> AsyncGenerator[MagicMock, None]:
            yield MagicMock(content=f"analysis by {expected_role_name(agent_cls).value}")

        agent._llm = MagicMock()
        agent._llm.astream = mock_astream
        result = await agent.run(sample_state)
        assert isinstance(result, AgentOutput)
        assert result.role == expected_role_name(agent_cls)
        assert result.confidence > 0

    @pytest.mark.parametrize("agent_cls,_expected_role", AGENT_CLASSES)
    async def test_run_exception(
        self,
        agent_cls: type[BaseAgent],
        skill_loader: MagicMock,
        sample_state: OrchestraState,
        _expected_role: AgentRole,
    ) -> None:
        """run() with LLM exception returns failed output."""
        agent = agent_cls(skill_loader)

        async def mock_astream(_messages: list) -> AsyncGenerator[MagicMock, None]:
            raise RuntimeError
            yield  # Make it an async generator

        agent._llm = MagicMock()
        agent._llm.astream = mock_astream
        result = await agent.run(sample_state)
        assert result.confidence == 0.0
        assert "error" in result.metadata

    @pytest.mark.parametrize("agent_cls,_expected_role", AGENT_CLASSES)
    def test_load_skills_calls_loader(
        self, agent_cls: type[BaseAgent], skill_loader: MagicMock, _expected_role: AgentRole
    ) -> None:
        """load_skills delegates to skill_loader.get_skills_for_agent."""
        skill_loader.get_skills_for_agent.return_value = []
        skill_loader.format_skills_for_prompt.return_value = ""
        agent = agent_cls(skill_loader)
        agent.load_skills("@trigger", MagicMock())
        skill_loader.get_skills_for_agent.assert_called_once()


def expected_role_name(agent_cls: type[BaseAgent]) -> AgentRole:
    """Map agent class to its expected role for parametrized tests."""
    mapping = {
        ArchitectAgent: AgentRole.ARCHITECT,
        CoderAgent: AgentRole.CODER,
        ReviewerAgent: AgentRole.REVIEWER,
        SecurityAgent: AgentRole.SECURITY,
        DevOpsAgent: AgentRole.DEVOPS,
        TeamLeadAgent: AgentRole.TEAM_LEAD,
    }
    return mapping[agent_cls]


class TestArchitectAgentSpecifics:
    """Tests specific to ArchitectAgent parsing."""

    def test_parse_response_extracts_alternatives(self, skill_loader: MagicMock) -> None:
        """Architect _parse_response puts alternatives into artifacts."""
        agent = ArchitectAgent(skill_loader)
        # Use content without "option" in bullet points to avoid keyword matching issue
        content = "analysis\nAlternatives considered:\n- approach A\n- approach B\n"
        result = agent._parse_response(content, MagicMock())
        assert "alternatives" in result.artifacts
        # The agent looks for "alternative", "option", "trade-off", "tradeoff" keywords
        assert any("approach A" in a for a in result.artifacts["alternatives"])
        assert result.confidence == CONFIDENCE_ALT


class TestDevOpsAgentSpecifics:
    """Tests specific to DevOpsAgent parsing."""

    def test_parse_response_artifacts(self, skill_loader: MagicMock) -> None:
        """DevOps _parse_response maps keywords to categorized lists."""
        agent = DevOpsAgent(skill_loader)
        content = """CI/CD pipeline analysis
Deploy the app
Infrastructure changes needed
Observe metrics
Run tests
"""
        result = agent._parse_response(content, MagicMock())
        assert "cicd_recommendations" in result.artifacts
        assert "deployment_strategy" in result.artifacts
        assert "infrastructure_changes" in result.artifacts
        assert "observability_plan" in result.artifacts
        assert "testing_strategy" in result.artifacts
        assert result.confidence == CONFIDENCE_ALT


class TestReviewerAgentSpecifics:
    """Tests specific to ReviewerAgent parsing."""

    def test_parse_response_severity_categories(self, skill_loader: MagicMock) -> None:
        """Reviewer _parse_response categorizes by severity."""
        agent = ReviewerAgent(skill_loader)
        content = "[CRITICAL] missing types\n[MAJOR] bad naming\n[MINOR] format\n"
        result = agent._parse_response(content, MagicMock())
        assert result.confidence == CONFIDENCE_ALT
        assert "critical_issues" in result.artifacts


class TestSecurityAgentSpecifics:
    """Tests specific to SecurityAgent parsing."""

    def test_parse_response_severity_categories(self, skill_loader: MagicMock) -> None:
        """Security _parse_response categorizes vulnerabilities."""
        agent = SecurityAgent(skill_loader)
        content = "[CRITICAL] sql injection\n[HIGH] xss\n[LOW] info leak\n"
        result = agent._parse_response(content, MagicMock())
        assert result.confidence == CONFIDENCE_SEVERITY
        assert "critical_vulnerabilities" in result.artifacts


class TestTeamLeadAgentSpecifics:
    """Tests specific to TeamLeadAgent parsing."""

    def test_parse_response_references_and_next_steps(self, skill_loader: MagicMock) -> None:
        """TeamLead _parse_response extracts references and next steps."""
        agent = TeamLeadAgent(skill_loader)
        content = "answer\nReference: README.md\nNext step: run tests\n"
        result = agent._parse_response(content, MagicMock())
        assert result.confidence == CONFIDENCE_SEVERITY
        assert "references" in result.artifacts
        assert "next_steps" in result.artifacts


class TestCoderAgentSpecifics:
    """Tests specific to CoderAgent parsing."""

    def test_parse_response_steps_and_snippets(self, skill_loader: MagicMock) -> None:
        """Coder _parse_response extracts implementation steps and code snippets."""
        agent = CoderAgent(skill_loader)
        content = (
            "analysis\nStep 1: create file\n```python\n"
            "# filepath: test.py\ndef foo():\n    pass\n```"
        )
        result = agent._parse_response(content, MagicMock())
        assert result.confidence == CONFIDENCE_DEFAULT
        assert "implementation_steps" in result.artifacts
        assert "code_files" in result.artifacts
        assert "test.py" in result.artifacts["code_files"]

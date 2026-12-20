"""Tests for proposer module."""

from datetime import datetime
from unittest.mock import AsyncMock, patch

import pytest

from src.orchestra.proposer import SolutionProposer
from src.orchestra.state.agent_output import AgentOutput
from src.orchestra.state.agent_role import AgentRole
from src.orchestra.state.orchestra_state import OrchestraState
from src.orchestra.state.solution_proposal import SolutionProposal
from src.orchestra.state.trigger_type import TriggerType
from src.webhook.models.core.issue import Issue
from src.webhook.models.core.repository import Repository
from src.webhook.models.core.user import User
from src.webhook.models.payloads.issues_payload import IssuesPayload

PROPOSER_TEMPERATURE = 0.4
FALLBACK_CONFIDENCE = 0.6
EXPECTED_PROPOSAL_COUNT = 2


class TestSolutionProposer:
    """Tests for SolutionProposer."""

    @pytest.fixture
    def proposer(self) -> SolutionProposer:
        """Create a SolutionProposer instance."""
        # Explicitly set model to avoid depending on env
        return SolutionProposer(model="claude-sonnet-5-5")

    @pytest.fixture
    def sample_state(self) -> OrchestraState:
        """Create a sample OrchestraState."""
        # Create minimal payload with all required fields
        now = datetime.now()
        user = User(
            id=1,
            login="testuser",
            avatar_url="",
            html_url="http://localhost:3000/testuser",
            full_name="Test User",
            email="test@example.com",
            type="User",
            site_admin=False,
        )
        repo = Repository(
            id=1,
            name="test-repo",
            full_name="testuser/test-repo",
            description="Test repository",
            private=False,
            html_url="http://localhost:3000/testuser/test-repo",
            clone_url="http://localhost:3000/testuser/test-repo.git",
            ssh_url="git@localhost:testuser/test-repo.git",
            default_branch="main",
            owner=user,
            created_at=now,
            updated_at=now,
            language="Python",
        )
        issue = Issue(
            id=1,
            number=1,
            title="Test Issue",
            body="Test issue body",
            state="open",
            labels=[],
            assignee=None,
            assignees=[],
            milestone=None,
            comments=0,
            created_at=now,
            updated_at=now,
            closed_at=None,
            user=user,
            repository=repo,
            html_url="http://localhost:3000/testuser/test-repo/issues/1",
        )
        payload = IssuesPayload(
            action="opened",
            issue=issue,
            repository=repo,
            sender=user,
        )

        state = OrchestraState(
            event_type="issues",
            payload=payload,
            trigger_type=TriggerType.SLASH_COMMAND,
            trigger_command="/orchestra",
            delivery_id="test-delivery-123",
        )

        # Add agent outputs
        state.agent_outputs[AgentRole.ARCHITECT] = AgentOutput(
            role=AgentRole.ARCHITECT,
            analysis="Design a microservices architecture with API gateway",
            confidence=0.9,
            recommendations=["Use FastAPI", "Add API gateway"],
            risks=["Network latency"],
        )
        state.agent_outputs[AgentRole.CODER] = AgentOutput(
            role=AgentRole.CODER,
            analysis="Implement REST API with FastAPI",
            confidence=0.85,
            recommendations=["Use Pydantic models", "Add tests"],
            risks=["None"],
        )
        state.agent_outputs[AgentRole.SECURITY] = AgentOutput(
            role=AgentRole.SECURITY,
            analysis="Add JWT authentication and rate limiting",
            confidence=0.95,
            recommendations=["Add JWT", "Rate limiting"],
            risks=["Token theft"],
        )

        return state

    def test_proposer_initialization(self, proposer: SolutionProposer) -> None:
        """Test SolutionProposer initialization."""
        assert proposer is not None
        # Code default is "claude-sonnet-5-5"; local .env overrides to "auto"
        assert proposer.model_name == "claude-sonnet-5-5"
        assert proposer.temperature == PROPOSER_TEMPERATURE

    @pytest.mark.asyncio
    async def test_generate_proposals(
        self, proposer: SolutionProposer, sample_state: OrchestraState
    ) -> None:
        """Test generating proposals from agent outputs."""
        with patch.object(proposer, "_generate_with_llm", new_callable=AsyncMock) as mock_llm:
            mock_llm.return_value = [
                SolutionProposal(
                    index=0,
                    title="Microservices with FastAPI",
                    description="Build a microservices architecture using FastAPI",
                    pros=["Scalable", "Maintainable"],
                    cons=["Complexity", "Operational overhead"],
                    risks=["Network latency", "Data consistency"],
                    implementation_plan=["Design services", "Implement API gateway", "Deploy"],
                    estimated_effort="large",
                    required_skills=["architecture", "microservices", "fastapi"],
                    affected_files=["api/", "services/"],
                    confidence=0.8,
                ),
                SolutionProposal(
                    index=1,
                    title="Monolithic FastAPI",
                    description="Build a monolithic application with FastAPI",
                    pros=["Simple", "Easy to deploy"],
                    cons=["Less scalable", "Tight coupling"],
                    risks=["Scaling limits"],
                    implementation_plan=["Implement API", "Add tests", "Deploy"],
                    estimated_effort="medium",
                    required_skills=["fastapi", "python"],
                    affected_files=["app/"],
                    confidence=0.75,
                ),
            ]

            proposals = await proposer.generate_proposals(sample_state)

            assert len(proposals) == EXPECTED_PROPOSAL_COUNT
            assert all(isinstance(p, SolutionProposal) for p in proposals)
            assert proposals[0].title == "Microservices with FastAPI"

    @pytest.mark.asyncio
    async def test_generate_proposals_llm_failure(
        self, proposer: SolutionProposer, sample_state: OrchestraState
    ) -> None:
        """Test generating proposals when LLM fails - falls back to conservative proposal."""
        # Patch the internal _generate_with_llm method to raise an exception
        with patch.object(proposer, "_generate_with_llm", new_callable=AsyncMock) as mock_llm:
            mock_llm.side_effect = Exception("LLM error")

            proposals = await proposer.generate_proposals(sample_state)

            # Should fall back to basic proposals
            assert len(proposals) >= 1
            assert all(isinstance(p, SolutionProposal) for p in proposals)
            assert proposals[0].title == "Conservative Implementation"

    def test_format_for_human(self, proposer: SolutionProposer) -> None:
        """Test formatting proposals for human review."""
        proposals = [
            SolutionProposal(
                index=0,
                title="Test Proposal",
                description="A test proposal",
                pros=["Pro 1", "Pro 2"],
                cons=["Con 1"],
                risks=["Risk 1"],
                implementation_plan=["Step 1", "Step 2"],
                estimated_effort="medium",
                required_skills=["coding", "testing"],
                affected_files=["src/"],
                confidence=0.7,
            )
        ]

        formatted = proposer.format_for_human(proposals)

        assert "Test Proposal" in formatted
        assert "Pro 1" in formatted
        assert "Con 1" in formatted
        assert "Risk 1" in formatted
        assert "Medium" in formatted  # Capitalized in output
        assert "coding" in formatted
        assert "src/" in formatted
        assert "/choose" in formatted

    def test_format_for_human_multiple(self, proposer: SolutionProposer) -> None:
        """Test formatting multiple proposals."""
        proposals = [
            SolutionProposal(
                index=0,
                title="Proposal 1",
                description="First proposal",
                pros=["Pro 1"],
                cons=["Con 1"],
                risks=["Risk 1"],
                implementation_plan=["Step 1"],
                estimated_effort="small",
                required_skills=["coding"],
                affected_files=["src/"],
                confidence=0.7,
            ),
            SolutionProposal(
                index=1,
                title="Proposal 2",
                description="Second proposal",
                pros=["Pro 2"],
                cons=["Con 2"],
                risks=["Risk 2"],
                implementation_plan=["Step 1"],
                estimated_effort="large",
                required_skills=["architecture"],
                affected_files=["src/"],
                confidence=0.6,
            ),
        ]

        formatted = proposer.format_for_human(proposals)

        assert "Proposal 1" in formatted
        assert "Proposal 2" in formatted
        assert "Small" in formatted  # Capitalized in output
        assert "Large" in formatted  # Capitalized in output

    def test_create_fallback_proposal(
        self, proposer: SolutionProposer, sample_state: OrchestraState
    ) -> None:
        """Test fallback proposal creation."""
        fallback = proposer._create_fallback_proposal(sample_state)

        assert isinstance(fallback, SolutionProposal)
        assert fallback.title == "Conservative Implementation"
        assert fallback.confidence == FALLBACK_CONFIDENCE
        assert len(fallback.pros) > 0
        assert len(fallback.cons) > 0
        assert len(fallback.risks) > 0

    def test_create_alternative_proposals(
        self, proposer: SolutionProposer, sample_state: OrchestraState
    ) -> None:
        """Test alternative proposal creation."""
        existing = [
            SolutionProposal(
                index=0,
                title="Conservative Approach",
                description="Minimal changes",
                pros=["Low risk"],
                cons=["Technical debt"],
                risks=["Future refactoring"],
                implementation_plan=["Implement fix"],
                estimated_effort="small",
                required_skills=["coding"],
                confidence=0.65,
            )
        ]

        alternatives = proposer._create_alternative_proposals(sample_state, existing)

        # Should create innovative and refactor proposals
        assert len(alternatives) >= 1
        titles = [a.title for a in alternatives]
        assert any("Innovative" in t or "Modern" in t for t in titles)

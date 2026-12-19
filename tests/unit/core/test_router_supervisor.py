"""Unit tests for MultiAgentSupervisor in src/orchestra/router.py."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from src.orchestra.router.endpoints import (
    StatusResponse,
    get_status,
    health_check,
    resume_human_selection,
)
from src.orchestra.router.models import HumanSelectionRequest
from src.orchestra.router.supervisor import (
    MultiAgentSupervisor,
    _reset_supervisor,
    get_supervisor,
)
from src.orchestra.state.agent_output import AgentOutput
from src.orchestra.state.agent_role import AgentRole
from src.orchestra.state.execution_result import ExecutionResult
from src.orchestra.state.orchestra_state import OrchestraState
from src.orchestra.state.serialization import MinimalOrchestraState
from src.orchestra.state.solution_proposal import SolutionProposal
from src.webhook.models.parser import WebhookPayloadParser

# Constants for test assertions
NUM_MULTI_AGENT_ROLES = 5
PR_NUMBER_DEFAULT = 7
HTTP_INTERNAL_ERROR = 500

parse_webhook_payload = WebhookPayloadParser.parse_webhook_payload


@pytest.fixture
def supervisor() -> MultiAgentSupervisor:
    """Create a supervisor with patched heavy components."""
    with (
        patch("src.orchestra.router.supervisor.SkillLoader", MagicMock()),
        patch("src.orchestra.router.supervisor.SolutionProposer", MagicMock()),
        patch("src.orchestra.router.supervisor.SandboxExecutor", MagicMock()),
        patch("src.orchestra.router.supervisor.GiteaClient", MagicMock()),
        patch.object(MultiAgentSupervisor, "_build_graph", return_value=MagicMock()),
    ):
        return MultiAgentSupervisor()


@pytest.fixture
def mock_agent() -> MagicMock:
    """Create a mock agent with AsyncMock run method."""
    agent = MagicMock()
    agent.run = AsyncMock(return_value=AgentOutput(role=AgentRole.ARCHITECT, analysis="analysis"))
    return agent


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


class TestSupervisorInit:
    """Tests for MultiAgentSupervisor initialization."""

    def test_init_creates_components(self) -> None:
        """__init__ creates skill loader, agents, proposer, executor, client, graph."""
        with (
            patch("src.orchestra.router.supervisor.SkillLoader") as mock_loader,
            patch("src.orchestra.router.supervisor.SolutionProposer") as mock_proposer,
            patch("src.orchestra.router.supervisor.SandboxExecutor") as mock_executor,
            patch("src.orchestra.router.supervisor.GiteaClient") as mock_client,
            patch.object(MultiAgentSupervisor, "_build_graph", return_value="graph") as build,
        ):
            supervisor = MultiAgentSupervisor()
            assert supervisor.skill_loader is mock_loader.return_value
            assert supervisor.proposer is mock_proposer.return_value
            assert supervisor.executor is mock_executor.return_value
            assert supervisor.gitea_client is mock_client.return_value
            assert supervisor._graph == "graph"
            build.assert_called_once()

    def test_init_agents_dict(self) -> None:
        """All six roles map to agent instances."""
        with (
            patch("src.orchestra.router.supervisor.SkillLoader", MagicMock()),
            patch("src.orchestra.router.supervisor.SolutionProposer", MagicMock()),
            patch("src.orchestra.router.supervisor.SandboxExecutor", MagicMock()),
            patch("src.orchestra.router.supervisor.GiteaClient", MagicMock()),
            patch.object(MultiAgentSupervisor, "_build_graph", return_value=MagicMock()),
        ):
            supervisor = MultiAgentSupervisor()
            assert set(supervisor.agents.keys()) == set(AgentRole)


class TestBuildGraph:
    """Tests for _build_graph wiring."""

    def test_build_graph_compiles(self, supervisor: MultiAgentSupervisor) -> None:
        """_build_graph returns a compiled graph."""
        graph = supervisor._build_graph()
        assert graph is not None
        assert hasattr(graph, "ainvoke")


class TestDetermineAgents:
    """Tests for _determine_agents trigger mapping."""

    def test_none_trigger_defaults_architect(self, supervisor: MultiAgentSupervisor) -> None:
        """None trigger returns architect."""
        assert supervisor._determine_agents(None) == [AgentRole.ARCHITECT]

    def test_empty_trigger_defaults_architect(self, supervisor: MultiAgentSupervisor) -> None:
        """Empty string trigger returns architect."""
        assert supervisor._determine_agents("") == [AgentRole.ARCHITECT]

    @pytest.mark.parametrize(
        ("trigger", "expected"),
        [
            ("@architect do it", AgentRole.ARCHITECT),
            ("/design the system", AgentRole.ARCHITECT),
            ("@coder implement this", AgentRole.CODER),
            ("/implement the feature", AgentRole.CODER),
            ("@reviewer look", AgentRole.REVIEWER),
            ("/review this PR", AgentRole.REVIEWER),
            ("@security audit", AgentRole.SECURITY),
            ("/security-scan now", AgentRole.SECURITY),
            ("@devops deploy", AgentRole.DEVOPS),
            ("/deploy please", AgentRole.DEVOPS),
            ("/test the build", AgentRole.DEVOPS),
            ("@teamlead help", AgentRole.TEAM_LEAD),
            ("@team-lead help", AgentRole.TEAM_LEAD),
            ("/help me", AgentRole.TEAM_LEAD),
            ("/ask a question", AgentRole.TEAM_LEAD),
            ("/question here", AgentRole.TEAM_LEAD),
        ],
    )
    def test_single_agent_triggers(
        self, supervisor: MultiAgentSupervisor, trigger: str, expected: AgentRole
    ) -> None:
        """Single-agent triggers map to the matching role."""
        assert supervisor._determine_agents(trigger) == [expected]

    @pytest.mark.parametrize(
        "trigger",
        ["@ai-orchestra run", "@orchestra go", "/propose a fix", "/ai propose x"],
    )
    def test_multi_agent_triggers(self, supervisor: MultiAgentSupervisor, trigger: str) -> None:
        """Multi-agent triggers return the full pipeline."""
        result = supervisor._determine_agents(trigger)
        assert result == [
            AgentRole.ARCHITECT,
            AgentRole.CODER,
            AgentRole.REVIEWER,
            AgentRole.SECURITY,
            AgentRole.DEVOPS,
        ]

    def test_unknown_trigger_defaults_architect(self, supervisor: MultiAgentSupervisor) -> None:
        """Unknown trigger defaults to architect."""
        assert supervisor._determine_agents("something else") == [AgentRole.ARCHITECT]

    def test_case_insensitive(self, supervisor: MultiAgentSupervisor) -> None:
        """Trigger matching is case-insensitive."""
        assert supervisor._determine_agents("@CODER Please") == [AgentRole.CODER]


class TestRouteNodeAndDecision:
    """Tests for _route_node and _route_decision."""

    async def test_route_node_sets_roles_and_loads_skills(
        self, supervisor: MultiAgentSupervisor, sample_state: OrchestraState, mock_agent: MagicMock
    ) -> None:
        """_route_node sets agent_roles, current_agent, loads skills."""
        supervisor.agents[AgentRole.ARCHITECT] = mock_agent
        result = await supervisor._route_node(sample_state)
        assert result.agent_roles == [AgentRole.ARCHITECT]
        assert result.current_agent == AgentRole.ARCHITECT
        mock_agent.load_skills.assert_called_once_with(
            "@architect analyze this", sample_state.payload
        )

    async def test_route_node_multi_agents(
        self, supervisor: MultiAgentSupervisor, sample_state: OrchestraState
    ) -> None:
        """_route_node loads skills for every multi role."""
        sample_state.trigger_command = "@orchestra full pipeline"
        agents = {role: MagicMock() for role in AgentRole}
        supervisor.agents = agents
        result = await supervisor._route_node(sample_state)
        assert len(result.agent_roles) == NUM_MULTI_AGENT_ROLES
        assert result.current_agent == AgentRole.ARCHITECT
        for role in result.agent_roles:
            agents[role].load_skills.assert_called_once()

    def test_route_decision_error(self, supervisor: MultiAgentSupervisor) -> None:
        """Empty roles -> error."""
        state = MagicMock()
        state.agent_roles = []
        state.proposals = []
        state.human_selection = None
        assert supervisor._route_decision(state) == "error"

    def test_route_decision_single(self, supervisor: MultiAgentSupervisor) -> None:
        """Single role -> role value."""
        state = MagicMock()
        state.agent_roles = [AgentRole.CODER]
        state.proposals = []
        state.human_selection = None
        assert supervisor._route_decision(state) == "coder"

    def test_route_decision_multi(self, supervisor: MultiAgentSupervisor) -> None:
        """Multiple roles -> multi."""
        state = MagicMock()
        state.agent_roles = [AgentRole.ARCHITECT, AgentRole.CODER]
        state.proposals = []
        state.human_selection = None
        assert supervisor._route_decision(state) == "multi"


class TestAgentNodes:
    """Tests for per-agent nodes."""

    async def test_architect_node(
        self, supervisor: MultiAgentSupervisor, sample_state: OrchestraState, mock_agent: MagicMock
    ) -> None:
        """_architect_node sets current agent and stores output."""
        supervisor.agents[AgentRole.ARCHITECT] = mock_agent
        result = await supervisor._architect_node(sample_state)
        assert result.current_agent == AgentRole.ARCHITECT
        assert AgentRole.ARCHITECT in result.agent_outputs

    @pytest.mark.parametrize(
        ("node_name", "role"),
        [
            ("_coder_node", AgentRole.CODER),
            ("_reviewer_node", AgentRole.REVIEWER),
            ("_security_node", AgentRole.SECURITY),
            ("_devops_node", AgentRole.DEVOPS),
            ("_team_lead_node", AgentRole.TEAM_LEAD),
        ],
    )
    async def test_other_agent_nodes(
        self,
        supervisor: MultiAgentSupervisor,
        sample_state: OrchestraState,
        mock_agent: MagicMock,
        node_name: str,
        role: AgentRole,
    ) -> None:
        """Each agent node sets current_agent and stores output under role."""
        supervisor.agents[role] = mock_agent
        node = getattr(supervisor, node_name)
        result = await node(sample_state)
        assert result.current_agent == role
        assert role in result.agent_outputs


class TestProposeWaitHuman:
    """Tests for _propose_node, _wait_human_node, _human_decision."""

    async def test_propose_node(
        self, supervisor: MultiAgentSupervisor, sample_state: OrchestraState
    ) -> None:
        """_propose_node stores generated proposals."""
        proposals = [SolutionProposal(index=0, title="Fix", description="Desc")]
        supervisor.proposer.generate_proposals = AsyncMock(return_value=proposals)
        result = await supervisor._propose_node(sample_state)
        assert result.proposals == proposals

    async def test_wait_human_node_posts_and_waits(
        self, supervisor: MultiAgentSupervisor, sample_state: OrchestraState
    ) -> None:
        """_wait_human_node formats, posts, auto-selects first proposal for automated run."""
        sample_state.proposals = [SolutionProposal(index=0, title="T", description="D")]
        supervisor.proposer.format_for_human = MagicMock(return_value="formatted")

        async def capture(_state: OrchestraState, formatted: str) -> None:
            assert formatted == "formatted"

        supervisor._post_proposals_to_gitea = AsyncMock(side_effect=capture)  # type: ignore[method-assign]

        # No need to mock interrupt - supervisor auto-selects for automated testing
        result = await supervisor._wait_human_node(sample_state)

        supervisor.proposer.format_for_human.assert_called_once_with(sample_state.proposals)
        # Auto-selects first proposal for automated testing
        assert result.human_selection == {"action": "execute", "index": 0, "dry_run": True}
        assert result.status == "executing"

    def test_human_decision_none(self, supervisor: MultiAgentSupervisor) -> None:
        """None selection -> error."""
        state = MagicMock()
        state.human_selection = None
        assert supervisor._human_decision(state) == "error"

    @pytest.mark.parametrize("action", ["execute", "refine", "abort"])
    def test_human_decision_actions(self, supervisor: MultiAgentSupervisor, action: str) -> None:
        """Valid actions map to themselves."""
        state = MagicMock()
        state.human_selection = {"action": action}
        assert supervisor._human_decision(state) == action

    def test_human_decision_unknown(self, supervisor: MultiAgentSupervisor) -> None:
        """Unknown action -> error."""
        state = MagicMock()
        state.human_selection = {"action": "bogus"}
        assert supervisor._human_decision(state) == "error"


class TestExecuteNode:
    """Tests for _execute_node."""

    async def test_execute_no_selection_returns_state(
        self, supervisor: MultiAgentSupervisor, sample_state: OrchestraState
    ) -> None:
        """None selection returns state unchanged."""
        sample_state.human_selection = None
        result = await supervisor._execute_node(sample_state)
        assert result is sample_state
        assert result.execution_result is None

    async def test_execute_with_selection(
        self, supervisor: MultiAgentSupervisor, sample_state: OrchestraState
    ) -> None:
        """Selection executes proposal and stores result."""
        proposal = SolutionProposal(index=0, title="P", description="D")
        sample_state.proposals = [proposal]
        sample_state.human_selection = {"action": "execute", "index": 0, "dry_run": True}
        exec_result = ExecutionResult(success=True, output="ok")
        supervisor.executor.execute = AsyncMock(return_value=exec_result)

        result = await supervisor._execute_node(sample_state)
        assert result.selected_proposal is proposal
        assert result.execution_result is exec_result
        call_kwargs = supervisor.executor.execute.call_args.kwargs
        assert call_kwargs["dry_run"] is True
        assert call_kwargs["proposal"] is proposal


class TestPostResultAndErrorNodes:
    """Tests for _post_result_node and _error_handler_node."""

    async def test_post_result_with_execution(
        self, supervisor: MultiAgentSupervisor, sample_state: OrchestraState
    ) -> None:
        """Execution result triggers _post_execution_result."""
        sample_state.execution_result = ExecutionResult(success=True, output="done")
        supervisor._post_execution_result = AsyncMock()  # type: ignore[method-assign]
        result = await supervisor._post_result_node(sample_state)
        supervisor._post_execution_result.assert_awaited_once()
        assert result.status == "completed"

    async def test_post_result_abort(
        self, supervisor: MultiAgentSupervisor, sample_state: OrchestraState
    ) -> None:
        """Abort selection triggers _post_abort_message."""
        sample_state.human_selection = {"action": "abort"}
        supervisor._post_abort_message = AsyncMock()  # type: ignore[method-assign]
        result = await supervisor._post_result_node(sample_state)
        supervisor._post_abort_message.assert_awaited_once()
        assert result.status == "completed"

    async def test_post_result_neither(
        self, supervisor: MultiAgentSupervisor, sample_state: OrchestraState
    ) -> None:
        """No execution and no abort just completes."""
        supervisor._post_execution_result = AsyncMock()  # type: ignore[method-assign]
        supervisor._post_abort_message = AsyncMock()  # type: ignore[method-assign]
        result = await supervisor._post_result_node(sample_state)
        supervisor._post_execution_result.assert_not_awaited()
        supervisor._post_abort_message.assert_not_awaited()
        assert result.status == "completed"

    async def test_error_handler(
        self, supervisor: MultiAgentSupervisor, sample_state: OrchestraState
    ) -> None:
        """_error_handler_node posts error and sets error status."""
        sample_state.error = "boom"
        supervisor._post_error_message = AsyncMock()  # type: ignore[method-assign]
        result = await supervisor._error_handler_node(sample_state)
        supervisor._post_error_message.assert_awaited_once()
        assert result.status == "error"


class TestPostToGitea:
    """Tests for _post_*_to_gitea helpers."""

    def _setup_client(self, supervisor: MultiAgentSupervisor) -> MagicMock:
        """Patch gitea_client context manager to return a mock client."""
        client = MagicMock()
        client.create_issue_comment = AsyncMock()
        client.create_pr_comment = AsyncMock()
        supervisor.gitea_client = MagicMock()
        supervisor.gitea_client.__aenter__ = AsyncMock(return_value=client)
        supervisor.gitea_client.__aexit__ = AsyncMock(return_value=False)
        return client

    async def test_post_proposals_issue(
        self, supervisor: MultiAgentSupervisor, sample_state: OrchestraState
    ) -> None:
        """Issue events post issue comments with embedded state marker."""
        client = self._setup_client(supervisor)
        await supervisor._post_proposals_to_gitea(sample_state, "body")
        call_args = client.create_issue_comment.call_args
        assert call_args[0][0] == "testuser"
        assert call_args[0][1] == "test-repo"
        assert call_args[0][2] == 1
        # Body should contain the original text plus ORCHESTRA_STATE marker
        assert call_args[0][3].startswith("body\n\n<!-- ORCHESTRA_STATE:v1:")

    async def test_post_proposals_pr(
        self, supervisor: MultiAgentSupervisor, sample_issue_payload: dict
    ) -> None:
        """PR events post PR comments with embedded state marker."""
        pr_payload = dict(sample_issue_payload)
        del pr_payload["issue"]  # PR payload has no issue field
        pr_payload["pull_request"] = {
            "id": 7,
            "number": 7,
            "title": "Test PR",
            "body": "Test PR body",
            "state": "open",
            "head": {"ref": "feature-branch"},
            "base": {"ref": "main"},
            "merged": False,
            "merged_at": None,
            "labels": [],
            "comments": 0,
            "review_comments": 0,
            "created_at": "2024-01-01T00:00:00Z",
            "updated_at": "2024-01-01T00:00:00Z",
            "closed_at": None,
            "user": pr_payload["repository"]["owner"],
            "repository": pr_payload["repository"],
            "html_url": "http://gitea/testuser/test-repo/pulls/7",
            "diff_url": "http://gitea/testuser/test-repo/pulls/7.diff",
            "patch_url": "http://gitea/testuser/test-repo/pulls/7.patch",
        }
        payload = parse_webhook_payload("pull_request", pr_payload)
        state = OrchestraState(event_type="pull_request", payload=payload, delivery_id="d2")
        client = self._setup_client(supervisor)
        await supervisor._post_proposals_to_gitea(state, "pbody")
        call_args = client.create_pr_comment.call_args
        assert call_args[0][0] == "testuser"
        assert call_args[0][1] == "test-repo"
        assert call_args[0][2] == PR_NUMBER_DEFAULT
        assert call_args[0][3].startswith("pbody\n\n<!-- ORCHESTRA_STATE:v1:")

    async def test_post_proposals_exception_swallowed(
        self, supervisor: MultiAgentSupervisor, sample_state: OrchestraState
    ) -> None:
        """Exceptions are logged, not raised."""

        def boom() -> None:
            raise RuntimeError("nope")

        supervisor.gitea_client = MagicMock(side_effect=boom)
        await supervisor._post_proposals_to_gitea(sample_state, "x")  # should not raise

    async def test_post_execution_result_issue(
        self, supervisor: MultiAgentSupervisor, sample_state: OrchestraState
    ) -> None:
        """Execution result posted as issue comment with expected body parts."""
        client = self._setup_client(supervisor)
        sample_state.execution_result = ExecutionResult(
            success=True, output="out", changes_summary="summary"
        )
        sample_state.selected_proposal = SolutionProposal(
            index=0, title="My Proposal", description="D"
        )
        sample_state.human_selection = {"action": "execute", "index": 0, "dry_run": False}
        await supervisor._post_execution_result(sample_state)
        _, _call_args = client.create_issue_comment.call_args
        body = client.create_issue_comment.call_args[0][3]
        assert "AI Orchestra Execution Result" in body
        assert "My Proposal" in body
        assert "out" in body
        assert "summary" in body

    async def test_post_execution_result_none(
        self, supervisor: MultiAgentSupervisor, sample_state: OrchestraState
    ) -> None:
        """None execution result returns early without posting."""
        client = self._setup_client(supervisor)
        sample_state.execution_result = None
        await supervisor._post_execution_result(sample_state)
        client.create_issue_comment.assert_not_awaited()
        client.create_pr_comment.assert_not_awaited()

    async def test_post_abort_message(
        self, supervisor: MultiAgentSupervisor, sample_state: OrchestraState
    ) -> None:
        """Abort body posted to issue."""
        client = self._setup_client(supervisor)
        await supervisor._post_abort_message(sample_state)
        body = client.create_issue_comment.call_args[0][3]
        assert "Aborted" in body

    async def test_post_error_message(
        self, supervisor: MultiAgentSupervisor, sample_state: OrchestraState
    ) -> None:
        """Error body posted to issue."""
        client = self._setup_client(supervisor)
        sample_state.error = "something broke"
        await supervisor._post_error_message(sample_state)
        body = client.create_issue_comment.call_args[0][3]
        assert "something broke" in body


class TestSingletonAndEndpoints:
    """Tests for get_supervisor/_reset_supervisor and FastAPI endpoints."""

    def test_get_and_reset_supervisor(self) -> None:
        """Singleton created once, reset clears it."""
        _reset_supervisor()
        with patch("src.orchestra.router.supervisor.MultiAgentSupervisor") as mock_sup:
            first = get_supervisor()
            second = get_supervisor()
            assert first is second
            mock_sup.assert_called_once()
        _reset_supervisor()

        assert get_supervisor() is not None

    async def test_resume_human_selection(self) -> None:
        """Resume endpoint returns error when no state found in comments."""
        request = HumanSelectionRequest(delivery_id="d1", action="execute", index=2, dry_run=True)
        result = await resume_human_selection(request)
        assert result == {
            "status": "error",
            "delivery_id": "d1",
            "error": "No orchestration state found in comments",
        }

        """Resume endpoint acknowledges request."""
        # Mock _get_state_for_status and _update_state_comment to avoid Gitea calls
        # and return a valid state for the success path

        mock_state = MinimalOrchestraState(
            delivery_id="d1",
            event_type="issue_comment",
            trigger_command="/propose",
            status="proposing",
            proposals=[{"index": 0, "title": "T", "description": "D"}],
        )

        with (
            patch("src.orchestra.router.supervisor.get_supervisor") as mock_get_sup,
            patch(
                "src.orchestra.router.endpoints._get_state_for_status",
                return_value=mock_state.to_orchestra_state(),
            ),
            patch(
                "src.orchestra.router.endpoints._update_state_comment", new_callable=AsyncMock
            ) as mock_update,
        ):
            mock_supervisor = MagicMock()
            mock_supervisor._graph = MagicMock()
            mock_supervisor._graph.ainvoke = AsyncMock()
            mock_get_sup.return_value = mock_supervisor

            request = HumanSelectionRequest(
                delivery_id="d1", action="execute", index=2, dry_run=True
            )
            result = await resume_human_selection(request)

            assert result == {
                "status": "received",
                "delivery_id": "d1",
                "action": "execute",
                "index": 2,
                "dry_run": True,
            }
            mock_update.assert_awaited_once()

    async def test_get_status(self) -> None:
        """Status endpoint returns not_found when no state found."""
        result = await get_status("d42")
        assert isinstance(result, StatusResponse)
        assert result.delivery_id == "d42"
        assert result.status == "not_found"

    async def test_health_check(self) -> None:
        """Health endpoint returns healthy dict."""
        result = await health_check()
        assert result["status"] == "healthy"
        assert result["service"] == "ai-orchestra"

    async def test_resume_raises_http_exception_on_error(self) -> None:
        """Exceptions in resume are converted to HTTP 500 via bad request obj."""
        # Accessing .delivery_id on a broken object raises AttributeError internally
        bad_request = MagicMock(spec=["action"])
        bad_request.action = "execute"
        with pytest.raises(HTTPException) as exc_info:
            await resume_human_selection(bad_request)  # type: ignore[arg-type]
        assert exc_info.value.status_code == HTTP_INTERNAL_ERROR

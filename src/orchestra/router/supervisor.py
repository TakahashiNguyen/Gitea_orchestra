"""Multi-Agent Supervisor.

Coordinates the execution of specialized AI agents for code analysis and generation.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from langgraph.graph import END, StateGraph

from src.gitea_client.client import GiteaClient
from src.observability.logging import get_logger
from src.orchestra.agents.architect import ArchitectAgent
from src.orchestra.agents.coder import CoderAgent
from src.orchestra.agents.devops import DevOpsAgent
from src.orchestra.agents.reviewer import ReviewerAgent
from src.orchestra.agents.security import SecurityAgent
from src.orchestra.agents.team_lead import TeamLeadAgent
from src.orchestra.proposer import SolutionProposer
from src.orchestra.sandbox.main_executor import SandboxExecutor
from src.orchestra.state.agent_role import AgentRole
from src.orchestra.state.orchestra_state import OrchestraState, ThinkingLogEntry
from src.orchestra.state.serialization import (
    MinimalOrchestraState,
    embed_state_marker,
    encode_state_for_comment,
    extract_state_marker,
)
from src.skills.loader import SkillLoader
from src.webhook.models import (
    AnyPayload,
    IssueCommentPayload,
    IssuesPayload,
    PullRequestCommentPayload,
    PullRequestPayload,
    User,
)

if TYPE_CHECKING:
    from langgraph.graph.state import CompiledStateGraph as CompiledGraph

logger = get_logger(__name__)

# Constants for agent role thresholds
_MIN_ROLES_FOR_CODER = 2
_MIN_ROLES_FOR_REVIEWER = 3
_MIN_ROLES_FOR_SECURITY = 4
_MIN_ROLES_FOR_DEVOPS = 5


class MultiAgentSupervisor:
    """Multi-Agent Supervisor that orchestrates specialized AI agents.

    Flow:
    1. Receive webhook event with trigger command
    2. Route to appropriate agent(s) based on trigger
    3. Agents analyze and propose solutions
    4. Proposer formats solutions with pros/cons/risks
    5. Human-in-the-loop: wait for user selection
    6. Executor runs selected solution in sandbox
    7. Post results back to Gitea

    Attributes:
        skill_loader: Skill loader instance.
        agents: Dictionary mapping agent roles to agent instances.
        proposer: Solution proposer instance.
        executor: Sandbox executor instance.
        gitea_client: Gitea API client instance.
        _graph: Compiled LangGraph state machine.
    """

    def __init__(self) -> None:
        """Initialize the multi-agent supervisor with all components."""
        self.skill_loader = SkillLoader()
        self.agents: dict[AgentRole, Any] = {
            AgentRole.ARCHITECT: ArchitectAgent(self.skill_loader),
            AgentRole.CODER: CoderAgent(self.skill_loader),
            AgentRole.REVIEWER: ReviewerAgent(self.skill_loader),
            AgentRole.SECURITY: SecurityAgent(self.skill_loader),
            AgentRole.DEVOPS: DevOpsAgent(self.skill_loader),
            AgentRole.TEAM_LEAD: TeamLeadAgent(self.skill_loader),
        }
        self.proposer = SolutionProposer()
        self.executor = SandboxExecutor()
        self.gitea_client = GiteaClient()
        self._graph = self._build_graph()

    def _build_graph(self) -> CompiledGraph[OrchestraState]:
        """Build the LangGraph state machine.

        Returns:
            Compiled StateGraph for orchestration.
        """
        workflow = StateGraph(OrchestraState)

        # Add nodes
        workflow.add_node("route", self._route_node)
        workflow.add_node("architect", self._architect_node)
        workflow.add_node("coder", self._coder_node)
        workflow.add_node("reviewer", self._reviewer_node)
        workflow.add_node("security", self._security_node)
        workflow.add_node("devops", self._devops_node)
        workflow.add_node("team_lead", self._team_lead_node)
        workflow.add_node("propose", self._propose_node)
        workflow.add_node("wait_human", self._wait_human_node)
        workflow.add_node("execute", self._execute_node)
        workflow.add_node("post_result", self._post_result_node)
        workflow.add_node("error_handler", self._error_handler_node)

        # Set entry point
        workflow.set_entry_point("route")

        # Add edges
        workflow.add_conditional_edges(
            "route",
            self._route_decision,
            {
                "architect": "architect",
                "coder": "coder",
                "reviewer": "reviewer",
                "security": "security",
                "devops": "devops",
                "team_lead": "team_lead",
                "multi": "architect",  # Start with architect for multi-agent
                "error": "error_handler",
                "resume": "wait_human",  # Resume: go directly to wait_human for human_decision
            },
        )

        # Single agent paths - all agents go directly to propose
        for agent_role in AgentRole:
            workflow.add_edge(agent_role.value, "propose")

        # Multi-agent path (architect -> coder -> reviewer -> security -> devops)
        # These edges are only followed when route_decision returns "multi"
        workflow.add_conditional_edges(
            "architect",
            lambda s: "coder" if len(s.agent_roles) >= _MIN_ROLES_FOR_CODER else "propose",
            {"coder": "coder", "propose": "propose"},
        )
        workflow.add_conditional_edges(
            "coder",
            lambda s: "reviewer" if len(s.agent_roles) >= _MIN_ROLES_FOR_REVIEWER else "propose",
            {"reviewer": "reviewer", "propose": "propose"},
        )
        workflow.add_conditional_edges(
            "reviewer",
            lambda s: "security" if len(s.agent_roles) >= _MIN_ROLES_FOR_SECURITY else "propose",
            {"security": "security", "propose": "propose"},
        )
        workflow.add_conditional_edges(
            "security",
            lambda s: "devops" if len(s.agent_roles) >= _MIN_ROLES_FOR_DEVOPS else "propose",
            {"devops": "devops", "propose": "propose"},
        )
        workflow.add_edge("devops", "propose")

        # Propose -> wait for human
        workflow.add_edge("propose", "wait_human")

        # Human decision
        workflow.add_conditional_edges(
            "wait_human",
            self._human_decision,
            {
                "execute": "execute",
                "refine": "architect",  # Go back to architect for refinement
                "abort": "post_result",  # Post abort message
                "error": "error_handler",
            },
        )

        # Execute -> post result
        workflow.add_edge("execute", "post_result")

        # Error handler -> end
        workflow.add_edge("error_handler", END)
        workflow.add_edge("post_result", END)

        return workflow.compile()

    def _add_thinking_log(
        self,
        state: OrchestraState,
        agent_role: AgentRole | None,
        phase: str,
        content: str,
    ) -> None:
        """Add a thinking log entry to the state.

        Args:
            state: Current orchestra state.
            agent_role: The agent role that produced the log.
            phase: The phase of execution (thinking, tool_use, output, error).
            content: The log content.
        """
        entry = ThinkingLogEntry(
            agent_role=agent_role,
            phase=phase,
            content=content,
        )
        state.thinking_logs.append(entry)
        state.updated_at = datetime.now(UTC)

    def _extract_repo_info(self, payload: AnyPayload | None) -> dict[str, Any]:
        """Extract repository information from payload.

        Args:
            payload: Webhook payload object or None.

        Returns:
            Dictionary with repository information.
        """
        if payload and hasattr(payload, "repository") and payload.repository:
            repo = payload.repository
            owner = self._get_owner_login(repo.owner) if repo.owner else ""
            clone_url = str(repo.clone_url) if repo.clone_url else ""
            return {
                "owner": owner,
                "name": repo.name,
                "full_name": repo.full_name,
                "clone_url": clone_url,
                "html_url": repo.html_url,
            }
        return {}

    def _extract_issue_pr_info(self, payload: AnyPayload | None, event_type: str) -> dict[str, Any]:
        """Extract issue/PR information from payload.

        Args:
            payload: Webhook payload object or None.
            event_type: Type of webhook event.

        Returns:
            Dictionary with issue/PR information.
        """
        if payload is None:
            return {}

        is_issue_event = event_type in ["issue_comment", "issues"]
        if is_issue_event and isinstance(payload, (IssueCommentPayload, IssuesPayload)):
            issue = payload.issue
            return {
                "type": "issue",
                "number": issue.number,
                "title": issue.title,
                "state": issue.state,
                "html_url": issue.html_url,
            }
        is_pr_event = event_type in ["pull_request_comment", "pull_request"]
        if is_pr_event and isinstance(payload, (PullRequestCommentPayload, PullRequestPayload)):
            pr = payload.pull_request
            return {
                "type": "pull_request",
                "number": pr.number,
                "title": pr.title,
                "state": pr.state,
                "html_url": pr.html_url,
            }
        return {}

    def _get_owner_login(self, owner: User | str | dict[str, Any]) -> str:
        """Extract login from repository owner which can be User, string, or dict.

        Args:
            owner: Repository owner from payload (User object, login string, or dict).

        Returns:
            Owner login string.

        Raises:
            ValueError: If owner cannot be resolved to a valid login string.
        """
        if isinstance(owner, str):
            if not owner:
                msg = "Owner login string is empty"
                raise ValueError(msg)
            return owner
        if isinstance(owner, dict):
            login = owner.get("login")
            if not login:
                # Try alternative keys that Gitea might use
                login = owner.get("username") or owner.get("name")
            if not login:
                msg = f"Owner dict missing 'login' key (also checked 'username', 'name'): {owner}"
                raise ValueError(msg)
            return str(login)
        if not hasattr(owner, "login") or not owner.login:
            msg = "Owner object missing 'login' attribute"
            raise ValueError(msg)
        return str(owner.login)

    def _determine_agents(self, trigger: str | None) -> list[AgentRole]:
        """Determine which agents to invoke based on trigger command.

        Args:
            trigger: Trigger command string.

        Returns:
            List of AgentRole enums to invoke.
        """
        if not trigger:
            return [AgentRole.ARCHITECT]

        trigger_lower = trigger.lower()

        # Multi-agent triggers (full pipeline) - check these FIRST
        multi_triggers = ["@ai-orchestra", "@orchestra", "/orchestra", "/propose", "/ai propose"]
        # Use word boundary to avoid substring matches (e.g. "/design" in "/design-review")
        for t in multi_triggers:
            if t in trigger_lower:
                # Ensure it's a whole word match (space, newline, or end of string)
                pattern = rf"(^|\s){re.escape(t)}(\s|$)"
                if re.search(pattern, trigger_lower):
                    return [
                        AgentRole.ARCHITECT,
                        AgentRole.CODER,
                        AgentRole.REVIEWER,
                        AgentRole.SECURITY,
                        AgentRole.DEVOPS,
                    ]

        # Single agent triggers mapping
        single_agent_triggers: dict[str, AgentRole] = {
            "@architect": AgentRole.ARCHITECT,
            "/design": AgentRole.ARCHITECT,
            "@coder": AgentRole.CODER,
            "/implement": AgentRole.CODER,
            "@reviewer": AgentRole.REVIEWER,
            "/review": AgentRole.REVIEWER,
            "@security": AgentRole.SECURITY,
            "/security-scan": AgentRole.SECURITY,
            "@devops": AgentRole.DEVOPS,
            "/deploy": AgentRole.DEVOPS,
            "/test": AgentRole.DEVOPS,
            "@teamlead": AgentRole.TEAM_LEAD,
            "@team-lead": AgentRole.TEAM_LEAD,
            "/help": AgentRole.TEAM_LEAD,
            "/ask": AgentRole.TEAM_LEAD,
            "/question": AgentRole.TEAM_LEAD,
        }

        for trigger_key, role in single_agent_triggers.items():
            # Use word boundary matching to avoid substring issues
            pattern = rf"(^|\s){re.escape(trigger_key)}(\s|$)"
            if re.search(pattern, trigger_lower):
                return [role]

        # Human selection triggers (/choose, /execute, /dry-run, /abort, /refine)
        selection_triggers = ["/choose", "/execute", "/dry-run", "/abort", "/refine"]
        if any(trigger_lower.startswith(t) for t in selection_triggers):
            # Return empty list - these are handled by the resume endpoint, not new agent runs
            return []

        # Default to architect for analysis
        return [AgentRole.ARCHITECT]

    def _route_decision(self, state: OrchestraState) -> str:
        """Decide which agent to route to first.

        Args:
            state: Current orchestra state.

        Returns:
            Next node name in the graph.
        """
        # If resuming from human selection (has proposals and human_selection),
        # skip agent routing and go directly to human decision
        if state.proposals and state.human_selection:
            return "resume"

        if not state.agent_roles:
            return "error"

        if len(state.agent_roles) == 1:
            return state.agent_roles[0].value

        return "multi"

    async def _route_node(self, state: OrchestraState) -> OrchestraState:
        """Route the event to appropriate agent(s).

        Args:
            state: Current orchestra state.

        Returns:
            Updated orchestra state with agent roles determined.
        """
        logger.info("Routing event", trigger=state.trigger_command, event_type=state.event_type)

        # Extract repo and issue/PR info for status display
        state.repo_info = self._extract_repo_info(state.payload)
        state.issue_or_pr_info = self._extract_issue_pr_info(state.payload, state.event_type)

        # Determine which agents to invoke based on trigger
        state.agent_roles = self._determine_agents(state.trigger_command)
        state.current_agent = state.agent_roles[0] if state.agent_roles else AgentRole.ARCHITECT
        state.status = "routing"

        self._add_thinking_log(
            state,
            state.current_agent,
            "thinking",
            f"Received {state.event_type} event with trigger: {state.trigger_command}. "
            f"Routing to agents: {[r.value for r in state.agent_roles]}",
        )

        # Load relevant skills for each agent
        for role in state.agent_roles:
            agent = self.agents[role]
            agent.load_skills(state.trigger_command, state.payload)

        return state

    async def _run_agent_node(self, state: OrchestraState, role: AgentRole) -> OrchestraState:
        """Run a specific agent and log thinking.

        Args:
            state: Current orchestra state.
            role: Agent role to run.

        Returns:
            Updated orchestra state with agent output.
        """
        logger.info(f"Running {role.value} agent")
        state.current_agent = role
        state.status = "analyzing"
        issue_info = state.issue_or_pr_info or {}
        self._add_thinking_log(
            state,
            role,
            "thinking",
            f"Starting {role.value} analysis for {issue_info.get('type', 'unknown')} "
            f"#{issue_info.get('number', '?')}: {issue_info.get('title', '')}",
        )

        agent = self.agents[role]
        result = await agent.run(state)
        state.agent_outputs[role] = result

        self._add_thinking_log(
            state,
            role,
            "output",
            f"{role.value} completed with confidence {result.confidence:.0%}. "
            f"Key findings: {result.analysis[:200]}...",
        )

        return state

    async def _architect_node(self, state: OrchestraState) -> OrchestraState:
        """Run Architect agent."""
        return await self._run_agent_node(state, AgentRole.ARCHITECT)

    async def _coder_node(self, state: OrchestraState) -> OrchestraState:
        """Run Coder agent."""
        return await self._run_agent_node(state, AgentRole.CODER)

    async def _reviewer_node(self, state: OrchestraState) -> OrchestraState:
        """Run Reviewer agent."""
        return await self._run_agent_node(state, AgentRole.REVIEWER)

    async def _security_node(self, state: OrchestraState) -> OrchestraState:
        """Run Security agent."""
        return await self._run_agent_node(state, AgentRole.SECURITY)

    async def _devops_node(self, state: OrchestraState) -> OrchestraState:
        """Run DevOps agent."""
        return await self._run_agent_node(state, AgentRole.DEVOPS)

    async def _team_lead_node(self, state: OrchestraState) -> OrchestraState:
        """Run Team Lead agent."""
        return await self._run_agent_node(state, AgentRole.TEAM_LEAD)

    async def _propose_node(self, state: OrchestraState) -> OrchestraState:
        """Generate solution proposals from agent outputs.

        Args:
            state: Current orchestra state.

        Returns:
            Updated orchestra state with proposals.
        """
        logger.info("Generating solution proposals")
        state.status = "proposing"
        self._add_thinking_log(
            state,
            None,
            "thinking",
            f"Generating {len(state.agent_outputs)} agent outputs into solution proposals",
        )
        proposals = await self.proposer.generate_proposals(state)
        state.proposals = proposals

        self._add_thinking_log(
            state,
            None,
            "output",
            f"Generated {len(proposals)} proposal(s) for human review",
        )
        return state

    async def _wait_human_node(self, state: OrchestraState) -> OrchestraState:
        """Wait for human selection via interrupt.

        Args:
            state: Current orchestra state.

        Returns:
            Updated orchestra state waiting for human input.
        """
        # Check if this is a resume (human_selection already set from /choose, /refine, /abort)
        is_resume = state.human_selection is not None

        logger.info(
            "Waiting for human selection",
            proposals=len(state.proposals),
            current_status=state.status,
            is_resume=is_resume,
        )
        state.status = "waiting_human"

        # Only post proposals to Gitea for new orchestrations (not resume)
        if not is_resume:
            # Format proposals for human review
            formatted = self.proposer.format_for_human(state.proposals)

            # Post to Gitea for human review
            await self._post_proposals_to_gitea(state, formatted)

            # For automated testing: auto-select first proposal if no human selection
            # In production, this would use LangGraph's interrupt() to pause execution
            logger.info("No human selection, auto-selecting first proposal for automated run")
            state.human_selection = {
                "action": "execute",
                "index": 0,
                "dry_run": True,  # Use dry-run for automated testing
            }
            state.status = "executing"
            logger.info(
                "Auto-selected first proposal, transitioning to executing",
                human_selection=state.human_selection,
            )
        else:
            # Resume case: human_selection already set, just log and continue
            logger.info(
                "Resuming with existing human selection",
                human_selection=state.human_selection,
            )  # Line length fix
            if state.human_selection and state.human_selection.get("action") == "execute":
                state.status = "executing"

        logger.info(
            "Returning from wait_human_node",
            status=state.status,
            human_selection=state.human_selection,
        )
        return state

    def _human_decision(self, state: OrchestraState) -> str:
        """Decide next step based on human selection.

        Args:
            state: Current orchestra state.

        Returns:
            Next node name in the graph.
        """
        if state.human_selection is None:
            return "error"

        action = state.human_selection.get("action")
        if action in ("execute", "choose", "dry-run"):
            return "execute"
        elif action == "refine":
            return "refine"
        elif action == "abort":
            return "abort"

        return "error"

    async def _execute_node(self, state: OrchestraState) -> OrchestraState:
        """Execute selected solution in sandbox.

        Args:
            state: Current orchestra state.

        Returns:
            Updated orchestra state with execution result.
        """
        logger.info("Executing solution in sandbox", selection=state.human_selection)

        if state.human_selection is None:
            logger.error("No human selection found")
            return state

        index = state.human_selection.get("index")
        if not isinstance(index, int) or index < 0 or index >= len(state.proposals):
            logger.error("Invalid proposal index", index=index, count=len(state.proposals))
            state.error = f"Invalid proposal index {index} (have {len(state.proposals)} proposals)"
            state.status = "error"
            return state

        selected_proposal = state.proposals[index]
        state.selected_proposal = selected_proposal
        state.status = "executing"

        self._add_thinking_log(
            state,
            None,
            "thinking",
            f"Executing proposal: {selected_proposal.title} in sandbox",
        )

        # Check if dry-run
        is_dry_run = state.human_selection.get("dry_run", False)

        result = await self.executor.execute(
            proposal=selected_proposal,
            state=state,
            dry_run=is_dry_run,
        )

        state.execution_result = result

        # If successful and not dry-run, push changes and create PR
        if result.success and not is_dry_run:
            self._add_thinking_log(
                state,
                None,
                "thinking",
                "Execution successful, pushing changes and creating PR",
            )
            # The executor runs in a sandbox; we need to get the sandbox_dir
            # For now, we'll handle PR creation in the post_result_node
            pass

        self._add_thinking_log(
            state,
            None,
            "output",
            f"Execution {'succeeded' if result.success else 'failed'}: {result.output[:200]}...",
        )

        return state

    async def _post_result_node(self, state: OrchestraState) -> OrchestraState:
        """Post execution result back to Gitea.

        Args:
            state: Current orchestra state.

        Returns:
            Updated orchestra state with completed status.
        """
        logger.info("Posting result to Gitea")

        if state.execution_result:
            await self._post_execution_result(state)

            # If successful execution and not dry-run, push changes and create PR
            is_dry_run = (
                state.human_selection.get("dry_run", False) if state.human_selection else False
            )
            if state.execution_result.success and not is_dry_run:
                await self._push_and_create_pr(state)
        elif state.human_selection and state.human_selection.get("action") == "abort":
            await self._post_abort_message(state)

        # Update the ORCHESTRA_STATE marker in the original proposal comment
        await self._update_state_marker_in_comment(state)

        state.status = "completed"
        return state

    async def _error_handler_node(self, state: OrchestraState) -> OrchestraState:
        """Handle errors.

        Args:
            state: Current orchestra state.

        Returns:
            Updated orchestra state with error status.
        """
        logger.error("Orchestra error", error=state.error)
        await self._post_error_message(state)
        # Update the ORCHESTRA_STATE marker in the comment to persist error state
        await self._update_state_marker_in_comment(state)
        state.status = "error"
        return state

    async def _post_proposals_to_gitea(self, state: OrchestraState, formatted: str) -> None:
        """Post proposals to Gitea issue/PR as comment with embedded state marker.

        Args:
            state: Current orchestra state.
            formatted: Formatted proposals markdown string.
        """
        try:
            # Create minimal state and encode for embedding
            minimal_state = MinimalOrchestraState.from_orchestra_state(state)
            encoded_state = encode_state_for_comment(minimal_state)

            # Embed state marker in the formatted proposals
            body_with_state = embed_state_marker(formatted, encoded_state)

            async with self.gitea_client as client:
                payload = state.payload
                if not payload or not hasattr(payload, "repository") or not payload.repository:
                    logger.warning("No repository info in payload, cannot post to Gitea")
                    return

                repo_owner = payload.repository.owner
                if isinstance(repo_owner, User):
                    owner: str = repo_owner.login
                elif repo_owner:
                    owner = str(repo_owner)
                else:
                    owner = ""
                repo: str = payload.repository.name or ""

                if (
                    state.event_type in ["issue_comment", "issues"]
                    and payload
                    and hasattr(payload, "issue")
                ):
                    issue_number = payload.issue.number
                    await client.create_issue_comment(owner, repo, issue_number, body_with_state)
                elif (
                    state.event_type in ["pull_request_comment", "pull_request"]
                    and payload
                    and hasattr(payload, "pull_request")
                ):
                    pr_number = payload.pull_request.number
                    await client.create_pr_comment(owner, repo, pr_number, body_with_state)
        except Exception as e:
            logger.exception("Failed to post proposals to Gitea", error=str(e))

    async def _post_execution_result(self, state: OrchestraState) -> None:
        """Post execution result to Gitea.

        Args:
            state: Current orchestra state.
        """
        try:
            async with self.gitea_client as client:
                payload = state.payload
                if not payload or not hasattr(payload, "repository") or not payload.repository:
                    logger.warning("No repository info in payload, cannot post to Gitea")
                    return

                repo_owner = payload.repository.owner
                if isinstance(repo_owner, User):
                    owner: str = repo_owner.login
                elif repo_owner:
                    owner = str(repo_owner)
                else:
                    owner = ""
                repo: str = payload.repository.name or ""

                result = state.execution_result
                if result is None:
                    logger.error("No execution result found")
                    return

                proposal_title = (
                    state.selected_proposal.title if state.selected_proposal else "Unknown"
                )
                is_dry_run = (
                    state.human_selection.get("dry_run", False) if state.human_selection else False
                )

                body = f"""## 🤖 AI Orchestra Execution Result

**Status:** {"✅ Success" if result.success else "❌ Failed"}
**Proposal:** {proposal_title}
**Mode:** {"Dry-run" if is_dry_run else "Production"}

### Output
```
{result.output}
```

### Changes Made
{result.changes_summary or "No changes made."}

---
*Executed by AI Orchestra*"""

                if (
                    state.event_type in ["issue_comment", "issues"]
                    and payload
                    and hasattr(payload, "issue")
                ):
                    issue_number = payload.issue.number
                    await client.create_issue_comment(owner, repo, issue_number, body)
                elif (
                    state.event_type in ["pull_request_comment", "pull_request"]
                    and payload
                    and hasattr(payload, "pull_request")
                ):
                    pr_number = payload.pull_request.number
                    await client.create_pr_comment(owner, repo, pr_number, body)
        except Exception as e:
            logger.exception("Failed to post execution result", error=str(e))

    async def _post_abort_message(self, state: OrchestraState) -> None:
        """Post abort message to Gitea.

        Args:
            state: Current orchestra state.
        """
        try:
            async with self.gitea_client as client:
                payload = state.payload
                if not payload or not hasattr(payload, "repository") or not payload.repository:
                    logger.warning("No repository info in payload, cannot post to Gitea")
                    return

                repo_owner = payload.repository.owner
                if isinstance(repo_owner, User):
                    owner: str = repo_owner.login
                elif repo_owner:
                    owner = str(repo_owner)
                else:
                    owner = ""
                repo: str = payload.repository.name or ""

                body = (
                    "## 🛑 AI Orchestra Aborted\n\n"
                    "Execution was aborted by user.\n\n---\n*AI Orchestra*"
                )

                if (
                    state.event_type in ["issue_comment", "issues"]
                    and payload
                    and hasattr(payload, "issue")
                ):
                    issue_number = payload.issue.number
                    await client.create_issue_comment(owner, repo, issue_number, body)
                elif (
                    state.event_type in ["pull_request_comment", "pull_request"]
                    and payload
                    and hasattr(payload, "pull_request")
                ):
                    pr_number = payload.pull_request.number
                    await client.create_pr_comment(owner, repo, pr_number, body)
        except Exception as e:
            logger.exception("Failed to post abort message", error=str(e))

    async def _post_error_message(self, state: OrchestraState) -> None:
        """Post error message to Gitea.

        Args:
            state: Current orchestra state.
        """
        try:
            async with self.gitea_client as client:
                payload = state.payload
                if not payload or not hasattr(payload, "repository") or not payload.repository:
                    logger.warning("No repository info in payload, cannot post to Gitea")
                    return

                repo_owner = payload.repository.owner
                if isinstance(repo_owner, User):
                    owner: str = repo_owner.login
                elif repo_owner:
                    owner = str(repo_owner)
                else:
                    owner = ""
                repo: str = payload.repository.name or ""

                body = (
                    "## ❌ AI Orchestra Error\n\n"
                    "An error occurred during processing:\n"
                    f"```\n{state.error}\n```\n\n---\n*AI Orchestra*"
                )

                if (
                    state.event_type in ["issue_comment", "issues"]
                    and payload
                    and hasattr(payload, "issue")
                ):
                    issue_number = payload.issue.number
                    await client.create_issue_comment(owner, repo, issue_number, body)
                elif (
                    state.event_type in ["pull_request_comment", "pull_request"]
                    and payload
                    and hasattr(payload, "pull_request")
                ):
                    pr_number = payload.pull_request.number
                    await client.create_pr_comment(owner, repo, pr_number, body)
        except Exception as e:
            logger.exception("Failed to post error message", error=str(e))

    async def _update_state_marker_in_comment(self, state: OrchestraState) -> None:
        """Update the ORCHESTRA_STATE marker in the Gitea comment with current state.

        Args:
            state: Current orchestra state to persist.
        """
        try:
            payload = state.payload
            if payload is None:
                logger.warning("No payload in state, cannot update state marker")
                return
            repo_info = self._extract_repo_and_issue_info(payload, state.event_type)
            if repo_info is None:
                return

            owner, repo, issue_number, is_pr = repo_info

            async with self.gitea_client as client:
                comments = await self._fetch_comments(client, owner, repo, issue_number, is_pr)
                await self._update_comment_with_state(client, owner, repo, comments, state)
        except Exception as e:
            logger.warning("Failed to update state marker in comment", error=str(e))

    def _extract_repo_and_issue_info(
        self, payload: AnyPayload, event_type: str
    ) -> tuple[str, str, int, bool] | None:
        """Extract repository and issue/PR info from payload.

        Returns:
            Tuple of (owner, repo, issue_number, is_pr) or None if invalid.
        """
        if not payload or not hasattr(payload, "repository") or not payload.repository:
            logger.warning("No repository info in payload, cannot update state marker")
            return None

        repo_owner = payload.repository.owner
        if isinstance(repo_owner, User):
            owner: str = repo_owner.login
        elif repo_owner:
            owner = str(repo_owner)
        else:
            owner = ""
        repo: str = payload.repository.name or ""

        issue_number = 0
        is_pr = False
        if self._is_issue_event(event_type, payload):
            issue_number = payload.issue.number  # type: ignore[attr-defined]
        elif self._is_pr_event(event_type, payload):
            issue_number = payload.pull_request.number  # type: ignore[attr-defined]
            is_pr = True

        if not issue_number:
            logger.warning("No issue/PR number in payload, cannot update state marker")
            return None

        return owner, repo, issue_number, is_pr

    async def _fetch_comments(
        self, client: GiteaClient, owner: str, repo: str, issue_number: int, is_pr: bool
    ) -> list[Any]:
        """Fetch comments from Gitea."""
        if is_pr:
            return await client.get_pr_comments(owner, repo, issue_number)
        return await client.get_issue_comments(owner, repo, issue_number)

    async def _update_comment_with_state(
        self,
        client: GiteaClient,
        owner: str,
        repo: str,
        comments: list[Any],
        state: OrchestraState,
    ) -> None:
        """Find comment with state marker and update it."""
        for comment in reversed(comments):
            body = (
                comment.get("body", "")
                if isinstance(comment, dict)
                else getattr(comment, "body", "")
            )
            encoded = extract_state_marker(body)
            if encoded:
                minimal_state = MinimalOrchestraState.from_orchestra_state(state)
                new_encoded = encode_state_for_comment(minimal_state)
                new_body = embed_state_marker(body, new_encoded)
                comment_id = (
                    comment.get("id") if isinstance(comment, dict) else getattr(comment, "id", None)
                )
                if comment_id:
                    await client.edit_issue_comment(owner, repo, comment_id, new_body)
                    logger.info(
                        "Updated ORCHESTRA_STATE marker in comment",
                        comment_id=comment_id,
                    )
                break

    def _is_issue_event(self, event_type: str, payload: AnyPayload) -> bool:
        """Check if event is an issue event."""
        return (
            event_type in ["issue_comment", "issues"]
            and payload is not None
            and hasattr(payload, "issue")
        )

    def _is_pr_event(self, event_type: str, payload: AnyPayload) -> bool:
        """Check if event is a PR event."""
        return (
            event_type in ["pull_request_comment", "pull_request"]
            and payload is not None
            and hasattr(payload, "pull_request")
        )

    async def _push_and_create_pr(self, state: OrchestraState) -> None:
        """Push changes from sandbox and create PR via Gitea API.

        Args:
            state: Current orchestra state with execution result.
        """
        try:
            # Get repo info
            repo_info = state.repo_info or {}
            owner = repo_info.get("owner", "")
            repo = repo_info.get("name", "")
            clone_url = repo_info.get("clone_url", "")

            if not owner or not repo or not clone_url:
                logger.warning("Missing repo info for PR creation")
                return

            # Check if the executor pushed a branch
            if state.execution_result and hasattr(state.execution_result, "metadata"):
                branch = state.execution_result.metadata.get("branch")
                if branch:
                    # Create PR via Gitea API
                    await self._create_pull_request(state, branch)
                    return

            logger.info("No branch info in execution result metadata - PR creation skipped")

        except Exception as e:
            logger.exception("Failed to push and create PR", error=str(e))

    async def _create_pull_request(self, state: OrchestraState, branch: str) -> None:
        """Create a pull request via Gitea API.

        Args:
            state: Current orchestra state.
            branch: Source branch name.
        """
        try:
            repo_info = state.repo_info or {}
            owner = repo_info.get("owner", "")
            repo = repo_info.get("name", "")

            if not owner or not repo:
                return

            proposal = state.selected_proposal
            if not proposal:
                return

            # Get default branch for base
            default_branch = repo_info.get("default_branch", "main")

            async with self.gitea_client as client:
                # Create PR
                pr_title = f"AI Orchestra: {proposal.title}"
                pr_body = f"""## AI Orchestra Pull Request

**Proposal:** {proposal.title}
**Description:** {proposal.description}

### Changes
{proposal.changes_summary or "See commit history for details."}

### Implementation Plan
{chr(10).join(f"- {step}" for step in proposal.implementation_plan)}

---
*Created by AI Orchestra*"""

                # Use Gitea client to create PR
                if hasattr(client, "create_pull_request"):
                    await client.create_pull_request(
                        owner=owner,
                        repo=repo,
                        title=pr_title,
                        body=pr_body,
                        head=branch,
                        base=default_branch,
                    )
                    logger.info("Created PR from branch", branch=branch)
                else:
                    logger.warning("Gitea client does not have create_pull_request method")

        except Exception as e:
            logger.exception("Failed to create PR", error=str(e))


# Global supervisor instance
_supervisor: MultiAgentSupervisor | None = None


def get_supervisor() -> MultiAgentSupervisor:
    """Get or create the global supervisor instance.

    Returns:
        MultiAgentSupervisor singleton instance.
    """
    global _supervisor  # noqa: PLW0603 - singleton pattern requires global
    if _supervisor is None:
        _supervisor = MultiAgentSupervisor()
    return _supervisor


def _reset_supervisor() -> None:
    """Reset the global supervisor instance (for testing)."""
    global _supervisor  # noqa: PLW0603 - singleton pattern requires global
    _supervisor = None

"""Multi-Agent Supervisor Router.

Routes incoming webhook events to appropriate agents based on trigger commands.
All classes and functions use strict typing with full type annotations and Google-style docstrings.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Hashable

    from src.webhook.models import User

from fastapi import APIRouter, HTTPException
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, StateGraph
from langgraph.types import Command, interrupt
from pydantic import BaseModel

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
from src.orchestra.state.orchestra_state import OrchestraState
from src.skills.loader import SkillLoader

if TYPE_CHECKING:
    from langchain_core.runnables import RunnableConfig
    from langgraph.graph.state import CompiledStateGraph

    CompiledGraph = CompiledStateGraph
else:
    CompiledGraph = Any

logger = get_logger(__name__)

# FastAPI router for orchestra endpoints
router = APIRouter()


# Request/Response models
class HumanSelectionRequest(BaseModel):
    """Request for human selection.

    Attributes:
        delivery_id: Unique delivery identifier.
        action: Action to take (execute, refine, abort, choose).
        index: Index of selected proposal.
        dry_run: Whether to run in dry-run mode.
        feedback: Optional feedback text for refine action.
    """

    delivery_id: str
    action: str  # "execute", "refine", "abort", "choose"
    index: int | None = None  # Index of selected proposal
    dry_run: bool = False
    feedback: str | None = None


class StatusResponse(BaseModel):
    """Status response.

    Attributes:
        delivery_id: Unique delivery identifier.
        status: Current status string.
        current_step: Current step in orchestration.
        proposals_count: Number of proposals generated.
        error: Error message if any.
    """

    delivery_id: str
    status: str
    current_step: str | None = None
    proposals_count: int | None = None
    error: str | None = None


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
        self.proposer = SolutionProposer(temperature=0.0)
        self.executor = SandboxExecutor()
        self.gitea_client = GiteaClient()
        self._graph = self._build_graph()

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
            },
        )

        # Multi-agent chain: architect -> coder -> reviewer -> security -> devops -> propose.
        # Use a conditional decision so each chain node only advances to the next
        # uncompleted agent (or to propose when the chain is done). Single-agent
        # triggers go straight to propose.
        # LangGraph runs ALL outgoing edges in parallel, so plain edges would
        # race propose ahead of the remaining chain agents.
        def _chain_decision(state: OrchestraState) -> str:
            """Decide next step in the multi-agent chain or go to propose."""
            # Single-agent trigger: if only one agent role was requested, go straight to propose.
            # Check trigger_command to determine if it was a single-agent trigger.
            if state.trigger_command:
                trigger_lower = state.trigger_command.lower()
                single_triggers = [
                    "@architect",
                    "/design",
                    "@coder",
                    "/implement",
                    "@reviewer",
                    "/review",
                    "@security",
                    "/security-scan",
                    "@devops",
                    "/deploy",
                    "/test",
                    "@teamlead",
                    "@team-lead",
                    "/help",
                    "/ask",
                    "/question",
                ]
                if any(t in trigger_lower for t in single_triggers):
                    return "propose"

            chain = [
                AgentRole.ARCHITECT,
                AgentRole.CODER,
                AgentRole.REVIEWER,
                AgentRole.SECURITY,
                AgentRole.DEVOPS,
            ]
            completed = set(state.agent_outputs.keys())

            # Single-agent trigger: go straight to propose if word-boundary matched.
            if state.trigger_command:
                trigger_lower = state.trigger_command.lower()
                single_triggers = [
                    "@architect",
                    "/design",
                    "@coder",
                    "/implement",
                    "@reviewer",
                    "/review",
                    "@security",
                    "/security-scan",
                    "@devops",
                    "/deploy",
                    "/test",
                    "@teamlead",
                    "@team-lead",
                    "/help",
                    "/ask",
                    "/question",
                ]
                for t in single_triggers:
                    pattern = rf"(^|\s){re.escape(t)}(\s|$)"
                    if re.search(pattern, trigger_lower):
                        return "propose"

            for role in chain:
                if role not in completed:
                    return role.value
            return "propose"

        _chain_targets: dict[Hashable, str] = {
            AgentRole.ARCHITECT.value: "architect",
            AgentRole.CODER.value: "coder",
            AgentRole.REVIEWER.value: "reviewer",
            AgentRole.SECURITY.value: "security",
            AgentRole.DEVOPS.value: "devops",
            AgentRole.TEAM_LEAD.value: "propose",  # team_lead goes to propose, not end
            "propose": "propose",
        }

        workflow.add_conditional_edges("architect", _chain_decision, _chain_targets)
        workflow.add_conditional_edges("coder", _chain_decision, _chain_targets)
        workflow.add_conditional_edges("reviewer", _chain_decision, _chain_targets)
        workflow.add_conditional_edges("security", _chain_decision, _chain_targets)
        workflow.add_conditional_edges("devops", _chain_decision, _chain_targets)
        workflow.add_conditional_edges("team_lead", _chain_decision, _chain_targets)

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

        return workflow.compile(checkpointer=MemorySaver())

    async def _route_node(self, state: OrchestraState) -> OrchestraState:
        """Route the event to appropriate agent(s).

        Args:
            state: Current orchestra state.

        Returns:
            Updated orchestra state with agent roles determined.
        """
        logger.info("Routing event", trigger=state.trigger_command, event_type=state.event_type)

        # Determine which agents to invoke based on trigger
        state.agent_roles = self._determine_agents(state.trigger_command)
        state.current_agent = state.agent_roles[0] if state.agent_roles else AgentRole.ARCHITECT

        # Load relevant skills for each agent
        for role in state.agent_roles:
            agent = self.agents[role]
            agent.load_skills(state.trigger_command, state.payload)

        return state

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
        if not state.agent_roles:
            return "error"

        if len(state.agent_roles) == 1:
            return state.agent_roles[0].value

        return "multi"

    async def _architect_node(self, state: OrchestraState) -> OrchestraState:
        """Run Architect agent.

        Args:
            state: Current orchestra state.

        Returns:
            Updated orchestra state with architect output.
        """
        logger.info("Running Architect agent")
        state.current_agent = AgentRole.ARCHITECT
        agent = self.agents[AgentRole.ARCHITECT]
        result = await agent.run(state)
        state.agent_outputs[AgentRole.ARCHITECT] = result
        return state

    async def _coder_node(self, state: OrchestraState) -> OrchestraState:
        """Run Coder agent.

        Args:
            state: Current orchestra state.

        Returns:
            Updated orchestra state with coder output.
        """
        logger.info("Running Coder agent")
        state.current_agent = AgentRole.CODER
        agent = self.agents[AgentRole.CODER]
        result = await agent.run(state)
        state.agent_outputs[AgentRole.CODER] = result
        return state

    async def _reviewer_node(self, state: OrchestraState) -> OrchestraState:
        """Run Reviewer agent.

        Args:
            state: Current orchestra state.

        Returns:
            Updated orchestra state with reviewer output.
        """
        logger.info("Running Reviewer agent")
        state.current_agent = AgentRole.REVIEWER
        agent = self.agents[AgentRole.REVIEWER]
        result = await agent.run(state)
        state.agent_outputs[AgentRole.REVIEWER] = result
        return state

    async def _security_node(self, state: OrchestraState) -> OrchestraState:
        """Run Security agent.

        Args:
            state: Current orchestra state.

        Returns:
            Updated orchestra state with security output.
        """
        logger.info("Running Security agent")
        state.current_agent = AgentRole.SECURITY
        agent = self.agents[AgentRole.SECURITY]
        result = await agent.run(state)
        state.agent_outputs[AgentRole.SECURITY] = result
        return state

    async def _devops_node(self, state: OrchestraState) -> OrchestraState:
        """Run DevOps agent.

        Args:
            state: Current orchestra state.

        Returns:
            Updated orchestra state with devops output.
        """
        logger.info("Running DevOps agent")
        state.current_agent = AgentRole.DEVOPS
        agent = self.agents[AgentRole.DEVOPS]
        result = await agent.run(state)
        state.agent_outputs[AgentRole.DEVOPS] = result
        return state

    async def _team_lead_node(self, state: OrchestraState) -> OrchestraState:
        """Run Team Lead agent.

        Args:
            state: Current orchestra state.

        Returns:
            Updated orchestra state with team lead output.
        """
        logger.info("Running Team Lead agent")
        state.current_agent = AgentRole.TEAM_LEAD
        agent = self.agents[AgentRole.TEAM_LEAD]
        result = await agent.run(state)
        state.agent_outputs[AgentRole.TEAM_LEAD] = result
        return state

    async def _propose_node(self, state: OrchestraState) -> OrchestraState:
        """Generate solution proposals from agent outputs.

        Args:
            state: Current orchestra state.

        Returns:
            Updated orchestra state with proposals.
        """
        logger.info("Generating solution proposals")
        proposals = await self.proposer.generate_proposals(state)
        state.proposals = proposals
        return state

    async def _wait_human_node(self, state: OrchestraState) -> OrchestraState:
        """Wait for human selection via LangGraph interrupt.

        Args:
            state: Current orchestra state.

        Returns:
            Updated orchestra state with human selection.
        """
        logger.info("Waiting for human selection", proposals=len(state.proposals))

        # Only post proposals on first entry (not on resume from interrupt).
        # LangGraph re-runs this node on resume; guard by checking if already posted.
        if not getattr(state, "proposals_posted", False):
            formatted = self.proposer.format_for_human(state.proposals)
            await self._post_proposals_to_gitea(state, formatted)
            state.proposals_posted = True

        # Use LangGraph interrupt to pause execution and wait for human input
        # The interrupt value contains the proposals for the human to review.
        # Note: index is 0-based for internal consistency (webhook handler also uses 0-based)
        human_input = interrupt(
            {
                "type": "human_selection",
                "proposals": [
                    {
                        "index": i,  # 0-based for internal consistency
                        "title": p.title,
                        "description": p.description,
                        "confidence": p.confidence,
                        "effort": p.estimated_effort,
                    }
                    for i, p in enumerate(state.proposals)
                ],
                "delivery_id": state.delivery_id,
            }
        )

        # When resumed, human_input contains the selection from Command(resume=...)
        if isinstance(human_input, dict):
            state.human_selection = human_input
        state.status = "human_selected"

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

        # Handle both formats: direct action or index-based
        action = state.human_selection.get("action")
        index = state.human_selection.get("index")

        # Index is now 0-based (from interrupt and webhook handler).
        # Validate range.
        if index is not None and state.proposals and not (0 <= index < len(state.proposals)):
            return "error"

        if action in {"execute", "choose", "dry-run"}:
            return "execute"
        if action == "refine":
            return "refine"
        if action == "abort":
            return "abort"

        # If action is None or unknown, require explicit action - don't default to execute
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
            state.error = "No human selection found"
            return state

        index = state.human_selection.get("index")
        if index is None:
            logger.error("No proposal index in human selection")
            state.error = "No proposal index specified"
            return state

        # Index is 0-based (from interrupt or webhook handler)
        if not (0 <= index < len(state.proposals)):
            logger.error("Proposal index out of range", index=index, count=len(state.proposals))
            state.error = (
                f"Invalid proposal index {index} (valid range: 0-{len(state.proposals) - 1})"
            )
            return state

        selected_proposal = state.proposals[index]
        state.selected_proposal = selected_proposal

        # Check if dry-run
        is_dry_run = state.human_selection.get("dry_run", False)

        result = await self.executor.execute(
            proposal=selected_proposal,
            state=state,
            dry_run=is_dry_run,
        )

        state.execution_result = result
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
        elif state.human_selection and state.human_selection.get("action") == "abort":
            await self._post_abort_message(state)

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
        state.status = "error"
        return state

    async def _post_proposals_to_gitea(self, state: OrchestraState, formatted: str) -> None:
        """Post proposals to Gitea issue/PR as comment.

        Args:
            state: Current orchestra state.
            formatted: Formatted proposals markdown string.
        """
        # Use persisted Gitea context if payload is not available (checkpoint recovery)
        if (
            state.payload
            and state.payload.repository
            and state.payload.repository.owner is not None
        ):
            owner = self._get_owner_login(state.payload.repository.owner)
            repo = state.payload.repository.name
            issue_number = (
                getattr(state.payload.issue, "number", None)
                if hasattr(state.payload, "issue")
                else None
            )
            pr_number = (
                getattr(state.payload.pull_request, "number", None)
                if hasattr(state.payload, "pull_request")
                else None
            )
        else:
            # Fallback to persisted fields
            owner = state.gitea_owner
            repo = state.gitea_repo
            issue_number = state.gitea_issue_number
            pr_number = state.gitea_pr_number

        if not owner or not repo:
            logger.error("Missing Gitea context (owner/repo) for posting proposals")
            return

        try:
            async with self.gitea_client as client:
                if issue_number is not None:
                    await client.create_issue_comment(owner, repo, issue_number, formatted)
                elif pr_number is not None:
                    await client.create_pr_comment(owner, repo, pr_number, formatted)
                else:
                    logger.error("Missing issue/PR number for posting proposals")
        except Exception as e:
            logger.exception("Failed to post proposals to Gitea", error=str(e))

    async def _post_execution_result(self, state: OrchestraState) -> None:
        """Post execution result to Gitea.

        Args:
            state: Current orchestra state.
        """
        # Use persisted Gitea context if payload is not available (checkpoint recovery)
        if (
            state.payload
            and state.payload.repository
            and state.payload.repository.owner is not None
        ):
            owner = self._get_owner_login(state.payload.repository.owner)
            repo = state.payload.repository.name
            issue_number = (
                getattr(state.payload.issue, "number", None)
                if hasattr(state.payload, "issue")
                else None
            )
            pr_number = (
                getattr(state.payload.pull_request, "number", None)
                if hasattr(state.payload, "pull_request")
                else None
            )
        else:
            # Fallback to persisted fields
            owner = state.gitea_owner
            repo = state.gitea_repo
            issue_number = state.gitea_issue_number
            pr_number = state.gitea_pr_number

        if not owner or not repo:
            logger.error("Missing Gitea context (owner/repo) for posting execution result")
            return

        result = state.execution_result
        if result is None:
            logger.error("No execution result found")
            return

        proposal_title = state.selected_proposal.title if state.selected_proposal else "Unknown"
        is_dry_run = state.human_selection.get("dry_run", False) if state.human_selection else False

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

        try:
            async with self.gitea_client as client:
                if issue_number is not None:
                    await client.create_issue_comment(owner, repo, issue_number, body)
                elif pr_number is not None:
                    await client.create_pr_comment(owner, repo, pr_number, body)
                else:
                    logger.error("Missing issue/PR number for posting execution result")
        except Exception as e:
            logger.exception("Failed to post execution result to Gitea", error=str(e))

    async def _post_abort_message(self, state: OrchestraState) -> None:
        """Post abort message to Gitea.

        Args:
            state: Current orchestra state.
        """
        # Use persisted Gitea context if payload is not available (checkpoint recovery)
        if (
            state.payload
            and state.payload.repository
            and state.payload.repository.owner is not None
        ):
            owner = self._get_owner_login(state.payload.repository.owner)
            repo = state.payload.repository.name
            issue_number = (
                getattr(state.payload.issue, "number", None)
                if hasattr(state.payload, "issue")
                else None
            )
            pr_number = (
                getattr(state.payload.pull_request, "number", None)
                if hasattr(state.payload, "pull_request")
                else None
            )
        else:
            # Fallback to persisted fields
            owner = state.gitea_owner
            repo = state.gitea_repo
            issue_number = state.gitea_issue_number
            pr_number = state.gitea_pr_number

        if not owner or not repo:
            logger.error("Missing Gitea context (owner/repo) for posting abort message")
            return

        body = "## 🛑 AI Orchestra Aborted\n\nExecution was aborted by user.\n\n---\n*AI Orchestra*"

        try:
            async with self.gitea_client as client:
                if issue_number is not None:
                    await client.create_issue_comment(owner, repo, issue_number, body)
                elif pr_number is not None:
                    await client.create_pr_comment(owner, repo, pr_number, body)
                else:
                    logger.error("Missing issue/PR number for posting abort message")
        except Exception as e:
            logger.exception("Failed to post abort message", error=str(e))

    async def _post_error_message(self, state: OrchestraState) -> None:
        """Post error message to Gitea.

        Args:
            state: Current orchestra state.
        """
        # Use persisted Gitea context if payload is not available (checkpoint recovery)
        if (
            state.payload
            and state.payload.repository
            and state.payload.repository.owner is not None
        ):
            owner = self._get_owner_login(state.payload.repository.owner)
            repo = state.payload.repository.name
            issue_number = (
                getattr(state.payload.issue, "number", None)
                if hasattr(state.payload, "issue")
                else None
            )
            pr_number = (
                getattr(state.payload.pull_request, "number", None)
                if hasattr(state.payload, "pull_request")
                else None
            )
        else:
            # Fallback to persisted fields
            owner = state.gitea_owner
            repo = state.gitea_repo
            issue_number = state.gitea_issue_number
            pr_number = state.gitea_pr_number

        if not owner or not repo:
            logger.error("Missing Gitea context (owner/repo) for posting error message")
            return

        body = (
            "## ❌ AI Orchestra Error\n\n"
            "An error occurred during processing:\n"
            f"```\n{state.error}\n```\n\n---\n*AI Orchestra*"
        )

        try:
            async with self.gitea_client as client:
                if issue_number is not None:
                    await client.create_issue_comment(owner, repo, issue_number, body)
                elif pr_number is not None:
                    await client.create_pr_comment(owner, repo, pr_number, body)
                else:
                    logger.error("Missing issue/PR number for posting error message")
        except Exception as e:
            logger.exception("Failed to post error message", error=str(e))


# Global supervisor instance
_supervisor: MultiAgentSupervisor | None = None


def get_supervisor() -> MultiAgentSupervisor:
    """Get or create the global supervisor instance.

    Returns:
        MultiAgentSupervisor singleton instance.
    """
    global _supervisor  # noqa: PLW0603  # singleton pattern
    if _supervisor is None:
        _supervisor = MultiAgentSupervisor()
    return _supervisor


def _reset_supervisor() -> None:
    """Reset the global supervisor instance (for testing)."""
    global _supervisor  # noqa: PLW0603  # singleton pattern
    _supervisor = None


# FastAPI endpoints
@router.post("/resume")
async def resume_human_selection(request: HumanSelectionRequest) -> dict[str, Any]:
    """Resume execution with human selection.

    Uses LangGraph's Command(resume=...) to continue the interrupted graph.

    Args:
        request: Human selection request. The delivery_id field contains
        the stable thread_id (issue/PR number), not the webhook delivery_id.

    Returns:
        Acknowledgment response.
    """
    try:
        supervisor = get_supervisor()

        # Build the human selection data to resume with
        human_selection_data = {
            "action": request.action,
            "index": request.index,
            "dry_run": request.dry_run,
        }

        # Add feedback if present (for refine action)
        if hasattr(request, "feedback") and request.feedback:
            human_selection_data["feedback"] = request.feedback

        # Resume the graph execution with the human selection
        # Use the stable thread_id (issue/PR number) from request.delivery_id
        config: RunnableConfig = {"configurable": {"thread_id": request.delivery_id}}

        # Use Command to resume the graph from the interrupt
        resume_command: Command[Any] = Command(resume=human_selection_data)

        # Invoke the graph with the resume command
        await supervisor._graph.ainvoke(resume_command, config=config)

    except Exception as e:
        logger.exception("Failed to process human selection", error=str(e))
        raise HTTPException(status_code=500, detail=str(e)) from e

    else:
        return {
            "status": "resumed",
            "delivery_id": request.delivery_id,
            "action": request.action,
            "index": request.index,
            "dry_run": request.dry_run,
        }


@router.get("/status/{delivery_id}")
async def get_status(delivery_id: str) -> StatusResponse:
    """Get status of an ongoing orchestration.

    Args:
        delivery_id: Unique delivery identifier.

    Returns:
        StatusResponse with current status.
    """
    try:
        # This would check the LangGraph state
        # For now, return a placeholder response
        return StatusResponse(
            delivery_id=delivery_id,
            status="unknown",
            current_step=None,
            proposals_count=None,
            error=None,
        )
    except Exception as e:
        logger.exception("Failed to get status", error=str(e))
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.get("/health")
async def health_check() -> dict[str, str]:
    """Health check for orchestra service.

    Returns:
        Health status dictionary.
    """
    return {
        "status": "healthy",
        "service": "ai-orchestra",
        "version": "1.0.0",
    }

"""Workflow Executor for Orchestra.

Orchestrates the sequential execution of roles: Architect -> Coder -> Reviewer -> DevOps -> Security
with guardrails, human approval gates, and direct interaction protocols.
"""

from __future__ import annotations

from pathlib import Path

from src.config import settings
from src.gitea_orchestra.mcp_client import GiteaMCPClient
from src.observability.logging import LoggingConfig
from src.orchestra.agents.claude_sdk_agent_pool import ClaudeSDKAgentPool
from src.orchestra.sandbox.clone_url_handler import CloneURLHandler
from src.orchestra.sandbox.sandbox_manager import SandboxManager
from src.orchestra.state.new_models.state_manager import StateManager
from src.orchestra.state.new_models.workflow_state import (
    AgentRole,
    WorkflowState,
    WorkflowStatus,
)
from src.orchestra.workflow.config import _PhaseRunnerConfig
from src.orchestra.workflow.phase_runner import PhaseRunner

logger = LoggingConfig.get_logger(__name__)


class WorkflowExecutor:
    """Executes the sequential role workflow."""

    def __init__(self, issue_id: int, owner: str, repo: str) -> None:
        """Initialize the workflow executor.

        Args:
            issue_id: The issue ID.
            owner: Repository owner.
            repo: Repository name.
        """
        self.issue_id = issue_id
        self.owner = owner
        self.repo = repo
        self.state_manager = StateManager()
        self.mcp_client = GiteaMCPClient()
        # Sandbox path includes owner/repo for multi-repo support
        self.sandbox_base = (
            Path(settings.ORCHESTRA_SANDBOX_BASE_PATH) / owner / repo / str(issue_id)
        )
        self.agent_pool = ClaudeSDKAgentPool(issue_id, self.mcp_client, self.sandbox_base)
        self.sandbox_manager = SandboxManager(self.sandbox_base, owner, repo)
        self.clone_url_handler = CloneURLHandler(
            gitea_url=settings.GITEA_URL,
            gitea_root_url=settings.GITEA_ROOT_URL,
            gitea_runner_token=settings.GITEA_RUNNER_TOKEN,
        )
        self._phase_runner = PhaseRunner(
            _PhaseRunnerConfig(
                issue_id=issue_id,
                owner=owner,
                repo=repo,
                state_manager=self.state_manager,
                mcp_client=self.mcp_client,
                agent_pool=self.agent_pool,
                sandbox_manager=self.sandbox_manager,
            )
        )

    async def execute(self, trigger_role: AgentRole, trigger_action: str) -> bool:
        """Execute the workflow starting from the trigger role."""
        logger.info(
            f"Starting workflow execution for issue {self.issue_id}",
            trigger_role=trigger_role.value,
            trigger_action=trigger_action,
        )

        async with self.mcp_client.connect():
            # Get current state
            state = self.state_manager.get_state(self.issue_id)
            if not state:
                logger.error("No workflow state found", issue_id=self.issue_id)
                return False

            # Handle "continue" action from approval
            if trigger_action == "continue":
                return await self._resume_workflow(state)

            # Determine starting phase based on trigger
            # For now, always start from Architect if not already in progress
            if state.status == WorkflowStatus.PENDING or state.current_role is None:
                return await self._run_full_workflow(state)

            # Resume from current role
            return await self._resume_workflow(state)

    async def _run_full_workflow(self, state: WorkflowState) -> bool:
        """Run the complete workflow from Architect to Security.

        Stops at each human approval gate and resumes on the next
        `/orchestra <role> approve` command.
        """
        success = True
        try:
            role_order = [
                AgentRole.ARCHITECT,
                AgentRole.CODER,
                AgentRole.REVIEWER,
                AgentRole.DEVOPS,
                AgentRole.SECURITY,
            ]
            phase_runners = {
                AgentRole.ARCHITECT: self._phase_runner.run_architect,
                AgentRole.CODER: self._phase_runner.run_coder,
                AgentRole.REVIEWER: self._phase_runner.run_reviewer,
                AgentRole.DEVOPS: self._phase_runner.run_devops,
                AgentRole.SECURITY: self._phase_runner.run_security,
            }
            for role in role_order:
                # Refresh state to catch a human approval gate set by the previous phase
                refreshed = self.state_manager.get_state(self.issue_id)
                if refreshed is None:
                    logger.error("Workflow state lost", issue_id=self.issue_id)
                    return False
                current_state = refreshed
                awaiting = (
                    isinstance(current_state.status, str)
                    and current_state.status == WorkflowStatus.AWAITING_APPROVAL.value
                )
                if awaiting:
                    logger.info(
                        "Workflow awaiting approval, waiting for human decision",
                        issue_id=self.issue_id,
                        role=current_state.current_role.value
                        if current_state.current_role
                        else None,
                    )
                    return True
                if not await phase_runners[role](current_state):
                    success = False
                    break
            if success:
                final_state = self.state_manager.get_state(self.issue_id)
                if final_state is not None:
                    await self._complete_workflow(final_state)

        except Exception as e:
            logger.exception("Workflow execution failed", issue_id=self.issue_id, error=str(e))
            state.status = WorkflowStatus.FAILED
            state.error = str(e)
            self.state_manager.update_state(self.issue_id, state)
            success = False

        return success

    async def _complete_workflow(self, state: WorkflowState) -> None:
        """Mark workflow as complete and ready for user merge."""
        logger.info("Workflow completed successfully", issue_id=self.issue_id)

        state.status = WorkflowStatus.COMPLETED
        state.current_role = None
        self.state_manager.update_state(self.issue_id, state)

        # Post final comment via MCP
        async with self.mcp_client.connect():
            await self.mcp_client.comment_issue(
                owner=self.owner,
                repo=self.repo,
                number=self.issue_id,
                body=(
                    "✅ **Orchestra Workflow Complete**\n\n"
                    f"All phases passed for issue #{self.issue_id}.\n"
                    "The feature branch is ready. Please create a PR from `develop`\n"
                    "to `main` to merge."
                ),
            )

    async def _resume_workflow(self, state: WorkflowState) -> bool:
        """Resume workflow from the current role after approval."""
        logger.info(
            "Resuming workflow",
            issue_id=self.issue_id,
            current_role=state.current_role.value if state.current_role else None,
        )

        if state.current_role is None:
            logger.error("No current role to resume from", issue_id=self.issue_id)
            return False

        # Continue from the role after the approved one
        role_order = [
            AgentRole.ARCHITECT,
            AgentRole.CODER,
            AgentRole.REVIEWER,
            AgentRole.DEVOPS,
            AgentRole.SECURITY,
        ]
        try:
            current_idx = role_order.index(state.current_role)
        except ValueError:
            logger.exception("Invalid current role", role=state.current_role.value)
            return False

        # If current role was just approved, move to next
        next_idx = current_idx + 1 if state.status == WorkflowStatus.IN_PROGRESS else current_idx

        if next_idx >= len(role_order):
            # All phases complete
            await self._complete_workflow(state)
            return True

        next_role = role_order[next_idx]
        logger.info("Continuing to next phase", next_role=next_role.value)

        # Execute remaining phases using PhaseRunner
        phase_runners = {
            AgentRole.ARCHITECT: self._phase_runner.run_architect,
            AgentRole.CODER: self._phase_runner.run_coder,
            AgentRole.REVIEWER: self._phase_runner.run_reviewer,
            AgentRole.DEVOPS: self._phase_runner.run_devops,
            AgentRole.SECURITY: self._phase_runner.run_security,
        }
        for role in role_order[next_idx:]:
            runner = phase_runners[role]
            if not await runner(state):
                return False

        await self._complete_workflow(state)
        return True

    @staticmethod
    async def run_workflow(
        issue_id: int, owner: str, repo: str, trigger_role: AgentRole, trigger_action: str
    ) -> bool:
        """Entry point to run workflow.

        Args:
            issue_id: The issue ID.
            owner: Repository owner.
            repo: Repository name.
            trigger_role: Role that triggered the workflow.
            trigger_action: Action that triggered the workflow.

        Returns:
            True if workflow completed successfully.
        """
        executor = WorkflowExecutor(issue_id, owner, repo)
        return await executor.execute(trigger_role, trigger_action)

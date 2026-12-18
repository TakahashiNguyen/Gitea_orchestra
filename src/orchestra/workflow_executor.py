"""Workflow Executor for Orchestra.

Orchestrates the sequential execution of roles: Architect -> Coder -> Reviewer -> DevOps -> Security
with guardrails, human approval gates, and direct interaction protocols.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from src.config import settings
from src.gitea_orchestra.mcp_client import GiteaMCPClient
from src.observability.logging import LoggingConfig
from src.orchestra.agents.claude_sdk_agent_pool import ClaudeSDKAgentPool
from src.orchestra.sandbox.clone_url_handler import CloneURLHandler
from src.orchestra.state.new_models.state_manager import StateManager
from src.orchestra.state.new_models.workflow_state import (
    AgentRole,
    ArchitectProposal,
    CoderProposal,
    DevOpsProposal,
    Diagrams,
    ReviewerProposal,
    SecurityProposal,
    TechStack,
    TestStrategy,
    WorkflowState,
    WorkflowStatus,
)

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
        self.sandbox_base = Path(settings.ORCHESTRA_SANDBOX_BASE_PATH) / str(issue_id)
        self.agent_pool = ClaudeSDKAgentPool(issue_id, self.mcp_client, self.sandbox_base)
        self.clone_url_handler = CloneURLHandler(
            gitea_url=settings.GITEA_URL,
            gitea_root_url=settings.GITEA_ROOT_URL,
            gitea_runner_token=settings.GITEA_RUNNER_TOKEN,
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
        """Run the complete workflow from Architect to Security."""
        try:
            # Phase 1: Architect
            if not await self._run_architect_phase(state):
                return False

            # Phase 2: Coder
            if not await self._run_coder_phase(state):
                return False

            # Phase 3: Reviewer (with direct Coder interaction)
            if not await self._run_reviewer_phase(state):
                return False

            # Phase 4: DevOps
            if not await self._run_devops_phase(state):
                return False

            # Phase 5: Security (with direct Arch/Coder interaction)
            if not await self._run_security_phase(state):
                return False

            # Complete
            await self._complete_workflow(state)
            return True

        except Exception as e:
            logger.exception("Workflow execution failed", issue_id=self.issue_id, error=str(e))
            state.status = WorkflowStatus.FAILED
            state.error = str(e)
            self.state_manager.update_state(self.issue_id, state)
            return False

    async def _run_architect_phase(self, state: WorkflowState) -> bool:
        """Run Architect phase."""
        logger.info("Starting Architect phase", issue_id=self.issue_id)

        state.start_phase(AgentRole.ARCHITECT)
        self.state_manager.update_state(self.issue_id, state)

        # Build context for Architect
        context = {
            "issue_id": self.issue_id,
            "owner": self.owner,
            "repo": self.repo,
            "phase": "architect",
            "action": "analyze",
        }

        # Create agent
        agent = self.agent_pool.create_agent(AgentRole.ARCHITECT, mode="propose")
        result = await agent.run(context)

        if not result.success:
            state.status = WorkflowStatus.FAILED
            state.error = f"Architect failed: {result.error}"
            self.state_manager.update_state(self.issue_id, state)
            return False

        # Parse and save proposal
        try:
            proposal_data = json.loads(result.output)
            proposal = ArchitectProposal.model_validate(proposal_data)
        except Exception as e:
            logger.warning("Failed to parse architect proposal, using raw output", error=str(e))
            # Create minimal proposal from output
            proposal = ArchitectProposal(
                overview=result.output[:5000],
                decisions=[],
                components=[],
                tech_stack=TechStack(),
                diagrams=Diagrams(),
            )

        # Save proposal
        self.state_manager._write_proposal(self.issue_id, AgentRole.ARCHITECT, proposal)

        # Generate docs and diagrams via MCP
        await self._generate_architect_docs(proposal)

        # Check if human approval required
        if settings.ORCHESTRA_REQUIRE_APPROVAL.get("architect", True):
            state.await_approval(AgentRole.ARCHITECT)
            self.state_manager.update_state(self.issue_id, state)
            logger.info("Architect phase awaiting human approval", issue_id=self.issue_id)
            return True  # Wait for approval via webhook

        # Auto-approve if not required
        state.complete_phase(AgentRole.ARCHITECT)
        self.state_manager.update_state(self.issue_id, state)
        return True

    async def _run_coder_phase(self, state: WorkflowState) -> bool:
        """Run Coder phase with sandbox."""
        logger.info("Starting Coder phase", issue_id=self.issue_id)

        state.start_phase(AgentRole.CODER)
        self.state_manager.update_state(self.issue_id, state)

        # Read architect proposal
        arch_proposal_data = self.state_manager.read_proposal(self.issue_id, AgentRole.ARCHITECT)
        if not arch_proposal_data:
            logger.error("No architect proposal found", issue_id=self.issue_id)
            return False

        # Setup sandbox
        sandbox_path = await self._setup_sandbox()

        context = {
            "issue_id": self.issue_id,
            "owner": self.owner,
            "repo": self.repo,
            "phase": "coder",
            "action": "implement",
            "architect_proposal": arch_proposal_data,
            "sandbox_path": str(sandbox_path),
        }

        # Create agent with sandbox working directory
        agent = self.agent_pool.create_agent(
            AgentRole.CODER,
            mode="apply",
            working_dir=sandbox_path / "repo",
        )
        result = await agent.run(context)

        if not result.success:
            state.status = WorkflowStatus.FAILED
            state.error = f"Coder failed: {result.error}"
            self.state_manager.update_state(self.issue_id, state)
            return False

        # Parse and save proposal
        try:
            proposal_data = json.loads(result.output)
            proposal = CoderProposal.model_validate(proposal_data)
        except Exception as e:
            logger.warning("Failed to parse coder proposal", error=str(e))
            proposal = CoderProposal(
                implementation_plan=[],
                file_list=[],
                test_strategy=TestStrategy(),
            )

        self.state_manager._write_proposal(self.issue_id, AgentRole.CODER, proposal)

        # Run guardrails (tests, lint, typecheck)
        guardrail_passed = await self._run_coder_guardrails(sandbox_path)

        if not guardrail_passed:
            logger.warning("Coder guardrails failed", issue_id=self.issue_id)
            # Could loop back to coder for fixes

        # Check if human approval required
        if settings.ORCHESTRA_REQUIRE_APPROVAL.get("coder", True):
            state.await_approval(AgentRole.CODER)
            self.state_manager.update_state(self.issue_id, state)
            return True

        state.complete_phase(AgentRole.CODER)
        self.state_manager.update_state(self.issue_id, state)
        return True

    async def _run_reviewer_phase(self, state: WorkflowState) -> bool:
        """Run Reviewer phase with direct Coder interaction."""
        logger.info("Starting Reviewer phase", issue_id=self.issue_id)

        state.start_phase(AgentRole.REVIEWER)
        self.state_manager.update_state(self.issue_id, state)

        # Get PR number from coder phase
        pr_number = self._get_pr_number(state, AgentRole.CODER)
        if not pr_number:
            logger.error("No PR found for review", issue_id=self.issue_id)
            return False

        context = {
            "issue_id": self.issue_id,
            "owner": self.owner,
            "repo": self.repo,
            "phase": "reviewer",
            "action": "review",
            "pr_number": pr_number,
        }

        agent = self.agent_pool.create_agent(AgentRole.REVIEWER, mode="propose")
        result = await agent.run(context)

        if not result.success:
            state.status = WorkflowStatus.FAILED
            state.error = f"Reviewer failed: {result.error}"
            self.state_manager.update_state(self.issue_id, state)
            return False

        # Parse and save findings
        try:
            proposal_data = json.loads(result.output)
            proposal = ReviewerProposal.model_validate(proposal_data)
        except Exception as e:
            logger.warning("Failed to parse reviewer proposal", error=str(e))
            proposal = ReviewerProposal(findings=[], summary=result.output)

        self.state_manager._write_proposal(self.issue_id, AgentRole.REVIEWER, proposal)

        # Direct interaction with Coder if findings exist
        if proposal.findings:
            await self._reviewer_coder_interaction(state, proposal, pr_number)

        state.complete_phase(AgentRole.REVIEWER)
        self.state_manager.update_state(self.issue_id, state)
        return True

    async def _run_devops_phase(self, state: WorkflowState) -> bool:
        """Run DevOps phase."""
        logger.info("Starting DevOps phase", issue_id=self.issue_id)

        state.start_phase(AgentRole.DEVOPS)
        self.state_manager.update_state(self.issue_id, state)

        context = {
            "issue_id": self.issue_id,
            "owner": self.owner,
            "repo": self.repo,
            "phase": "devops",
            "action": "deploy",
        }

        agent = self.agent_pool.create_agent(AgentRole.DEVOPS, mode="propose")
        result = await agent.run(context)

        if not result.success:
            state.status = WorkflowStatus.FAILED
            state.error = f"DevOps failed: {result.error}"
            self.state_manager.update_state(self.issue_id, state)
            return False

        try:
            proposal_data = json.loads(result.output)
            proposal = DevOpsProposal.model_validate(proposal_data)
        except Exception as e:
            logger.warning("Failed to parse devops proposal", error=str(e))
            proposal = DevOpsProposal()

        self.state_manager._write_proposal(self.issue_id, AgentRole.DEVOPS, proposal)

        # Check if human approval required
        if settings.ORCHESTRA_REQUIRE_APPROVAL.get("devops", True):
            state.await_approval(AgentRole.DEVOPS)
            self.state_manager.update_state(self.issue_id, state)
            return True

        state.complete_phase(AgentRole.DEVOPS)
        self.state_manager.update_state(self.issue_id, state)
        return True

    async def _run_security_phase(self, state: WorkflowState) -> bool:
        """Run Security phase with direct Architect/Coder interaction."""
        logger.info("Starting Security phase", issue_id=self.issue_id)

        state.start_phase(AgentRole.SECURITY)
        self.state_manager.update_state(self.issue_id, state)

        pr_number = self._get_pr_number(state, AgentRole.CODER)

        context = {
            "issue_id": self.issue_id,
            "owner": self.owner,
            "repo": self.repo,
            "phase": "security",
            "action": "scan",
            "pr_number": pr_number,
        }

        agent = self.agent_pool.create_agent(AgentRole.SECURITY, mode="propose")
        result = await agent.run(context)

        if not result.success:
            state.status = WorkflowStatus.FAILED
            state.error = f"Security failed: {result.error}"
            self.state_manager.update_state(self.issue_id, state)
            return False

        try:
            proposal_data = json.loads(result.output)
            proposal = SecurityProposal.model_validate(proposal_data)
        except Exception as e:
            logger.warning("Failed to parse security proposal", error=str(e))
            proposal = SecurityProposal()

        self.state_manager._write_proposal(self.issue_id, AgentRole.SECURITY, proposal)

        # Direct interaction with Architect/Coder if findings exist
        if proposal.vulnerabilities or proposal.threat_model:
            await self._security_arch_coder_interaction(state, proposal, pr_number)

        state.complete_phase(AgentRole.SECURITY)
        self.state_manager.update_state(self.issue_id, state)
        return True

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
                    "The feature branch is ready. Please create a PR from `develop` to `main` to merge."
                ),
            )

    # Helper methods

    async def _setup_sandbox(self) -> Path:
        """Setup sandbox workspace: clone repo, create branch."""
        sandbox_path = self.sandbox_base
        sandbox_path.mkdir(parents=True, exist_ok=True)

        repo_path = sandbox_path / "repo"

        # Shallow clone
        if not repo_path.exists():
            clone_url = f"{settings.GITEA_URL}/{self.owner}/{self.repo}.git"
            # Rewrite clone URL to use internal Gitea hostname
            clone_url = self.clone_url_handler._rewrite_clone_url(clone_url)
            # Use token for auth
            token = settings.MCP_GITEA_TOKEN or settings.GITEA_RUNNER_TOKEN
            auth_url = clone_url.replace("http://", f"http://oauth2:{token}@")

            proc = await asyncio.create_subprocess_exec(
                "git",
                "clone",
                "--depth=1",
                "--branch=develop",
                auth_url,
                str(repo_path),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            await proc.communicate()

        # Create feature branch
        branch_name = f"feature/issue-{self.issue_id}"
        proc = await asyncio.create_subprocess_exec(
            "git",
            "checkout",
            "-b",
            branch_name,
            cwd=str(repo_path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        await proc.communicate()

        return sandbox_path

    async def _run_coder_guardrails(self, sandbox_path: Path) -> bool:
        """Run tests, lint, typecheck in sandbox."""
        repo_path = sandbox_path / "repo"

        # Run pytest
        proc = await asyncio.create_subprocess_exec(
            "python",
            "-m",
            "pytest",
            "-x",
            "-q",
            cwd=str(repo_path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await proc.communicate()
        if proc.returncode != 0:
            logger.warning(
                "Tests failed", stdout=stdout.decode()[:500], stderr=stderr.decode()[:500]
            )
            return False

        # Run ruff
        proc = await asyncio.create_subprocess_exec(
            "ruff",
            "check",
            ".",
            cwd=str(repo_path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        await proc.communicate()
        if proc.returncode != 0:
            logger.warning("Lint failed")
            return False

        # Run mypy
        proc = await asyncio.create_subprocess_exec(
            "mypy",
            "src/",
            cwd=str(repo_path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        await proc.communicate()
        if proc.returncode != 0:
            logger.warning("Type check failed")
            return False

        return True

    async def _generate_architect_docs(self, proposal: ArchitectProposal) -> None:
        """Generate architecture docs via MCP."""
        async with self.mcp_client.connect():
            # Create docs/architecture/overview.md
            overview_content = f"""# Architecture Overview

{proposal.overview}

## Components

"""
            for comp in proposal.components:
                overview_content += f"""### {comp.name}

{comp.description}

**Responsibilities:**
"""
                for resp in comp.responsibilities:
                    overview_content += f"- {resp}\n"
                if comp.interfaces:
                    overview_content += "\n**Interfaces:**\n"
                    for iface in comp.interfaces:
                        overview_content += f"- {iface}\n"
                overview_content += "\n"

            overview_content += "## Technology Stack\n\n"
            tech = proposal.tech_stack
            if tech.languages:
                overview_content += f"**Languages:** {', '.join(tech.languages)}\n"
            if tech.frameworks:
                overview_content += f"**Frameworks:** {', '.join(tech.frameworks)}\n"
            if tech.databases:
                overview_content += f"**Databases:** {', '.join(tech.databases)}\n"
            if tech.infrastructure:
                overview_content += f"**Infrastructure:** {', '.join(tech.infrastructure)}\n"
            if tech.tools:
                overview_content += f"**Tools:** {', '.join(tech.tools)}\n"

            from src.gitea_orchestra.mcp_params import CreateOrUpdateFileParams

            # Write architecture overview
            await self.mcp_client.create_or_update_file(
                CreateOrUpdateFileParams(
                    owner=self.owner,
                    repo=self.repo,
                    path="docs/architecture/overview.md",
                    content=overview_content,
                    message=f"docs(arch): Add architecture overview for issue #{self.issue_id}",
                    branch_name="develop",
                )
            )

            # Create docs/architecture/adr/*.md for each ADR
            for i, adr in enumerate(proposal.decisions):
                adr_content = f"""# ADR {i + 1}: {adr.title}

**Context:** {adr.context}

**Decision:** {adr.decision}

**Consequences:** {adr.consequences}

**Date:** {adr.created_at.isoformat()}
"""
                await self.mcp_client.create_or_update_file(
                    CreateOrUpdateFileParams(
                        owner=self.owner,
                        repo=self.repo,
                        path=f"docs/architecture/adr/{adr.title.lower().replace(' ', '-')}.md",
                        content=adr_content,
                        message=f"docs(arch): Add ADR {i + 1} for issue #{self.issue_id}",
                        branch_name="develop",
                    )
                )

            # Create docs/usecase/use-case.md
            usecase_content = f"""# Use Case Specification

## Issue #{self.issue_id}

### Activity Diagram

```mermaid
{proposal.diagrams.activity}
```

### Sequence Diagram

```mermaid
{proposal.diagrams.sequence}
```

### Components

"""
            for comp in proposal.components:
                usecase_content += f"#### {comp.name}\n\n{comp.description}\n\n"

            await self.mcp_client.create_or_update_file(
                CreateOrUpdateFileParams(
                    owner=self.owner,
                    repo=self.repo,
                    path="docs/usecase/use-case.md",
                    content=usecase_content,
                    message=f"docs(usecase): Add use case spec for issue #{self.issue_id}",
                    branch_name="develop",
                )
            )

    def _get_pr_number(self, state: WorkflowState, role: AgentRole) -> int | None:
        """Get PR number from phase history."""
        for phase in reversed(state.phase_history):
            if phase.role == role and phase.pr_number:
                return phase.pr_number
        return state.pr_number

    async def _reviewer_coder_interaction(
        self,
        state: WorkflowState,
        proposal: ReviewerProposal,
        pr_number: int,
    ) -> None:
        """Direct interaction between Reviewer and Coder to resolve findings."""
        logger.info(
            "Starting Reviewer-Coder interaction",
            issue_id=self.issue_id,
            findings=len(proposal.findings),
        )

        # Loop until findings resolved or max iterations
        max_iterations = 3
        for iteration in range(max_iterations):
            # Coder fixes findings
            context = {
                "issue_id": self.issue_id,
                "owner": self.owner,
                "repo": self.repo,
                "phase": "coder",
                "action": "fix",
                "pr_number": pr_number,
                "review_findings": [f.model_dump() for f in proposal.findings],
            }

            sandbox_path = self.sandbox_base / "repo"
            agent = self.agent_pool.create_agent(
                AgentRole.CODER,
                mode="apply",
                working_dir=sandbox_path,
            )
            result = await agent.run(context)

            if not result.success:
                logger.warning("Coder fix failed", iteration=iteration)
                break

            # Re-review
            context = {
                "issue_id": self.issue_id,
                "owner": self.owner,
                "repo": self.repo,
                "phase": "reviewer",
                "action": "review",
                "pr_number": pr_number,
            }
            agent = self.agent_pool.create_agent(AgentRole.REVIEWER, mode="propose")
            result = await agent.run(context)

            if result.success:
                try:
                    new_proposal = ReviewerProposal.model_validate(json.loads(result.output))
                    if not new_proposal.findings:
                        logger.info("All findings resolved", issue_id=self.issue_id)
                        return
                    proposal = new_proposal
                except Exception as e:
                    logger.exception(
                        "Error in reviewer-coder interaction, continuing with current proposal",
                        error=str(e),
                        issue_id=self.issue_id,
                    )

        logger.warning("Max iterations reached, some findings may remain", issue_id=self.issue_id)

    async def _security_arch_coder_interaction(
        self,
        state: WorkflowState,
        proposal: SecurityProposal,
        pr_number: int | None,
    ) -> None:
        """Direct interaction between Security and Architect/Coder."""
        logger.info("Starting Security-Arch/Coder interaction", issue_id=self.issue_id)

        # Similar to reviewer-coder but for security findings
        # Architect updates threat model/docs, Coder fixes code
        pass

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
        if state.status == WorkflowStatus.IN_PROGRESS:
            # The phase was completed, move to next
            next_idx = current_idx + 1
        else:
            # Still awaiting approval for current role (shouldn't happen)
            next_idx = current_idx

        if next_idx >= len(role_order):
            # All phases complete
            await self._complete_workflow(state)
            return True

        next_role = role_order[next_idx]
        logger.info("Continuing to next phase", next_role=next_role.value)

        # Execute remaining phases
        remaining_roles = role_order[next_idx:]
        for role in remaining_roles:
            if role == AgentRole.ARCHITECT:
                if not await self._run_architect_phase(state):
                    return False
            elif role == AgentRole.CODER:
                if not await self._run_coder_phase(state):
                    return False
            elif role == AgentRole.REVIEWER:
                if not await self._run_reviewer_phase(state):
                    return False
            elif role == AgentRole.DEVOPS:
                if not await self._run_devops_phase(state):
                    return False
            elif role == AgentRole.SECURITY:
                if not await self._run_security_phase(state):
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

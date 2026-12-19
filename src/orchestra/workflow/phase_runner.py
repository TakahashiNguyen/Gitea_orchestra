"""Phase Runner for Orchestra.

Handles execution of individual workflow phases.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from src.config import settings
from src.gitea_orchestra.mcp_params import CreateOrUpdateFileParams
from src.observability.logging import LoggingConfig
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

if TYPE_CHECKING:
    from src.orchestra.workflow.config import _PhaseRunnerConfig

logger = LoggingConfig.get_logger(__name__)


class PhaseRunner:
    """Runs individual workflow phases."""

    def __init__(self, config: _PhaseRunnerConfig) -> None:
        """Initialize phase runner.

        Args:
            config: _PhaseRunnerConfig containing all dependencies.
        """
        self.issue_id = config.issue_id
        self.owner = config.owner
        self.repo = config.repo
        self.state_manager = config.state_manager
        self.mcp_client = config.mcp_client
        self.agent_pool = config.agent_pool
        self.sandbox_manager = config.sandbox_manager

    async def run_architect(self, state: WorkflowState) -> bool:
        """Run Architect phase: analyze issue and produce architecture proposal."""
        state.start_phase(AgentRole.ARCHITECT)
        self.state_manager.update_state(self.issue_id, state)

        context = {
            "issue_id": self.issue_id,
            "owner": self.owner,
            "repo": self.repo,
            "phase": "architect",
            "action": "analyze",
        }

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
            proposal = ArchitectProposal(
                overview=result.output[:5000],
                decisions=[],
                components=[],
                tech_stack=TechStack(),
                diagrams=Diagrams(),
            )

        self.state_manager._write_proposal(self.issue_id, AgentRole.ARCHITECT, proposal)
        await self._generate_architect_docs(proposal)

        # Check if human approval required
        if settings.ORCHESTRA_REQUIRE_APPROVAL.get("architect", True):
            state.await_approval(AgentRole.ARCHITECT)
            self.state_manager.update_state(self.issue_id, state)
            logger.info("Architect phase awaiting human approval", issue_id=self.issue_id)
            return True

        state.complete_phase(AgentRole.ARCHITECT)
        self.state_manager.update_state(self.issue_id, state)
        return True

    async def run_coder(self, state: WorkflowState) -> bool:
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
        sandbox_path = await self.sandbox_manager.setup()

        context = {
            "issue_id": self.issue_id,
            "owner": self.owner,
            "repo": self.repo,
            "phase": "coder",
            "action": "implement",
            "architect_proposal": arch_proposal_data,
            "sandbox_path": str(sandbox_path),
        }

        agent = self.agent_pool.create_agent(
            AgentRole.CODER,
            mode="apply",
            working_dir=self.sandbox_manager.repo_path,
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
        guardrail_passed = await self.sandbox_manager.run_guardrails()

        if not guardrail_passed:
            logger.warning("Coder guardrails failed", issue_id=self.issue_id)

        # Check if human approval required
        if settings.ORCHESTRA_REQUIRE_APPROVAL.get("coder", True):
            state.await_approval(AgentRole.CODER)
            self.state_manager.update_state(self.issue_id, state)
            return True

        state.complete_phase(AgentRole.CODER)
        self.state_manager.update_state(self.issue_id, state)
        return True

    async def run_reviewer(self, state: WorkflowState) -> bool:
        """Run Reviewer phase with direct Coder interaction."""
        logger.info("Starting Reviewer phase", issue_id=self.issue_id)

        state.start_phase(AgentRole.REVIEWER)
        self.state_manager.update_state(self.issue_id, state)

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

    async def run_devops(self, state: WorkflowState) -> bool:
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

        if settings.ORCHESTRA_REQUIRE_APPROVAL.get("devops", True):
            state.await_approval(AgentRole.DEVOPS)
            self.state_manager.update_state(self.issue_id, state)
            return True

        state.complete_phase(AgentRole.DEVOPS)
        self.state_manager.update_state(self.issue_id, state)
        return True

    async def run_security(self, state: WorkflowState) -> bool:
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

        if proposal.vulnerabilities or proposal.threat_model:
            await self._security_arch_coder_interaction(state, proposal, pr_number)

        state.complete_phase(AgentRole.SECURITY)
        self.state_manager.update_state(self.issue_id, state)
        return True

    async def _generate_architect_docs(self, proposal: ArchitectProposal) -> None:
        """Generate architecture docs via MCP."""
        async with self.mcp_client.connect():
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
        _state: WorkflowState,
        proposal: ReviewerProposal,
        pr_number: int,
    ) -> None:
        """Direct interaction between Reviewer and Coder to resolve findings."""
        logger.info(
            "Starting Reviewer-Coder interaction",
            issue_id=self.issue_id,
            findings=len(proposal.findings),
        )

        max_iterations = 3
        for iteration in range(max_iterations):
            context = {
                "issue_id": self.issue_id,
                "owner": self.owner,
                "repo": self.repo,
                "phase": "coder",
                "action": "fix",
                "pr_number": pr_number,
                "review_findings": [f.model_dump() for f in proposal.findings],
            }

            agent = self.agent_pool.create_agent(
                AgentRole.CODER,
                mode="apply",
                working_dir=self.sandbox_manager.repo_path,
            )
            result = await agent.run(context)

            if not result.success:
                logger.warning("Coder fix failed", iteration=iteration)
                break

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
        _state: WorkflowState,
        _proposal: SecurityProposal,
        _pr_number: int | None,
    ) -> None:
        """Direct interaction between Security and Architect/Coder."""
        logger.info("Starting Security-Arch/Coder interaction", issue_id=self.issue_id)

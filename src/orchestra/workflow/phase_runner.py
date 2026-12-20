"""Phase Runner for Orchestra.

Handles execution of individual workflow phases.
"""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING, Any

from src.config import settings
from src.gitea_orchestra.mcp_params import MCPParams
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

CreateOrUpdateFileParams = MCPParams.CreateOrUpdateFileParams

if TYPE_CHECKING:
    from src.orchestra.workflow.config import _PhaseRunnerConfig

logger = LoggingConfig.get_logger(__name__)


class PhaseRunner:
    """Runs individual workflow phases."""

    @staticmethod
    def _extract_json_from_markdown(output: str) -> str:
        """Extract JSON from markdown code blocks in LLM output."""
        match = re.search(r"```(?:json)?\s*\n(.*?)\n```", output, re.DOTALL)
        if match:
            return match.group(1).strip()
        match = re.search(r"\{.*\}", output, re.DOTALL)
        if match:
            return match.group(0).strip()
        return output.strip()

    def __init__(self, config: _PhaseRunnerConfig) -> None:
        """Initialize the phase runner with dependencies.

        Args:
            config: _PhaseRunnerConfig containing all dependencies.
        """
        self.issue_id = config.issue_id
        self.owner = config.owner
        self.repo = config.repo
        self.state_manager = config.state_manager
        self.mcp_client = config.mcp_client
        self.agent_pool = config.agent_pool
        self.gitea_workspace = config.gitea_workspace

    def _save_state(self, state: WorkflowState) -> None:
        """Persist the current workflow state."""
        self.state_manager.update_state(self.owner, self.repo, self.issue_id, state)

    def _write_proposal(
        self,
        role: AgentRole,
        proposal: ArchitectProposal
        | CoderProposal
        | ReviewerProposal
        | DevOpsProposal
        | SecurityProposal,
    ) -> None:
        """Write a phase proposal to persistent storage."""
        self.state_manager._write_proposal(self.owner, self.repo, self.issue_id, role, proposal)

    async def run_architect(self, state: WorkflowState) -> bool:
        """Run Architect phase: analyze issue and produce architecture proposal."""
        state.start_phase(AgentRole.ARCHITECT)
        self._save_state(state)

        # Ensure the feature branch exists before writing architecture docs.
        await self.gitea_workspace.setup()

        context = {
            "issue_id": self.issue_id,
            "owner": self.owner,
            "repo": self.repo,
            "phase": "architect",
            "action": "analyze",
            "feature_branch": self.gitea_workspace.feature_branch,
        }

        agent = self.agent_pool.create_agent(AgentRole.ARCHITECT, mode="propose")
        result = await agent.run(context)

        if not result.success:
            state.status = WorkflowStatus.FAILED
            state.error = f"Architect failed: {result.error}"
            self._save_state(state)
            return False

        try:
            proposal_data = json.loads(self._extract_json_from_markdown(result.output))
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

        self._write_proposal(AgentRole.ARCHITECT, proposal)
        await self._generate_architect_docs(proposal)

        if settings.ORCHESTRA_REQUIRE_APPROVAL.get("architect", True):
            state.await_approval(AgentRole.ARCHITECT)
            self._save_state(state)
            logger.info("Architect phase awaiting human approval", issue_id=self.issue_id)
            return True

        state.complete_phase(AgentRole.ARCHITECT)
        self._save_state(state)
        return True

    async def run_coder(self, state: WorkflowState) -> bool:
        """Run Coder phase: implement changes on the feature branch and create a PR."""
        logger.info("Starting Coder phase", issue_id=self.issue_id)

        state.start_phase(AgentRole.CODER)
        self._save_state(state)

        arch_proposal_data = self.state_manager.read_proposal(
            self.owner, self.repo, self.issue_id, AgentRole.ARCHITECT
        )
        if not arch_proposal_data:
            logger.error("No architect proposal found", issue_id=self.issue_id)
            return False

        context: dict[str, Any] = {
            "issue_id": self.issue_id,
            "owner": self.owner,
            "repo": self.repo,
            "phase": "coder",
            "action": "implement",
            "architect_proposal": arch_proposal_data,
            "feature_branch": self.gitea_workspace.feature_branch,
        }

        agent = self.agent_pool.create_agent(AgentRole.CODER, mode="apply")
        result = await agent.run(context)

        if not result.success:
            state.status = WorkflowStatus.FAILED
            state.error = f"Coder failed: {result.error}"
            self._save_state(state)
            return False

        try:
            proposal_data = json.loads(self._extract_json_from_markdown(result.output))
            proposal = CoderProposal.model_validate(proposal_data)
        except Exception as e:
            logger.warning("Failed to parse coder proposal", error=str(e))
            proposal = CoderProposal(
                implementation_plan=[],
                file_list=[],
                test_strategy=TestStrategy(),
            )

        self._write_proposal(AgentRole.CODER, proposal)

        # Create PR from the feature branch to the default branch via MCP.
        pr_number: int | None = None
        base_branch = await self.gitea_workspace._default_branch()
        pr_number = await self.gitea_workspace.create_pull_request(
            title=f"feat: implement issue #{self.issue_id}",
            body=(
                f"Implements issue #{self.issue_id} from Coder phase.\n\n"
                f"Feature branch: `{self.gitea_workspace.feature_branch}`\n"
                f"Target: `{base_branch}`"
            ),
        )
        if pr_number:
            state.complete_phase(AgentRole.CODER, pr_number=pr_number)
        else:
            state.complete_phase(AgentRole.CODER)
        self._save_state(state)

        guardrail_passed = await self.gitea_workspace.run_guardrails()
        if not guardrail_passed:
            logger.warning("Coder guardrails failed", issue_id=self.issue_id)

        if settings.ORCHESTRA_REQUIRE_APPROVAL.get("coder", True):
            state.await_approval(AgentRole.CODER)
            self._save_state(state)
            return True

        state.complete_phase(AgentRole.CODER)
        self._save_state(state)
        return True

    async def run_reviewer(self, state: WorkflowState) -> bool:
        """Run Reviewer phase: review the PR and resolve findings."""
        logger.info("Starting Reviewer phase", issue_id=self.issue_id)

        state.start_phase(AgentRole.REVIEWER)
        self._save_state(state)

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
            "feature_branch": self.gitea_workspace.feature_branch,
        }

        agent = self.agent_pool.create_agent(AgentRole.REVIEWER, mode="propose")
        result = await agent.run(context)

        if not result.success:
            state.status = WorkflowStatus.FAILED
            state.error = f"Reviewer failed: {result.error}"
            self._save_state(state)
            return False

        try:
            proposal_data = json.loads(self._extract_json_from_markdown(result.output))
            proposal = ReviewerProposal.model_validate(proposal_data)
        except Exception as e:
            logger.warning("Failed to parse reviewer proposal", error=str(e))
            proposal = ReviewerProposal(findings=[], summary=result.output)

        self._write_proposal(AgentRole.REVIEWER, proposal)

        if proposal.findings:
            await self._reviewer_coder_interaction(proposal, pr_number)

        state.complete_phase(AgentRole.REVIEWER)
        self._save_state(state)
        return True

    async def run_devops(self, state: WorkflowState) -> bool:
        """Run DevOps phase: analyze deployment requirements."""
        logger.info("Starting DevOps phase", issue_id=self.issue_id)

        state.start_phase(AgentRole.DEVOPS)
        self._save_state(state)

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
            self._save_state(state)
            return False

        try:
            proposal_data = json.loads(self._extract_json_from_markdown(result.output))
            proposal = DevOpsProposal.model_validate(proposal_data)
        except Exception as e:
            logger.warning("Failed to parse devops proposal", error=str(e))
            proposal = DevOpsProposal()

        self._write_proposal(AgentRole.DEVOPS, proposal)

        if settings.ORCHESTRA_REQUIRE_APPROVAL.get("devops", True):
            state.await_approval(AgentRole.DEVOPS)
            self._save_state(state)
            return True

        state.complete_phase(AgentRole.DEVOPS)
        self._save_state(state)
        return True

    async def run_security(self, state: WorkflowState) -> bool:
        """Run Security phase: audit code and dependencies."""
        logger.info("Starting Security phase", issue_id=self.issue_id)

        state.start_phase(AgentRole.SECURITY)
        self._save_state(state)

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
            self._save_state(state)
            return False

        try:
            proposal_data = json.loads(self._extract_json_from_markdown(result.output))
            proposal = SecurityProposal.model_validate(proposal_data)
        except Exception as e:
            logger.warning("Failed to parse security proposal", error=str(e))
            proposal = SecurityProposal()

        self._write_proposal(AgentRole.SECURITY, proposal)

        if proposal.vulnerabilities or proposal.threat_model:
            await self._security_arch_coder_interaction(proposal, pr_number)

        state.complete_phase(AgentRole.SECURITY)
        self._save_state(state)
        return True

    async def _generate_architect_docs(self, proposal: ArchitectProposal) -> None:
        """Write architecture docs to the feature branch via MCP."""
        await self.mcp_client.create_or_update_file(
            CreateOrUpdateFileParams(
                owner=self.owner,
                repo=self.repo,
                path="docs/architecture/overview.md",
                content=self._architect_overview(proposal),
                message=f"docs(arch): Add architecture overview for issue #{self.issue_id}",
                branch_name=self.gitea_workspace.feature_branch,
            )
        )
        for i, adr in enumerate(proposal.decisions):
            await self.mcp_client.create_or_update_file(
                CreateOrUpdateFileParams(
                    owner=self.owner,
                    repo=self.repo,
                    path=f"docs/architecture/adr/{adr.title.lower().replace(' ', '-')}.md",
                    content=(
                        f"# ADR {i + 1}: {adr.title}\n\n"
                        f"**Context:** {adr.context}\n\n"
                        f"**Decision:** {adr.decision}\n\n"
                        f"**Consequences:** {adr.consequences}\n\n"
                        f"**Date:** {adr.created_at.isoformat()}\n"
                    ),
                    message=f"docs(arch): Add ADR {i + 1} for issue #{self.issue_id}",
                    branch_name=self.gitea_workspace.feature_branch,
                )
            )
        await self.mcp_client.create_or_update_file(
            CreateOrUpdateFileParams(
                owner=self.owner,
                repo=self.repo,
                path="docs/usecase/use-case.md",
                content=self._usecase_spec(self.issue_id, proposal),
                message=f"docs(usecase): Add use case spec for issue #{self.issue_id}",
                branch_name=self.gitea_workspace.feature_branch,
            )
        )

    @staticmethod
    def _architect_overview(proposal: ArchitectProposal) -> str:
        lines = [f"# Architecture Overview\n\n{proposal.overview}\n\n## Components\n"]
        for comp in proposal.components:
            lines.append(f"### {comp.name}\n{comp.description}\n**Responsibilities:**\n")
            for resp in comp.responsibilities:
                lines.append(f"- {resp}")
            if comp.interfaces:
                lines.append("\n**Interfaces:**")
                for iface in comp.interfaces:
                    lines.append(f"- {iface}")
            lines.append("")
        tech = proposal.tech_stack
        lines.append("\n## Technology Stack\n")
        if tech.languages:
            lines.append(f"**Languages:** {', '.join(tech.languages)}")
        if tech.frameworks:
            lines.append(f"**Frameworks:** {', '.join(tech.frameworks)}")
        if tech.databases:
            lines.append(f"**Databases:** {', '.join(tech.databases)}")
        if tech.infrastructure:
            lines.append(f"**Infrastructure:** {', '.join(tech.infrastructure)}")
        if tech.tools:
            lines.append(f"**Tools:** {', '.join(tech.tools)}")
        return "\n".join(lines)

    @staticmethod
    def _usecase_spec(issue_id: int, proposal: ArchitectProposal) -> str:
        lines = [
            f"# Use Case Specification\n\n## Issue #{issue_id}",
            "\n### Activity Diagram\n\n```mermaid\n",
            proposal.diagrams.activity,
            "\n```\n\n### Sequence Diagram\n\n```mermaid\n",
            proposal.diagrams.sequence,
            "\n```\n\n### Components\n",
        ]
        for comp in proposal.components:
            lines.append(f"\n#### {comp.name}\n\n{comp.description}\n")
        return "".join(lines)

    def _get_pr_number(self, state: WorkflowState, role: AgentRole) -> int | None:
        for phase in reversed(state.phase_history):
            if phase.role == role and phase.pr_number:
                return phase.pr_number
        return state.pr_number

    async def _reviewer_coder_interaction(
        self,
        proposal: ReviewerProposal,
        pr_number: int,
    ) -> None:
        logger.info(
            "Starting Reviewer-Coder interaction",
            issue_id=self.issue_id,
            findings=len(proposal.findings),
        )

        for _iteration in range(3):
            context = {
                "issue_id": self.issue_id,
                "owner": self.owner,
                "repo": self.repo,
                "phase": "coder",
                "action": "fix",
                "pr_number": pr_number,
                "feature_branch": self.gitea_workspace.feature_branch,
                "review_findings": [f.model_dump() for f in proposal.findings],
            }
            agent = self.agent_pool.create_agent(
                AgentRole.CODER,
                mode="apply",
            )
            result = await agent.run(context)
            if not result.success:
                logger.warning("Coder fix failed", iteration=_iteration)
                break

            context = {
                "issue_id": self.issue_id,
                "owner": self.owner,
                "repo": self.repo,
                "phase": "reviewer",
                "action": "review",
                "pr_number": pr_number,
                "feature_branch": self.gitea_workspace.feature_branch,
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
                        "Error in reviewer-coder interaction",
                        error=str(e),
                        issue_id=self.issue_id,
                    )

        logger.warning("Max iterations reached, some findings may remain", issue_id=self.issue_id)

    async def _security_arch_coder_interaction(
        self,
        _proposal: SecurityProposal,
        _pr_number: int | None,
    ) -> None:
        logger.info("Starting Security-Arch/Coder interaction", issue_id=self.issue_id)

"""Hybrid execution layer for Orchestra.

Runs agent sessions through the Claude Code SDK *outside* the gVisor sandbox
(secrets never enter the sandbox), with role x mode MCP tool filtering
enforced by MCPToolGuard in a PreToolUse hook. Quality-gate runs and
token-bearing git pushes also happen on the runner side.
"""

from __future__ import annotations

import asyncio
import json
import re
from typing import TYPE_CHECKING, Any, TypeVar, cast

from pydantic import BaseModel, ValidationError

from src.config import settings
from src.gitea_orchestra.mcp_client import GiteaMCPClient
from src.observability.logging import LoggingConfig
from src.orchestra.agents.agent_execution_result import AgentExecutionResult
from src.orchestra.constants import CLAUDE_PROMPTS_PATH, FEEDBACK_TARGETS, MAX_FEEDBACK_LOOPS
from src.orchestra.mcp_guard import MCPToolGuard
from src.orchestra.models.claude_code import ClaudeSDKError, ClaudeSDKOptions, run_claude_sdk
from src.orchestra.sandbox.clone_url_handler import CloneURLHandler
from src.orchestra.sandbox.executor import SandboxExecutor
from src.orchestra.state.new_models.workflow_state import (
    AgentRole,
    ArchitectProposal,
    CoderProposal,
    DevOpsProposal,
    ProposalType,
    ReviewerProposal,
    SecurityProposal,
)

if TYPE_CHECKING:
    from pathlib import Path

    from src.orchestra.state.execution_result import ExecutionResult
    from src.orchestra.state.orchestra_state import OrchestraState
    from src.orchestra.state.solution_proposal import SolutionProposal

logger = LoggingConfig.get_logger(__name__)

_TModel = TypeVar("_TModel", bound=BaseModel)

# Fix-round action per feedback target (valid /orchestra actions from constants)
_FIX_ACTIONS: dict[AgentRole, str] = {
    AgentRole.ARCHITECT: "revise",
    AgentRole.CODER: "fix",
    AgentRole.DEVOPS: "config",
}
# MCP tool names arrive prefixed as mcp__<server>__<tool>
_MCP_PREFIX: str = "mcp__"


class HybridRunner:
    """Hybrid execution layer for the orchestra workflow.

    Agent sessions run via the Claude Code SDK outside the gVisor sandbox
    (the sandbox holds no tokens); MCP calls are guarded per role/mode by
    MCPToolGuard, and test/lint/typecheck gates plus git pushes run here.
    """

    def __init__(self, issue_id: int, owner: str, repo: str, username: str = "") -> None:
        """Initialize the runner.

        Args:
            issue_id: Gitea issue number the workflow acts on.
            owner: Repository owner.
            repo: Repository name.
            username: Gitea username to @-mention when pinging the user.
        """
        self.issue_id = issue_id
        self.owner = owner
        self.repo = repo
        self.username = username
        self.mcp_client = GiteaMCPClient()
        self.sandbox_executor = SandboxExecutor()

    async def run_role(
        self, role: AgentRole, mode: str, context: dict[str, Any], *, repo_dir: Path | None = None
    ) -> AgentExecutionResult:
        """Run one agent session via the Claude Code SDK (outside the sandbox).

        Args:
            role: Agent role to run.
            mode: MCP mode ("propose" or "apply").
            context: Phase context merged into the task prompt.
            repo_dir: Working directory for the session (sandbox repo).

        Returns:
            AgentExecutionResult with the session's final text.
        """
        options = ClaudeSDKOptions(
            model=settings.CLAUDE_MODEL,
            anthropic_base_url=settings.ANTHROPIC_BASE_URL,
            system_prompt=self._load_system_prompt(role),
            mcp_servers=self._gitea_mcp_config(),
            hooks=[self._guard_hook_spec(MCPToolGuard(role.value, mode))],
            cwd=str(repo_dir) if repo_dir else None,
        )
        task_prompt = self._build_task_prompt(role, mode, context)
        text_parts: list[str] = []
        try:
            async for message in run_claude_sdk(task_prompt, options=options):
                if message["type"] == "text":
                    text_parts.append(message["content"])
        except ClaudeSDKError as exc:
            logger.warning("Agent session failed", role=role.value, error=str(exc))
            return AgentExecutionResult(success=False, output="", error=str(exc))
        return AgentExecutionResult(success=True, output="\n".join(text_parts))

    def parse_proposal(self, role: AgentRole, raw: str, model: type[_TModel]) -> _TModel:
        """Validate raw agent output against a proposal schema.

        Args:
            role: Agent role that produced the output.
            raw: Final text output of the agent session.
            model: Pydantic proposal model to validate against.

        Returns:
            Validated proposal, or the role's default on parse/validation failure.
        """
        data = self._extract_json(raw)
        if data is None:
            logger.warning("Agent output is not JSON, using default proposal", role=role.value)
            return cast("_TModel", self._default_proposal(role, raw))
        try:
            return model.model_validate(data)
        except ValidationError as exc:
            logger.warning("Proposal failed validation", role=role.value, error=str(exc))
            return cast("_TModel", self._default_proposal(role, raw))

    async def run_reviewer_loop(self, pr_number: int, *, repo_dir: Path | None = None) -> bool:
        """Run the bounded Reviewer -> Coder feedback loop.

        Loops at most MAX_FEEDBACK_LOOPS times. Stops and pings the user on
        the issue when critical findings appear or the loop cap is reached.

        Args:
            pr_number: PR under review.
            repo_dir: Sandbox repo directory the coder works in.

        Returns:
            True when all findings are resolved, False otherwise.
        """
        proposal = await self._rereview(pr_number, repo_dir)
        if proposal is None:
            return False
        for _ in range(MAX_FEEDBACK_LOOPS):
            if not proposal.findings:
                return True
            if any(f.severity == "critical" for f in proposal.findings):
                await self._ping_user(
                    f"Critical review findings on PR #{pr_number}; automatic routing stopped."
                )
                return False
            fixed = await self._run_fix_round("reviewer", pr_number, proposal, repo_dir)
            gated = repo_dir is None or await self.run_quality_gates(repo_dir)
            if not fixed or not gated:
                await self._ping_user(
                    f"Fix round or quality gates failed on PR #{pr_number}; "
                    "automatic routing stopped."
                )
                return False
            proposal = await self._rereview(pr_number, repo_dir)
            if proposal is None:
                return False
        await self._ping_user(
            f"Reviewer loop capped at {MAX_FEEDBACK_LOOPS} iterations on PR #{pr_number}; "
            "remaining findings need human review."
        )
        return False

    async def run_security_loop(
        self, pr_number: int | None, *, repo_dir: Path | None = None
    ) -> bool:
        """Run the bounded Security -> Architect/Coder/DevOps feedback loop.

        Loops at most MAX_FEEDBACK_LOOPS times. Stops and pings the user on
        the issue when critical vulnerabilities appear or the loop cap is
        reached.

        Args:
            pr_number: PR under audit.
            repo_dir: Sandbox repo directory for fix rounds.

        Returns:
            True when no vulnerabilities/threats remain, False otherwise.
        """
        result = await self.run_role(
            AgentRole.SECURITY, "propose", {"pr_number": pr_number}, repo_dir=repo_dir
        )
        if not result.success:
            return False
        proposal = self.parse_proposal(AgentRole.SECURITY, result.output, SecurityProposal)
        for _ in range(MAX_FEEDBACK_LOOPS):
            if not proposal.vulnerabilities and not proposal.threat_model:
                return True
            if any(v.severity == "critical" for v in proposal.vulnerabilities):
                await self._ping_user(
                    f"Critical vulnerabilities on PR #{pr_number}; automatic routing stopped."
                )
                return False
            if not await self._run_fix_round("security", pr_number, proposal, repo_dir):
                return False
            result = await self.run_role(
                AgentRole.SECURITY, "propose", {"pr_number": pr_number}, repo_dir=repo_dir
            )
            if not result.success:
                return False
            proposal = self.parse_proposal(AgentRole.SECURITY, result.output, SecurityProposal)
        await self._ping_user(
            f"Security loop capped at {MAX_FEEDBACK_LOOPS} iterations on PR #{pr_number}; "
            "remaining findings need human review."
        )
        return False

    async def run_quality_gates(self, repo_dir: Path) -> bool:
        """Run test/lint/typecheck gates in the sandbox repo (runner side).

        Args:
            repo_dir: Sandbox repository directory.

        Returns:
            True when all gates pass.
        """
        gates: tuple[tuple[str, tuple[str, ...]], ...] = (
            ("pytest", ("python", "-m", "pytest", "-x", "-q")),
            ("ruff", ("ruff", "check", ".")),
            ("mypy", ("mypy", "src/")),
        )
        for name, command in gates:
            proc = await asyncio.create_subprocess_exec(
                *command, cwd=str(repo_dir), stdout=asyncio.subprocess.PIPE
            )
            await proc.communicate()
            if proc.returncode != 0:
                logger.warning(
                    "Quality gate failed", gate=name, returncode=proc.returncode, dir=str(repo_dir)
                )
                return False
        return True

    async def push_branch(self, repo_dir: Path, branch_name: str) -> bool:
        """Push a branch to Gitea with the runner token (outside the sandbox).

        Args:
            repo_dir: Sandbox repository directory to push from.
            branch_name: Local branch to push.

        Returns:
            True when the push succeeded.
        """
        token = settings.MCP_GITEA_TOKEN or settings.GITEA_RUNNER_TOKEN
        handler = CloneURLHandler(
            gitea_url=settings.GITEA_URL,
            gitea_root_url=settings.GITEA_ROOT_URL,
            gitea_runner_token=token,
        )
        clone_url = handler._rewrite_clone_url(f"{settings.GITEA_URL}/{self.owner}/{self.repo}.git")
        # Internal Gitea is http (same pattern as workflow_executor._setup_sandbox)
        auth_url = clone_url.replace("http://", f"http://oauth2:{token}@", 1)
        for args in (
            ("config", "user.name", "AI Orchestra"),
            ("config", "user.email", "ai-orchestra@local"),
            ("push", auth_url, branch_name),
        ):
            proc = await asyncio.create_subprocess_exec(
                "git", *args, cwd=str(repo_dir), stdout=asyncio.subprocess.PIPE
            )
            await proc.communicate()
            if proc.returncode != 0:
                logger.warning(
                    "Git operation failed",
                    op=args[0],
                    returncode=proc.returncode,
                    dir=str(repo_dir),
                )
                return False
        logger.info("Branch pushed", branch=branch_name, repo=f"{self.owner}/{self.repo}")
        return True

    async def run_sandbox_execution(
        self, proposal: SolutionProposal, state: OrchestraState, dry_run: bool = False
    ) -> ExecutionResult:
        """Run a full sandbox script (test/lint/typecheck) via SandboxExecutor.

        Args:
            proposal: Proposal to execute.
            state: Orchestra state with Gitea clone context.
            dry_run: Simulate without pushing.

        Returns:
            ExecutionResult from the sandbox run.
        """
        return await self.sandbox_executor.execute(proposal, state, dry_run=dry_run)

    async def _run_fix_round(
        self, source: str, pr_number: int | None, proposal: ProposalType, repo_dir: Path | None
    ) -> bool:
        """Run one fix round across the feedback targets of a source role.

        Args:
            source: "reviewer" or "security".
            pr_number: PR under repair.
            proposal: Findings proposal driving the fixes.
            repo_dir: Sandbox repo directory for fix sessions.

        Returns:
            True when every target fix session succeeded.
        """
        findings: list[dict[str, Any]]
        if isinstance(proposal, ReviewerProposal):
            findings = [f.model_dump() for f in proposal.findings]
        else:
            security = cast("SecurityProposal", proposal)
            findings = [v.model_dump() for v in security.vulnerabilities]
            findings += [t.model_dump() for t in security.threat_model]
        for target in FEEDBACK_TARGETS[source]:
            target_role = AgentRole(target)
            fix_result = await self.run_role(
                target_role,
                "apply",
                {"pr_number": pr_number, "action": _FIX_ACTIONS[target_role], "findings": findings},
                repo_dir=repo_dir,
            )
            if not fix_result.success:
                await self._ping_user(
                    f"Fix by {target} failed on PR #{pr_number}; automatic routing stopped."
                )
                return False
        return True

    async def _ping_user(self, message: str) -> None:
        """Post a ping comment on the issue, @-mentioning the user when known."""
        body = f"@{self.username} {message}" if self.username else message
        logger.info("Pinging user on issue", issue_id=self.issue_id, message=message)
        try:
            async with self.mcp_client.connect():
                await self.mcp_client.comment_issue(
                    owner=self.owner, repo=self.repo, number=self.issue_id, body=body
                )
        except Exception as exc:
            logger.exception("Failed to ping user on issue", issue_id=self.issue_id, error=str(exc))

    async def _rereview(self, pr_number: int, repo_dir: Path | None) -> ReviewerProposal | None:
        """Re-run the reviewer and parse its proposal.

        Args:
            pr_number: PR under review.
            repo_dir: Sandbox repo directory.

        Returns:
            Fresh ReviewerProposal, or None when the session failed.
        """
        result = await self.run_role(
            AgentRole.REVIEWER, "propose", {"pr_number": pr_number}, repo_dir=repo_dir
        )
        if not result.success:
            return None
        return self.parse_proposal(AgentRole.REVIEWER, result.output, ReviewerProposal)

    @staticmethod
    def _extract_json(text: str) -> dict[str, Any] | None:
        """Extract the first JSON object from agent output, tolerating fences.

        Args:
            text: Raw agent output.

        Returns:
            Parsed object, or None when no JSON object is present.
        """
        cleaned = re.sub(r"```[a-zA-Z0-9]*", "", text.strip())
        start = cleaned.find("{")
        if start < 0:
            return None
        try:
            obj, _ = json.JSONDecoder().raw_decode(cleaned[start:])
        except json.JSONDecodeError:
            return None
        return obj if isinstance(obj, dict) else None

    @staticmethod
    def _default_proposal(role: AgentRole, raw: str) -> ProposalType:
        """Role-appropriate default proposal when output fails validation.

        Args:
            role: Agent role that produced the output.
            raw: Raw output kept as summary for reviewer.

        Returns:
            Empty proposal model for the role.
        """
        if role is AgentRole.ARCHITECT:
            return ArchitectProposal(overview=raw[:500])
        if role is AgentRole.CODER:
            return CoderProposal()
        if role is AgentRole.REVIEWER:
            return ReviewerProposal(findings=[], summary=raw, approved=False)
        if role is AgentRole.DEVOPS:
            return DevOpsProposal()
        return SecurityProposal()

    @staticmethod
    def _guard_hook_spec(guard: MCPToolGuard) -> dict[str, Any]:
        """Build a PreToolUse hook matcher denying calls that fail MCPToolGuard.

        Built-in tools pass through; MCP tool names are reduced to their base
        name (mcp__gitea__list_issues -> list_issues) before the guard check.

        Args:
            guard: Role x mode guard to enforce.

        Returns:
            HookMatcher-spec dict for ClaudeAgentOptions.hooks.
        """

        async def hook(
            input_data: dict[str, Any], _tool_use_id: str | None, _context: object
        ) -> dict[str, Any]:
            tool_name = str(input_data.get("tool_name", ""))
            if not tool_name.startswith(_MCP_PREFIX):
                return {}
            base_name = tool_name.removeprefix(_MCP_PREFIX).partition("__")[2] or tool_name
            allowed, reason = guard.check(base_name, input_data.get("tool_input"))
            if allowed:
                return {}
            return {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "deny",
                    "permissionDecisionReason": reason,
                }
            }

        return {"matcher": None, "hooks": [hook]}

    def _load_system_prompt(self, role: AgentRole) -> str:
        """Load the role system prompt from .claude/prompts/<role>.md.

        Args:
            role: Agent role.

        Returns:
            Prompt text (or a minimal fallback when the file is missing).
        """
        prompt_path = CLAUDE_PROMPTS_PATH / f"{role.value}.md"
        if prompt_path.is_file():
            return prompt_path.read_text(encoding="utf-8")
        logger.warning(
            "Prompt file missing, using fallback", role=role.value, path=str(prompt_path)
        )
        return (
            f"You are the {role.value} agent for Gitea Orchestra. "
            "Return JSON matching your role's proposal schema."
        )

    def _build_task_prompt(self, role: AgentRole, mode: str, context: dict[str, Any]) -> str:
        """Build the task prompt for one agent session.

        Args:
            role: Agent role.
            mode: MCP mode ("propose" or "apply").
            context: Phase context.

        Returns:
            Prompt text for the CLI session.
        """
        payload = json.dumps(
            {
                "issue_id": self.issue_id,
                "owner": self.owner,
                "repo": self.repo,
                "phase": role.value,
                "mode": mode,
                **context,
            },
            indent=2,
            default=str,
        )
        return (
            f"Issue #{self.issue_id} in {self.owner}/{self.repo} - role {role.value} "
            f"(mode: {mode}).\nContext:\n{payload}\n"
            "Complete your role's work, then return a single JSON object matching your "
            "role's proposal schema - no prose, no markdown fences."
        )

    @staticmethod
    def _gitea_mcp_config() -> dict[str, Any]:
        """MCP server config for Gitea, reusing the shared config source.

        Returns:
            dict shaped for ClaudeAgentOptions.mcp_servers.
        """
        params = GiteaMCPClient._get_gitea_mcp_params()
        return {
            "gitea": {
                "type": "stdio",
                "command": params.command,
                "args": list(params.args or []),
                "env": dict(params.env or {}),
            }
        }

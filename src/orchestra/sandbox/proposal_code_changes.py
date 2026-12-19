"""Proposal Code Changes Handler.

Applies concrete code changes from proposal to the repository.
All classes use strict typing with full type annotations and Google-style docstrings.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from src.observability.logging import LoggingConfig

if TYPE_CHECKING:
    from src.orchestra.sandbox.agent_contributions import AgentContributionsHandler
    from src.orchestra.sandbox.path_validator import PathValidator
    from src.orchestra.state.solution_proposal import SolutionProposal

logger = LoggingConfig.get_logger(__name__)

# Required structural markers for different file types
_REQUIRED_MARKERS: dict[str, list[str]] = {
    ".py": ["def main"],
    ".js": ["function main"],
    ".ts": ["function main"],
}


class ProposalCodeChangesHandler:
    """Applies concrete code changes from proposal to the repository.

    Attributes:
        agent_contributions_handler: Handler for agent contributions.
        path_validator: Validator for safe file paths.
    """

    def __init__(
        self,
        agent_contributions_handler: AgentContributionsHandler,
        path_validator: PathValidator,
    ) -> None:
        """Initialize the proposal code changes handler.

        Args:
            agent_contributions_handler: Handler for agent contributions.
            path_validator: Validator for safe file paths.
        """
        self._agent_contributions_handler = agent_contributions_handler
        self._path_validator = path_validator

    async def apply_changes(
        self,
        repo_dir: Path,
        proposal: SolutionProposal,
    ) -> None:
        """Apply concrete code changes from proposal to the repository.

        This is called after the sandbox execution to apply the actual
        code changes that the agents proposed.

        Args:
            repo_dir: Repository directory path.
            proposal: Solution proposal with agent contributions and affected files.
        """
        # Use agent contributions if available (they contain the actual code)
        if proposal.agent_contributions:
            await self._agent_contributions_handler.apply_contributions(repo_dir, proposal)

        # Also apply changes based on affected_files and implementation_plan
        # This handles the case where agents don't provide full code snippets
        # or lack required structural markers
        if proposal.affected_files:
            for file_path in proposal.affected_files:
                try:
                    target_path = self._path_validator.resolve_safe_path(file_path)
                except ValueError as e:
                    logger.warning("Skipping unsafe affected file path", error=str(e))
                    continue

                # Apply fallback if file doesn't exist OR lacks required markers
                should_apply_fallback = False
                if not target_path.exists():
                    should_apply_fallback = True
                else:
                    # Check if existing file has required structural markers
                    try:
                        content = target_path.read_text()
                        normalized = "".join(content.split())
                        ext = Path(file_path).suffix.lower()
                        markers = _REQUIRED_MARKERS.get(ext, [])
                        missing = [m for m in markers if "".join(m.split()) not in normalized]
                        if missing:
                            should_apply_fallback = True
                    except Exception:
                        should_apply_fallback = True

                if should_apply_fallback:
                    target_path.parent.mkdir(parents=True, exist_ok=True)
                    content = self._agent_contributions_handler._generate_file_content(
                        file_path, proposal
                    )
                    target_path.write_text(content)
                    logger.info(f"Applied fallback for {file_path} (missing markers or not exist)")

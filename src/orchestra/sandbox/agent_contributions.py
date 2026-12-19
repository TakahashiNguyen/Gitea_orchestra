"""Agent Contributions Handler.

Parses and applies agent contributions as file changes to the repository.
All classes use strict typing with full type annotations and Google-style docstrings.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING

from src.observability.logging import LoggingConfig

if TYPE_CHECKING:
    from src.orchestra.sandbox.path_validator import PathValidator
    from src.orchestra.state.solution_proposal import SolutionProposal

logger = LoggingConfig.get_logger(__name__)

# Required structural markers for different file types
_REQUIRED_MARKERS: dict[str, list[str]] = {
    ".py": ["def main"],
    ".js": ["function main"],
    ".ts": ["function main"],
}

_CODE_BLOCK_PATTERN = re.compile(r"```(\w+):?([^\n]*)\n(.*?)\n```", re.DOTALL)
_FILE_PATTERN = re.compile(r"([a-zA-Z0-9_./-]+\.(py|js|ts|json|yaml|yml|md|txt|toml|ini|cfg))")


class AgentContributionsHandler:
    """Parses and applies agent contributions as file changes.

    Attributes:
        path_validator: Validator for safe file paths.
    """

    def __init__(self, path_validator: PathValidator) -> None:
        """Initialize the agent contributions handler.

        Args:
            path_validator: Validator for safe file paths.
        """
        self._path_validator = path_validator

    async def apply_contributions(
        self,
        repo_dir: Path,
        proposal: SolutionProposal,
    ) -> None:
        """Apply agent contributions as file changes to the repository.

        Args:
            repo_dir: Repository directory path.
            proposal: Solution proposal with agent contributions.
        """
        if not proposal.agent_contributions:
            logger.info("No agent contributions to apply")
            return

        # Track which files had contributions applied and whether they have required markers
        contributed_files: dict[str, bool] = {}

        for role, contribution in proposal.agent_contributions.items():
            if not contribution:
                continue

            await self._parse_and_apply_contribution(repo_dir, role.value, contribution, proposal)
            self._mark_contributed_files(contribution, contributed_files)

        if proposal.affected_files:
            for file_path in proposal.affected_files:
                await self._process_affected_file(file_path, contributed_files, proposal)

    def _mark_contributed_files(
        self,
        contribution: str,
        contributed_files: dict[str, bool],
    ) -> None:
        """Mark files found in contribution as potentially lacking markers.

        Args:
            contribution: Raw contribution text.
            contributed_files: Dict to update with file paths.
        """
        matches = _CODE_BLOCK_PATTERN.findall(contribution)
        for _lang, raw_file_path, _code in matches:
            clean_path = raw_file_path.strip()
            if clean_path:
                contributed_files[clean_path] = False

    async def _process_affected_file(
        self,
        file_path: str,
        contributed_files: dict[str, bool],
        proposal: SolutionProposal,
    ) -> None:
        """Process a single affected file, applying fallback if needed.

        Args:
            file_path: Path to the affected file.
            contributed_files: Dict tracking contributed files and marker status.
            proposal: Solution proposal.
        """
        try:
            target_path = self._path_validator.resolve_safe_path(file_path)
        except ValueError as e:
            logger.warning("Skipping unsafe affected file path", error=str(e))
            return

        ext = Path(file_path).suffix.lower()

        if file_path in contributed_files:
            has_markers = await self._check_file_markers(target_path, ext)
            contributed_files[file_path] = has_markers

        if not contributed_files.get(file_path, False):
            content = self._generate_file_content(file_path, proposal)
            target_path.write_text(content)
            logger.info(f"Applied fallback for {file_path} (markers missing or no contribution)")

    async def _check_file_markers(self, target_path: Path, ext: str) -> bool:
        """Check if file has required structural markers.

        Args:
            target_path: Path to the file.
            ext: File extension.

        Returns:
            True if all required markers present, False otherwise.
        """
        try:
            content = target_path.read_text()
            normalized = "".join(content.split())
            markers = _REQUIRED_MARKERS.get(ext, [])
            missing = [m for m in markers if "".join(m.split()) not in normalized]
            return len(missing) == 0
        except Exception:
            return False

    async def _parse_and_apply_contribution(
        self,
        _repo_dir: Path,
        role: str,
        contribution: str,
        proposal: SolutionProposal,
    ) -> None:
        """Parse contribution text and apply as file operations.

        Args:
            _repo_dir: Repository directory path (unused; path_validator handles base).
            role: Agent role name.
            contribution: Raw contribution text from agent.
            proposal: Solution proposal for context.
        """
        matches = _CODE_BLOCK_PATTERN.findall(contribution)

        for _lang, raw_file_path, _code in matches:
            clean_path = raw_file_path.strip()
            if not clean_path:
                continue

            await self._write_contribution_file(clean_path, _code, role)

        await self._create_plan_placeholders(proposal, role)

    async def _write_contribution_file(self, clean_path: str, code: str, role: str) -> None:
        """Write a single contribution file.

        Args:
            clean_path: File path.
            code: File content.
            role: Agent role name.
        """
        try:
            target_path = self._path_validator.resolve_safe_path(clean_path)
        except ValueError as e:
            logger.warning("Skipping unsafe contribution path", error=str(e))
            return
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_text(code.strip())
        logger.info(f"Applied {role} contribution to {clean_path}")

    async def _create_plan_placeholders(self, proposal: SolutionProposal, role: str) -> None:
        """Create placeholder files from implementation plan steps.

        Args:
            proposal: Solution proposal.
            role: Agent role name.
        """
        for step_desc in proposal.implementation_plan:
            step_lower = step_desc.lower()
            if (
                "create" not in step_lower
                and "add" not in step_lower
                and "modify" not in step_lower
            ):
                continue

            file_matches = _FILE_PATTERN.findall(step_desc)
            for file_match in file_matches:
                clean_path = file_match[0]
                try:
                    target_path = self._path_validator.resolve_safe_path(clean_path)
                except ValueError as e:
                    logger.warning("Skipping unsafe plan path", error=str(e))
                    continue
                if not target_path.exists() and "create" in step_lower:
                    target_path.parent.mkdir(parents=True, exist_ok=True)
                    target_path.write_text(f"# {role}: {step_desc}\n# TODO: Implement\n")
                    logger.info(f"Created placeholder {clean_path} from {role} step")

    def _generate_file_content(self, file_path: str, proposal: SolutionProposal) -> str:
        """Generate basic file content based on proposal context.

        Args:
            file_path: Path to the file.
            proposal: Solution proposal with context.

        Returns:
            Generated file content.
        """
        ext = Path(file_path).suffix.lower()
        plan_context = "\n".join(f"# {step}" for step in proposal.implementation_plan)
        agent_context = self._build_agent_context(proposal)

        return self._get_file_template(ext, file_path, proposal, plan_context, agent_context)

    def _build_agent_context(self, proposal: SolutionProposal) -> str:
        """Build agent contributions context string.

        Args:
            proposal: Solution proposal.

        Returns:
            Formatted agent context string.
        """
        if not proposal.agent_contributions:
            return ""
        parts = []
        for role, contrib in proposal.agent_contributions.items():
            parts.append(f"\n# {role.value.upper()} CONTRIBUTION:\n{contrib[:500]}\n")
        return "".join(parts)

    def _get_file_template(
        self,
        ext: str,
        file_path: str,
        proposal: SolutionProposal,
        plan_context: str,
        agent_context: str,
    ) -> str:
        """Get file template by extension.

        Args:
            ext: File extension.
            file_path: File path.
            proposal: Solution proposal.
            plan_context: Formatted plan context.
            agent_context: Formatted agent context.

        Returns:
            Generated file content.
        """
        templates = {
            ".py": self._python_template,
            ".js": self._js_ts_template,
            ".ts": self._js_ts_template,
            ".html": self._html_template,
            ".css": self._css_template,
            ".json": self._json_template,
            ".yaml": self._yaml_template,
            ".yml": self._yaml_template,
            ".md": self._md_template,
        }
        template_func = templates.get(ext)
        if template_func:
            return template_func(file_path, proposal, plan_context, agent_context)
        return self._default_template(file_path, proposal)

    def _python_template(
        self,
        _file_path: str,
        proposal: SolutionProposal,
        plan_context: str,
        agent_context: str,
    ) -> str:
        return (
            f'"""Auto-generated from AI Orchestra proposal: {proposal.title}"""\n\n'
            f"# Implementation Plan:\n{plan_context}\n{agent_context}\n\n"
            'def main() -> None:\n    """Main entry point."""\n    pass\n\n'
            'if __name__ == "__main__":\n    main()\n'
        )

    def _js_ts_template(
        self,
        _file_path: str,
        proposal: SolutionProposal,
        plan_context: str,
        agent_context: str,
    ) -> str:
        return (
            f"// Auto-generated from AI Orchestra proposal: {proposal.title}\\n\\n"
            f"// Implementation Plan:\n{plan_context}\\n{agent_context}\\n\\n"
            f"// Start of application\\n"
            f"function main() {{\\n"
            f"    // TODO: Implement application logic based on proposal\\n"
            f"}}\\n"
            f"main();\\n"
        )

    def _html_template(
        self,
        _file_path: str,
        proposal: SolutionProposal,
        _plan_context: str,
        _agent_context: str,
    ) -> str:
        return (
            f"<!-- Auto-generated from AI Orchestra proposal: {proposal.title} -->\n"
            f"<!DOCTYPE html>\n"
            f'<html lang="en">\n'
            f"<head>\n"
            f'  <meta charset="UTF-8">\n'
            f'  <meta name="viewport" content="width=device-width, initial-scale=1.0">\n'
            f"  <title>Generated App</title>\n"
            f"</head>\n"
            f"<body>\n"
            f"  <!-- Application content generated from proposal plan -->\n"
            f"</body>\n"
            f"</html>\n"
        )

    def _css_template(
        self,
        _file_path: str,
        proposal: SolutionProposal,
        _plan_context: str,
        _agent_context: str,
    ) -> str:
        return (
            f"/* Auto-generated from AI Orchestra proposal: {proposal.title} */\n"
            f":root {{\n"
            f"  --primary: #007AFF;\n"
            f"  --warning: #FFCC00;\n"
            f"  --danger: #FF3B30;\n"
            f"}}\n"
            f"/* CSS variables and styles generated from proposal requirements */\n"
        )

    def _json_template(
        self,
        _file_path: str,
        proposal: SolutionProposal,
        plan_context: str,
        _agent_context: str,
    ) -> str:
        data = {
            "generated": True,
            "proposal": proposal.title,
            "plan": plan_context,
        }
        return json.dumps(data, indent=2)

    def _yaml_template(
        self,
        _file_path: str,
        proposal: SolutionProposal,
        _plan_context: str,
        _agent_context: str,
    ) -> str:
        return (
            f"# Auto-generated from AI Orchestra proposal: {proposal.title}\n"
            f"# Implementation Plan:\n"
            + "\n".join(f"# - {step}" for step in proposal.implementation_plan)
            + "\n"
        )

    def _md_template(
        self,
        _file_path: str,
        proposal: SolutionProposal,
        _plan_context: str,
        _agent_context: str,
    ) -> str:
        return (
            f"# {proposal.title}\n\n{proposal.description}\n\n## Implementation Plan\n"
            + "\n".join(f"- {step}" for step in proposal.implementation_plan)
            + "\n"
        )

    def _default_template(self, file_path: str, proposal: SolutionProposal) -> str:
        return (
            f"# Auto-generated from AI Orchestra proposal: {proposal.title}\n"
            f"# File: {file_path}\n"
            f"# Plan: {'; '.join(proposal.implementation_plan)}\n"
        )

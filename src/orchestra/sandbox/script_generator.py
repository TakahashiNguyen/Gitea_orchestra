"""Execution Script Generator.

Generates shell scripts for sandbox execution.
All classes and functions use strict typing with full type annotations and Google-style docstrings.
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pathlib import Path

    from src.orchestra.state.orchestra_state import OrchestraState
    from src.orchestra.state.solution_proposal import SolutionProposal


class ExecutionScriptGenerator:
    """Generates execution shell scripts from proposals."""

    def generate(
        self,
        proposal: SolutionProposal,
        _state: OrchestraState,
        _repo_dir: Path,
        dry_run: bool,
    ) -> str:
        """Generate the execution shell script.

        Args:
            proposal: Solution proposal to execute.
            _state: Current orchestra state (unused).
            _repo_dir: Repository directory path (unused).
            dry_run: Whether this is a dry run.

        Returns:
            Shell script content as string.
        """
        plan = self._generate_plan(proposal, _state)

        script_parts = [
            "#!/bin/bash",
            "set -euo pipefail",
            "",
            f"# Execution ID: {uuid.uuid4()}",
            f"# Proposal: {proposal.title}",
            f"# Dry Run: {dry_run}",
            "",
            "# Path to repo: works both in gVisor (bound to /workspace) and in-container",
            'SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"',
            'REPO_DIR="${SCRIPT_DIR}/repo"',
            'cd "${REPO_DIR}"',
            "echo '=== Sandbox Execution Started ==='",
            "echo 'Working directory:' $(pwd)",
            "echo 'Git status:'",
            "git status --short",
            "",
        ]

        for step in plan:
            script_parts.append(f"echo '=== Step: {step['step']} - {step['description']} ==='")
            for cmd in step["commands"]:
                if cmd.startswith("#"):
                    script_parts.append(cmd)
                elif dry_run:
                    script_parts.append(f"echo '[DRY-RUN] Would execute: {cmd}'")
                else:
                    script_parts.append(cmd)
            script_parts.append("")

        script_parts.append("echo '=== Sandbox Execution Completed ==='")

        return "\n".join(script_parts)

    def _generate_plan(
        self, proposal: SolutionProposal, _state: OrchestraState
    ) -> list[dict[str, Any]]:
        """Generate execution plan from proposal.

        Args:
            proposal: Solution proposal with implementation plan.
            _state: Current orchestra state (unused).

        Returns:
            List of execution step dictionaries.
        """
        plan: list[dict[str, Any]] = []

        # Add setup steps
        plan.append(
            {
                "step": "setup",
                "description": "Set up environment and dependencies",
                "commands": [
                    'cd "${REPO_DIR}"',
                    "pwd",
                    "ls -la",
                ],
            }
        )

        # Add implementation steps from proposal
        for i, step_desc in enumerate(proposal.implementation_plan):
            plan.append(
                {
                    "step": f"impl_{i + 1}",
                    "description": step_desc,
                    "commands": self._step_to_commands(step_desc, proposal),
                }
            )

        # Add validation steps
        plan.append(
            {
                "step": "validate",
                "description": "Run tests and validation",
                "commands": [
                    'cd "${REPO_DIR}"',
                    "# Run tests if available",
                    "if [ -f package.json ]; then npm test 2>&1 || true; fi",
                    (
                        "if [ -f pyproject.toml ] || [ -f setup.py ]; "
                        "then python -m pytest 2>&1 || true; fi"
                    ),
                    "if [ -f Makefile ]; then make test 2>&1 || true; fi",
                ],
            }
        )

        # Add summary step
        plan.append(
            {
                "step": "summary",
                "description": "Generate execution summary",
                "commands": [
                    'cd "${REPO_DIR}"',
                    "git status",
                    "git diff --stat",
                ],
            }
        )

        return plan

    def _step_to_commands(self, step_desc: str, proposal: SolutionProposal) -> list[str]:
        """Convert a plan step description to executable commands.

        Args:
            step_desc: Description of the implementation step.
            proposal: Solution proposal with agent contributions.

        Returns:
            List of shell commands.
        """
        commands = [f"# Step: {step_desc}"]

        # Add any code snippets as file operations
        if proposal.agent_contributions:
            for role, contribution in proposal.agent_contributions.items():
                if "code" in contribution.lower() or "implement" in contribution.lower():
                    commands.append(f"# {role.value}: {contribution[:200]}")

        # Generic implementation commands based on step description
        step_lower = step_desc.lower()
        if "create" in step_lower or "add" in step_lower:
            commands.append("# TODO: Implement file creation based on agent output")
        elif "modify" in step_lower or "update" in step_lower or "change" in step_lower:
            commands.append("# TODO: Implement file modification based on agent output")
        elif "test" in step_lower:
            commands.append("# TODO: Run tests")
        elif "refactor" in step_lower:
            commands.append("# TODO: Implement refactoring")

        return commands

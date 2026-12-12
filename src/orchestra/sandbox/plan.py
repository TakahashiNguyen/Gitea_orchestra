"""Execution Plan Generator.

Generates execution plans from proposals.
All classes and functions use strict typing with full type annotations and Google-style docstrings.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from src.orchestra.state.orchestra_state import OrchestraState
    from src.orchestra.state.solution_proposal import SolutionProposal


class ExecutionPlanGenerator:
    """Generates execution steps from proposals."""

    def generate(self, proposal: SolutionProposal, _state: OrchestraState) -> list[dict[str, Any]]:
        """Generate execution steps from proposal.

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
                    "cd /workspace/repo",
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
                    "cd /workspace/repo",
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
                    "cd /workspace/repo",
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

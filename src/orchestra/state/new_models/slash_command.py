"""Slash Command Parser for Orchestra.

Parses `/orchestra <role> <action> [args...]` commands from Gitea issue comments.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import ClassVar

from src.orchestra.state.new_models.workflow_state import AgentRole


@dataclass(frozen=True)
class SlashCommand:
    """Parsed slash command."""

    role: AgentRole
    action: str
    args: str  # Raw args string, can be parsed further if needed
    raw_command: str  # Original command text

    @property
    def arg_dict(self) -> dict[str, str]:
        """Parse args string into dict (simple --key=value or --flag parsing)."""
        result = {}
        # Simple parsing: --key=value or --flag
        parts = self.args.split()
        i = 0
        while i < len(parts):
            part = parts[i]
            if part.startswith("--"):
                key = part[2:]
                if "=" in key:
                    k, v = key.split("=", 1)
                    result[k] = v
                elif i + 1 < len(parts) and not parts[i + 1].startswith("--"):
                    result[key] = parts[i + 1]
                    i += 1
                else:
                    result[key] = "true"
            i += 1
        return result


class SlashCommandParser:
    """Parses and validates slash commands."""

    # Pattern: /orchestra <role> <action> [args...]
    PATTERN = re.compile(
        r"^/orchestra\s+(architect|coder|reviewer|devops|security)\s+(\w+)(?:\s+(.*))?$",
        re.IGNORECASE,
    )

    VALID_ROLES: ClassVar[set[str]] = {r.value for r in AgentRole}
    VALID_ACTIONS: ClassVar[dict[AgentRole | str, set[str]]] = {
        AgentRole.ARCHITECT: {"analyze", "propose", "revise"},
        AgentRole.CODER: {"implement", "plan", "fix"},
        AgentRole.REVIEWER: {"review", "approve", "request-changes"},
        AgentRole.DEVOPS: {"deploy", "pipeline", "config"},
        AgentRole.SECURITY: {"scan", "audit", "threat-model"},
        # Global actions (not role-specific)
        "global": {"approve", "reject", "status", "cancel"},
    }

    def parse(self, text: str) -> SlashCommand | None:
        """Parse slash command from text. Returns None if not a valid command."""
        match = self.PATTERN.match(text.strip())
        if not match:
            return None

        role_str = match.group(1).lower()
        action = match.group(2).lower()
        args = match.group(3) or ""

        # Handle global commands (approve, reject, status, cancel)
        if action in self.VALID_ACTIONS.get("global", set()):
            # For global commands, the "role" is actually the target role
            try:
                target_role = AgentRole(role_str)
            except ValueError:
                return None
            return SlashCommand(
                role=target_role, action=action, args=args.strip(), raw_command=text.strip()
            )

        try:
            role = AgentRole(role_str)
        except ValueError:
            return None

        # Validate action for role
        if action not in self.VALID_ACTIONS.get(role, set()):
            return None

        return SlashCommand(role=role, action=action, args=args.strip(), raw_command=text.strip())

    def is_command(self, text: str) -> bool:
        """Check if text is a valid orchestra slash command."""
        return self.parse(text) is not None


def parse_slash_command(text: str) -> SlashCommand | None:
    """Convenience function to parse a slash command."""
    parser = SlashCommandParser()
    return parser.parse(text)

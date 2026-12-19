"""Tests for SlashCommandParser."""

from __future__ import annotations

import pytest

from src.orchestra.state.new_models.slash_command import SlashCommandParser

# 15 valid role x action combinations
VALID_COMMANDS: list[tuple[str, str]] = [
    # architect
    ("architect", "analyze"),
    ("architect", "propose"),
    ("architect", "revise"),
    # coder
    ("coder", "implement"),
    ("coder", "plan"),
    ("coder", "fix"),
    # reviewer
    ("reviewer", "review"),
    ("reviewer", "approve"),
    ("reviewer", "request-changes"),
    # devops
    ("devops", "deploy"),
    ("devops", "pipeline"),
    ("devops", "config"),
    # security
    ("security", "scan"),
    ("security", "audit"),
    ("security", "threat-model"),
]


class TestSlashCommandParser:
    """Tests for SlashCommandParser."""

    @pytest.fixture
    def parser(self) -> SlashCommandParser:
        """Provide a fresh SlashCommandParser for each test."""
        return SlashCommandParser()

    @pytest.mark.parametrize("role, action", VALID_COMMANDS)
    def test_valid_commands(self, parser: SlashCommandParser, role: str, action: str) -> None:
        """Test that all 15 valid role/action combinations parse correctly."""
        result = parser.parse(f"/orchestra {role} {action}")
        assert result is not None
        assert result.role.value == role
        assert result.action == action

    def test_global_commands(self, parser: SlashCommandParser) -> None:
        """Test global commands (approve/reject/status/cancel/cleanup) with target role."""
        global_actions = ["approve", "reject", "status", "cancel", "cleanup"]
        for action in global_actions:
            for role in ["architect", "coder", "reviewer", "devops", "security"]:
                result = parser.parse(f"/orchestra {role} {action}")
                assert result is not None, f"Failed to parse /orchestra {role} {action}"
                assert result.action == action
                assert result.role.value == role

    def test_invalid_action_for_role(self, parser: SlashCommandParser) -> None:
        """Test that wrong action for a role returns None."""
        result = parser.parse("/orchestra coder merge")
        assert result is None

        result = parser.parse("/orchestra architect fix")
        assert result is None

    def test_unknown_role(self, parser: SlashCommandParser) -> None:
        """Test that unknown role returns None."""
        result = parser.parse("/orchestra unknown analyze")
        assert result is None

    def test_plain_text(self, parser: SlashCommandParser) -> None:
        """Test that plain text (not a command) returns None."""
        result = parser.parse("just some random text")
        assert result is None

    def test_args_preserved(self, parser: SlashCommandParser) -> None:
        """Test that args (--key=value) are preserved in the parsed command."""
        result = parser.parse("/orchestra coder implement --key=value --flag")
        assert result is not None
        assert result.args == "--key=value --flag"

    def test_args_parsed_dict(self, parser: SlashCommandParser) -> None:
        """Test that arg_dict parses --key=value and --flag correctly."""
        result = parser.parse("/orchestra coder implement --key=value --flag")
        assert result is not None
        arg_dict = result.arg_dict
        assert arg_dict.get("key") == "value"
        assert arg_dict.get("flag") == "true"

    def test_no_args(self, parser: SlashCommandParser) -> None:
        """Test that command without args works."""
        result = parser.parse("/orchestra coder implement")
        assert result is not None
        assert result.args == ""

    def test_case_insensitive(self, parser: SlashCommandParser) -> None:
        """Test that command is case-insensitive."""
        result = parser.parse("/orchestra ARCHITECT ANALYZE")
        assert result is not None
        assert result.role.value == "architect"
        assert result.action == "analyze"

        result = parser.parse("/orchestra Coder implement")
        assert result is not None
        assert result.role.value == "coder"
        assert result.action == "implement"

    def test_global_with_invalid_role(self, parser: SlashCommandParser) -> None:
        """Test global command with invalid target role returns None."""
        result = parser.parse("/orchestra invalid_role approve")
        assert result is None

    def test_global_with_valid_role(self, parser: SlashCommandParser) -> None:
        """Test global command with valid target role parses correctly."""
        result = parser.parse("/orchestra coder approve")
        assert result is not None
        assert result.action == "approve"
        assert result.role.value == "coder"

        result = parser.parse("/orchestra security scan")
        assert result is not None
        assert result.action == "scan"

    def test_cleanup_global(self, parser: SlashCommandParser) -> None:
        """Test cleanup as global command."""
        result = parser.parse("/orchestra architect cleanup")
        assert result is not None
        assert result.action == "cleanup"
        assert result.role.value == "architect"

    def test_status_global(self, parser: SlashCommandParser) -> None:
        """Test status as global command."""
        result = parser.parse("/orchestra coder status")
        assert result is not None
        assert result.action == "status"
        assert result.role.value == "coder"

    def test_cancel_global(self, parser: SlashCommandParser) -> None:
        """Test cancel as global command."""
        result = parser.parse("/orchestra reviewer cancel")
        assert result is not None
        assert result.action == "cancel"
        assert result.role.value == "reviewer"

    def test_approve_global(self, parser: SlashCommandParser) -> None:
        """Test approve as global command."""
        result = parser.parse("/orchestra devops approve")
        assert result is not None
        assert result.action == "approve"
        assert result.role.value == "devops"

    def test_reject_global(self, parser: SlashCommandParser) -> None:
        """Test reject as global command."""
        result = parser.parse("/orchestra security reject")
        assert result is not None
        assert result.action == "reject"
        assert result.role.value == "security"

"""Unit tests for SandboxExecutor in src/orchestra/sandbox/executor.py."""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, patch

import pytest

from src.orchestra.sandbox.executor import SandboxExecutor
from src.orchestra.sandbox.path_validator import PathValidator
from src.orchestra.state.execution_result import ExecutionResult
from src.orchestra.state.orchestra_state import OrchestraState
from src.orchestra.state.solution_proposal import SolutionProposal
from src.webhook.models.parser import WebhookPayloadParser

if TYPE_CHECKING:
    from pathlib import Path

parse_webhook_payload = WebhookPayloadParser.parse_webhook_payload

_DEFAULT_TIMEOUT = 300


@pytest.fixture
def executor(tmp_path: Path) -> SandboxExecutor:
    """Create SandboxExecutor with temp sandbox root."""
    with patch("src.orchestra.sandbox.executor.settings.SANDBOX_WORKSPACE", str(tmp_path)):
        return SandboxExecutor()


@pytest.fixture
def path_validator(tmp_path: Path) -> PathValidator:
    """Create PathValidator with temp workspace root."""
    return PathValidator(tmp_path)


@pytest.fixture
def sample_state(sample_issue_payload: dict) -> OrchestraState:
    """Create a sample OrchestraState from issue payload."""
    issue_payload = dict(sample_issue_payload)
    issue_payload["comment"] = {
        "id": 1,
        "body": "Test comment",
        "created_at": "2024-01-01T00:00:00Z",
        "updated_at": "2024-01-01T00:00:00Z",
        "user": sample_issue_payload["repository"]["owner"],
        "issue_url": "http://gitea/testuser/test-repo/issues/1",
        "html_url": "http://gitea/testuser/test-repo/issues/1#comment-1",
    }
    payload = parse_webhook_payload("issue_comment", issue_payload)
    return OrchestraState(
        event_type="issue_comment",
        payload=payload,
        trigger_command="@architect analyze this",
        delivery_id="test-delivery-1",
    )


@pytest.fixture
def proposal() -> SolutionProposal:
    """Create a sample solution proposal."""
    return SolutionProposal(
        index=0,
        title="Test Fix",
        description="Fix the login bug",
        implementation_plan=[
            "Analyze the login code",
            "Fix the authentication logic",
            "Add tests",
        ],
        agent_contributions={
            "architect": "Design authentication flow",
            "coder": "Implement the fix in auth.py",
        },
        estimated_effort="medium",
    )


class TestExecutorInit:
    """Tests for SandboxExecutor initialization."""

    def test_init_creates_sandbox_root(self, tmp_path: Path) -> None:
        """__init__ creates sandbox_root directory."""
        with patch(
            "src.orchestra.sandbox.executor.settings.SANDBOX_WORKSPACE", str(tmp_path / "sandbox")
        ):
            ex = SandboxExecutor()
            assert ex.sandbox_root.exists()
            assert ex.sandbox_root == tmp_path / "sandbox"

    def test_init_uses_settings(self, tmp_path: Path) -> None:
        """__init__ pulls config from settings."""
        with patch("src.orchestra.sandbox.executor.settings.SANDBOX_WORKSPACE", str(tmp_path)):
            ex = SandboxExecutor()
            assert ex.runsc_path == "/usr/local/bin/runsc"  # shutil.which mocked
            assert ex.default_timeout == _DEFAULT_TIMEOUT
            assert ex.default_memory == "512M"
            assert ex.default_cpus == 1.0


class TestPathValidator:
    """Tests for PathValidator path traversal guard."""

    def test_safe_repo_path_accepts_relative(
        self, path_validator: PathValidator, tmp_path: Path
    ) -> None:
        """Relative paths inside sandbox are accepted."""
        repo_dir = tmp_path / "repo"
        repo_dir.mkdir()
        target = path_validator.resolve_safe_path("repo/src/module.py")
        assert target == repo_dir / "src/module.py"

    def test_safe_repo_path_rejects_absolute(
        self, path_validator: PathValidator, tmp_path: Path
    ) -> None:
        """Absolute paths are rejected (Unix absolute paths on Linux runner)."""
        repo_dir = tmp_path / "repo"
        repo_dir.mkdir()
        with pytest.raises(ValueError, match="escapes sandbox workspace"):
            path_validator.resolve_safe_path("/etc/passwd")
        # Windows absolute path check only relevant on Windows; sandbox runs Linux
        if sys.platform == "win32":
            with pytest.raises(ValueError, match="escapes sandbox workspace"):
                path_validator.resolve_safe_path(r"C:\Windows\System32")

    def test_safe_repo_path_rejects_dotdot(
        self, path_validator: PathValidator, tmp_path: Path
    ) -> None:
        """Paths containing '..' segments are rejected."""
        repo_dir = tmp_path / "repo"
        repo_dir.mkdir()
        with pytest.raises(ValueError, match="escapes sandbox workspace"):
            path_validator.resolve_safe_path("repo/../../etc/passwd")
        with pytest.raises(ValueError, match="escapes sandbox workspace"):
            path_validator.resolve_safe_path("repo/src/../src/../../outside")

    def test_safe_repo_path_rejects_outside_resolve(
        self, path_validator: PathValidator, tmp_path: Path
    ) -> None:
        """Paths resolving outside sandbox_root are rejected."""
        repo_dir = tmp_path / "repo"
        repo_dir.mkdir()
        # Create a symlink that points outside sandbox_root
        outside = tmp_path.parent / "outside"
        outside.mkdir(exist_ok=True)
        (repo_dir / "link").symlink_to(outside)
        with pytest.raises(ValueError, match="escapes sandbox workspace"):
            path_validator.resolve_safe_path("repo/link/file.txt")


class TestExecute:
    """Tests for execute main method."""

    async def test_execute_success(
        self,
        executor: SandboxExecutor,
        proposal: SolutionProposal,
        sample_state: OrchestraState,
    ) -> None:
        """Full execute flow on success."""
        with (
            patch.object(executor, "_preparator") as mock_prep,
            patch.object(
                executor,
                "_run_in_sandbox",
                AsyncMock(return_value=ExecutionResult(success=True, output="ok")),
            ) as mock_run,
            patch.object(executor, "_cleanup_sandbox", AsyncMock()) as mock_clean,
        ):
            mock_prep.prepare = AsyncMock()
            result = await executor.execute(proposal, sample_state, dry_run=False)

        assert result.success is True
        mock_prep.prepare.assert_awaited_once()
        mock_run.assert_awaited_once()
        mock_clean.assert_awaited_once()

    async def test_execute_failure_cleans_up(
        self, executor: SandboxExecutor, proposal: SolutionProposal, sample_state: OrchestraState
    ) -> None:
        """On exception, returns error result and cleans up if not KEEP_ON_FAILURE."""
        with (
            patch.object(executor, "_preparator") as mock_prep,
            patch.object(executor, "_cleanup_sandbox", AsyncMock()) as mock_clean,
            patch("src.orchestra.sandbox.executor.settings.SANDBOX_KEEP_ON_FAILURE", False),
        ):
            mock_prep.prepare = AsyncMock(side_effect=RuntimeError("boom"))
            result = await executor.execute(proposal, sample_state, dry_run=False)

        assert result.success is False
        assert "boom" in result.error
        mock_clean.assert_awaited_once()

    async def test_execute_keep_on_failure(
        self, executor: SandboxExecutor, proposal: SolutionProposal, sample_state: OrchestraState
    ) -> None:
        """On exception with KEEP_ON_FAILURE, does not clean up."""
        with (
            patch.object(executor, "_preparator") as mock_prep,
            patch.object(executor, "_cleanup_sandbox", AsyncMock()) as mock_clean,
            patch("src.orchestra.sandbox.executor.settings.SANDBOX_KEEP_ON_FAILURE", True),
        ):
            mock_prep.prepare = AsyncMock(side_effect=RuntimeError("boom"))
            await executor.execute(proposal, sample_state, dry_run=False)

        mock_clean.assert_not_awaited()


class TestConvenienceMethods:
    """Tests for dry_run_proposal and execute_proposal."""

    async def test_dry_run_proposal(
        self, executor: SandboxExecutor, proposal: SolutionProposal, sample_state: OrchestraState
    ) -> None:
        """dry_run_proposal calls execute with dry_run=True."""
        with patch.object(
            executor, "execute", AsyncMock(return_value=ExecutionResult(success=True, output="dry"))
        ) as mock:
            result = await executor.dry_run_proposal(proposal, sample_state)
        mock.assert_awaited_once_with(proposal, sample_state, dry_run=True)
        assert result.output == "dry"

    async def test_execute_proposal(
        self, executor: SandboxExecutor, proposal: SolutionProposal, sample_state: OrchestraState
    ) -> None:
        """execute_proposal calls execute with dry_run=False."""
        with patch.object(
            executor,
            "execute",
            AsyncMock(return_value=ExecutionResult(success=True, output="prod")),
        ) as mock:
            result = await executor.execute_proposal(proposal, sample_state)
        mock.assert_awaited_once_with(proposal, sample_state, dry_run=False)
        assert result.output == "prod"

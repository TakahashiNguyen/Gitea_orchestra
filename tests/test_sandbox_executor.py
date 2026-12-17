"""Unit tests for SandboxExecutor in src/orchestra/sandbox/executor.py."""

from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.orchestra.sandbox.executor import SandboxExecutor
from src.orchestra.sandbox.executor import _safe_repo_path
from src.orchestra.state.execution_result import ExecutionResult
from src.orchestra.state.orchestra_state import OrchestraState
from src.orchestra.state.solution_proposal import SolutionProposal
from src.webhook.models import parse_webhook_payload


@pytest.fixture
def executor(tmp_path: Path) -> SandboxExecutor:
    """Create SandboxExecutor with temp sandbox root."""
    with patch("src.orchestra.sandbox.executor.settings.SANDBOX_WORKSPACE", str(tmp_path)):
        return SandboxExecutor()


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
            assert ex.default_timeout == 300
            assert ex.default_memory == "512M"
            assert ex.default_cpus == 1.0


class TestGetRepoCloneUrl:
    """Tests for _get_repo_clone_url."""

    def test_get_repo_clone_url_from_issue(
        self, executor: SandboxExecutor, sample_state: OrchestraState
    ) -> None:
        """Returns clone_url from repository in issue payload, rewritten to GITEA_URL."""
        with patch("src.orchestra.sandbox.executor.settings.GITEA_URL", "http://gitea:3000"):
            url = executor._get_repo_clone_url(sample_state.payload)
        # The test fixture uses clone_url="http://gitea/testuser/test-repo.git" which
        # has hostname 'gitea' but no port. The rewrite preserves the hostname but
        # adds the port from GITEA_URL.
        assert url == "http://gitea:3000/testuser/test-repo.git"

    def test_get_repo_clone_url_no_repository(self, executor: SandboxExecutor) -> None:
        """Returns empty string when no repository."""
        payload = MagicMock()
        del payload.repository
        url = executor._get_repo_clone_url(payload)
        assert url == ""


class TestGetAuthenticatedCloneUrl:
    """Tests for _get_authenticated_clone_url."""

    def test_get_authenticated_clone_url_inserts_token(self, executor: SandboxExecutor) -> None:
        """Inserts oauth2 token into internal clone URL."""
        payload = MagicMock()
        payload.repository.clone_url = "https://gitea/testuser/test-repo.git"
        with (
            patch("src.orchestra.sandbox.executor.settings.GITEA_RUNNER_TOKEN", "test-token"),
            patch("src.orchestra.sandbox.executor.settings.GITEA_URL", "http://gitea:3000"),
        ):
            url = executor._get_authenticated_clone_url(payload)
        assert url == "http://oauth2:test-token@gitea:3000/testuser/test-repo.git"

    def test_get_authenticated_clone_url_non_https(self, executor: SandboxExecutor) -> None:
        """Non-HTTPS URL is returned unchanged (no token inserted)."""
        payload = MagicMock()
        payload.repository.clone_url = "git@gitea:testuser/repo.git"
        url = executor._get_authenticated_clone_url(payload)
        assert url == "git@gitea:testuser/repo.git"


class TestGetTargetBranch:
    """Tests for _get_target_branch."""

    def test_get_target_branch_from_pr(self, executor: SandboxExecutor) -> None:
        """Returns head.ref for PR payload."""
        payload = MagicMock()
        payload.pull_request.head.ref = "feature-branch"
        assert executor._get_target_branch(payload) == "feature-branch"

    def test_get_target_branch_from_repo_default(self, executor: SandboxExecutor) -> None:
        """Returns default_branch for non-PR payload."""
        payload = MagicMock()
        del payload.pull_request
        payload.repository.default_branch = "develop"
        assert executor._get_target_branch(payload) == "develop"

    def test_get_target_branch_none(self, executor: SandboxExecutor) -> None:
        """Returns None when neither PR nor repo."""
        payload = MagicMock()
        del payload.pull_request
        del payload.repository
        assert executor._get_target_branch(payload) is None


class TestGenerateExecutionPlan:
    """Tests for _generate_execution_plan."""

    def test_generate_execution_plan_structure(
        self, executor: SandboxExecutor, proposal: SolutionProposal
    ) -> None:
        """Returns plan with setup, impl steps, validate, summary."""
        plan = executor._generate_execution_plan(proposal, MagicMock())
        assert len(plan) == 6  # setup + 3 impl + validate + summary
        assert plan[0]["step"] == "setup"
        assert plan[1]["step"] == "impl_1"
        assert plan[2]["step"] == "impl_2"
        assert plan[3]["step"] == "impl_3"
        assert plan[4]["step"] == "validate"
        assert plan[5]["step"] == "summary"

    def test_generate_execution_plan_empty_impl(self, executor: SandboxExecutor) -> None:
        """Handles empty implementation plan."""
        empty_proposal = SolutionProposal(
            index=0, title="T", description="D", implementation_plan=[]
        )
        plan = executor._generate_execution_plan(empty_proposal, MagicMock())
        assert len(plan) == 3  # setup + validate + summary


class TestStepToCommands:
    """Tests for _step_to_commands."""

    def test_step_to_commands_create(
        self, executor: SandboxExecutor, proposal: SolutionProposal
    ) -> None:
        """Create/add step generates create comment."""
        cmds = executor._step_to_commands("create new file", proposal)
        assert any("create" in c.lower() for c in cmds)

    def test_step_to_commands_modify(
        self, executor: SandboxExecutor, proposal: SolutionProposal
    ) -> None:
        """Modify/update/change step generates modify comment."""
        cmds = executor._step_to_commands("modify existing code", proposal)
        assert any("modify" in c.lower() for c in cmds)

    def test_step_to_commands_test(
        self, executor: SandboxExecutor, proposal: SolutionProposal
    ) -> None:
        """Test step generates test comment."""
        cmds = executor._step_to_commands("test the feature", proposal)
        assert any("test" in c.lower() for c in cmds)

    def test_step_to_commands_refactor(
        self, executor: SandboxExecutor, proposal: SolutionProposal
    ) -> None:
        """Refactor step generates refactor comment."""
        cmds = executor._step_to_commands("refactor the module", proposal)
        assert any("refactor" in c.lower() for c in cmds)

    def test_step_to_commands_generic(
        self, executor: SandboxExecutor, proposal: SolutionProposal
    ) -> None:
        """Unknown step generates generic comment."""
        cmds = executor._step_to_commands("do something else", proposal)
        assert cmds[0] == "# Step: do something else"


class TestGenerateExecutionScript:
    """Tests for _generate_execution_script."""

    def test_generate_execution_script_basic(
        self, executor: SandboxExecutor, proposal: SolutionProposal, sample_state: OrchestraState
    ) -> None:
        """Script contains shebang, plan steps, cd /workspace/repo."""
        script = executor._generate_execution_script(
            proposal, sample_state, Path("/tmp/repo"), dry_run=False
        )
        assert script.startswith("#!/bin/bash")
        assert "set -euo pipefail" in script
        assert "cd /workspace/repo" in script
        assert "Test Fix" in script
        assert "impl_1" in script

    def test_generate_execution_script_dry_run(
        self, executor: SandboxExecutor, proposal: SolutionProposal, sample_state: OrchestraState
    ) -> None:
        """Dry-run script wraps commands in echo."""
        script = executor._generate_execution_script(
            proposal, sample_state, Path("/tmp/repo"), dry_run=True
        )
        assert "[DRY-RUN]" in script

    def test_generate_execution_script_no_dry_run(
        self, executor: SandboxExecutor, proposal: SolutionProposal, sample_state: OrchestraState
    ) -> None:
        """Non-dry-run script has raw commands."""
        script = executor._generate_execution_script(
            proposal, sample_state, Path("/tmp/repo"), dry_run=False
        )
        assert "[DRY-RUN]" not in script


class TestRunInSandbox:
    """Tests for _run_in_sandbox."""

    async def test_run_in_sandbox_success(
        self,
        executor: SandboxExecutor,
        tmp_path: Path,
        proposal: SolutionProposal,
        sample_state: OrchestraState,
    ) -> None:
        """Successful run returns ExecutionResult with success=True."""
        sandbox_dir = tmp_path / "sandbox_success"
        sandbox_dir.mkdir()
        (sandbox_dir / "execute.sh").write_text("#!/bin/bash\necho hello\n")
        (sandbox_dir / "execute.sh").chmod(0o755)

        with (
            patch.object(executor, "runsc_path", "echo"),
            patch("asyncio.create_subprocess_exec", new_callable=AsyncMock) as mock_exec,
        ):
            proc = AsyncMock()
            proc.communicate = AsyncMock(return_value=(b"hello\n", b""))
            proc.returncode = 0
            mock_exec.return_value = proc

            result = await executor._run_in_sandbox(
                sandbox_dir, dry_run=False, proposal=proposal, state=sample_state
            )

        assert result.success is True
        assert "hello" in result.output
        assert result.error is None

    async def test_run_in_sandbox_failure(
        self,
        executor: SandboxExecutor,
        tmp_path: Path,
        proposal: SolutionProposal,
        sample_state: OrchestraState,
    ) -> None:
        """Non-zero exit returns ExecutionResult with success=False."""
        sandbox_dir = tmp_path / "sandbox_failure"
        sandbox_dir.mkdir()
        (sandbox_dir / "execute.sh").write_text("#!/bin/bash\necho fail\n")
        (sandbox_dir / "execute.sh").chmod(0o755)

        with (
            patch.object(executor, "runsc_path", "echo"),
            patch("asyncio.create_subprocess_exec", new_callable=AsyncMock) as mock_exec,
        ):
            proc = AsyncMock()
            proc.communicate = AsyncMock(return_value=(b"fail\n", b""))
            proc.returncode = 1
            mock_exec.return_value = proc

            result = await executor._run_in_sandbox(
                sandbox_dir, dry_run=False, proposal=proposal, state=sample_state
            )

        assert result.success is False
        assert "fail" in result.output
        assert "exited with code 1" in result.error

    async def test_run_in_sandbox_timeout(
        self,
        executor: SandboxExecutor,
        tmp_path: Path,
        proposal: SolutionProposal,
        sample_state: OrchestraState,
    ) -> None:
        """Timeout raises TimeoutError -> ExecutionResult with timeout error."""
        sandbox_dir = tmp_path / "sandbox_timeout"
        sandbox_dir.mkdir()
        (sandbox_dir / "execute.sh").write_text("#!/bin/bash\nsleep 1000\n")
        (sandbox_dir / "execute.sh").chmod(0o755)

        with (
            patch.object(executor, "runsc_path", "echo"),
            patch("asyncio.wait_for", side_effect=TimeoutError),
        ):
            result = await executor._run_in_sandbox(
                sandbox_dir, dry_run=False, proposal=proposal, state=sample_state
            )

        assert result.success is False
        assert "timed out" in result.error.lower()

    async def test_run_in_sandbox_exception(
        self,
        executor: SandboxExecutor,
        tmp_path: Path,
        proposal: SolutionProposal,
        sample_state: OrchestraState,
    ) -> None:
        """Subprocess exception -> ExecutionResult with error."""
        sandbox_dir = tmp_path / "sandbox_exception"
        sandbox_dir.mkdir()
        (sandbox_dir / "execute.sh").write_text("#!/bin/bash\necho\n")
        (sandbox_dir / "execute.sh").chmod(0o755)

        with (
            patch.object(executor, "runsc_path", "echo"),
            patch("asyncio.create_subprocess_exec", side_effect=OSError("no such file")),
        ):
            result = await executor._run_in_sandbox(
                sandbox_dir, dry_run=False, proposal=proposal, state=sample_state
            )

        assert result.success is False
        assert "failed" in result.error.lower()


class TestSafeRepoPath:
    """Tests for _safe_repo_path path traversal guard."""

    def test_safe_repo_path_accepts_relative(self, tmp_path: Path) -> None:
        """Relative paths inside sandbox are accepted."""
        repo_dir = tmp_path / "repo"
        repo_dir.mkdir()
        target = _safe_repo_path(repo_dir, "src/module.py")
        assert target == repo_dir / "src/module.py"

    def test_safe_repo_path_rejects_absolute(self, tmp_path: Path) -> None:
        """Absolute paths are rejected (Unix absolute paths on Linux runner)."""
        repo_dir = tmp_path / "repo"
        repo_dir.mkdir()
        with pytest.raises(ValueError, match="escapes sandbox workspace"):
            _safe_repo_path(repo_dir, "/etc/passwd")
        # Windows absolute path check only relevant on Windows; sandbox runs Linux
        import sys

        if sys.platform == "win32":
            with pytest.raises(ValueError, match="escapes sandbox workspace"):
                _safe_repo_path(repo_dir, r"C:\Windows\System32")

    def test_safe_repo_path_rejects_dotdot(self, tmp_path: Path) -> None:
        """Paths containing '..' segments are rejected."""
        repo_dir = tmp_path / "repo"
        repo_dir.mkdir()
        with pytest.raises(ValueError, match="escapes sandbox workspace"):
            _safe_repo_path(repo_dir, "../../etc/passwd")
        with pytest.raises(ValueError, match="escapes sandbox workspace"):
            _safe_repo_path(repo_dir, "src/../src/../../outside")

    def test_safe_repo_path_rejects_outside_resolve(self, tmp_path: Path) -> None:
        """Paths resolving outside repo_dir are rejected."""
        repo_dir = tmp_path / "repo"
        repo_dir.mkdir()
        outside = tmp_path / "outside"
        outside.mkdir()
        # Symlink attack: link inside repo pointing outside
        (repo_dir / "link").symlink_to(outside)
        with pytest.raises(ValueError, match="escapes sandbox workspace"):
            _safe_repo_path(repo_dir, "link/file.txt")


class TestExtractChangesSummary:
    """Tests for _extract_changes_summary."""

    def test_extract_changes_summary_git_section(self, executor: SandboxExecutor) -> None:
        """Extracts git status/diff section from output."""
        output = """=== Step: setup ===
pwd
=== Step: impl_1 ===
git status
 M file1.py
?? file2.py
git diff --stat
 1 file changed, 5 insertions(+), 2 deletions(-)
=== Step: validate ===
pytest
=== Sandbox Execution Completed ==="""
        summary = executor._extract_changes_summary(output, Path("/tmp"))
        assert "git status" in summary
        assert "file1.py" in summary

    def test_extract_changes_summary_file_ops(self, executor: SandboxExecutor) -> None:
        """Fallback: extracts file operation lines."""
        output = """Creating file1.py
Modifying file2.py
Deleting file3.py
Some other line"""
        summary = executor._extract_changes_summary(output, Path("/tmp"))
        assert "Creating file1.py" in summary
        assert "Modifying file2.py" in summary

    def test_extract_changes_summary_fallback(self, executor: SandboxExecutor) -> None:
        """Fallback message when nothing found."""
        output = "random output"
        summary = executor._extract_changes_summary(output, Path("/tmp"))
        assert "Execution completed" in summary


class TestCleanupSandbox:
    """Tests for _cleanup_sandbox."""

    async def test_cleanup_sandbox_removes_dir(
        self, executor: SandboxExecutor, tmp_path: Path
    ) -> None:
        """Removes sandbox directory."""
        sandbox_dir = tmp_path / "exec_test"
        sandbox_dir.mkdir()
        (sandbox_dir / "file.txt").write_text("x")

        await executor._cleanup_sandbox(sandbox_dir)

        assert not sandbox_dir.exists()

    async def test_cleanup_sandbox_swallows_error(self, executor: SandboxExecutor) -> None:
        """Swallows exceptions during cleanup."""
        await executor._cleanup_sandbox(Path("/nonexistent/should/not/fail"))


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
            patch.object(executor, "_prepare_sandbox", AsyncMock()) as mock_prep,
            patch.object(
                executor,
                "_run_in_sandbox",
                AsyncMock(return_value=ExecutionResult(success=True, output="ok")),
            ) as mock_run,
            patch.object(executor, "_cleanup_sandbox", AsyncMock()) as mock_clean,
        ):
            result = await executor.execute(proposal, sample_state, dry_run=False)

        assert result.success is True
        mock_prep.assert_awaited_once()
        mock_run.assert_awaited_once()
        mock_clean.assert_awaited_once()

    async def test_execute_failure_cleans_up(
        self, executor: SandboxExecutor, proposal: SolutionProposal, sample_state: OrchestraState
    ) -> None:
        """On exception, returns error result and cleans up if not KEEP_ON_FAILURE."""
        with (
            patch.object(executor, "_prepare_sandbox", AsyncMock(side_effect=RuntimeError("boom"))),
            patch.object(executor, "_cleanup_sandbox", AsyncMock()) as mock_clean,
            patch("src.orchestra.sandbox.executor.settings.SANDBOX_KEEP_ON_FAILURE", False),
        ):
            result = await executor.execute(proposal, sample_state, dry_run=False)

        assert result.success is False
        assert "boom" in result.error
        mock_clean.assert_awaited_once()

    async def test_execute_keep_on_failure(
        self, executor: SandboxExecutor, proposal: SolutionProposal, sample_state: OrchestraState
    ) -> None:
        """On exception with KEEP_ON_FAILURE, does not clean up."""
        with (
            patch.object(executor, "_prepare_sandbox", AsyncMock(side_effect=RuntimeError("boom"))),
            patch.object(executor, "_cleanup_sandbox", AsyncMock()) as mock_clean,
            patch("src.orchestra.sandbox.executor.settings.SANDBOX_KEEP_ON_FAILURE", True),
        ):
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

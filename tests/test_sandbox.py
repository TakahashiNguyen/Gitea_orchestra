"""
Tests for sandbox module.
"""

import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.orchestra.sandbox.executor import SandboxExecutor as BaseSandboxExecutor
from src.orchestra.sandbox.main_executor import SandboxExecutor
from src.orchestra.sandbox.plan import ExecutionPlanGenerator
from src.orchestra.sandbox.script_generator import ExecutionScriptGenerator
from src.orchestra.sandbox.runner import SandboxRunner
from src.orchestra.sandbox.cleanup import SandboxCleanup
from src.orchestra.state.agent_role import AgentRole
from src.orchestra.state.orchestra_state import OrchestraState
from src.orchestra.state.solution_proposal import SolutionProposal
from src.webhook.models import IssuesPayload, Issue, Repository, User, Label


class TestExecutionPlanGenerator:
    """Tests for ExecutionPlanGenerator."""

    @pytest.fixture
    def generator(self):
        """Create an ExecutionPlanGenerator instance."""
        return ExecutionPlanGenerator()

    @pytest.fixture
    def sample_proposal(self):
        """Create a sample proposal."""
        return SolutionProposal(
            index=0,
            title="Test Proposal",
            description="A test proposal",
            pros=["Pro 1"],
            cons=["Con 1"],
            risks=["Risk 1"],
            estimated_effort="1 week",
            agent_contributions={"architect": "Design system", "coder": "Implement API"},
            implementation_plan=["Setup environment", "Implement API", "Write tests", "Validate"],
        )

    def test_generate_plan(self, generator, sample_proposal):
        """Test generating execution plan from proposal."""
        plan = generator.generate(sample_proposal, None)

        assert isinstance(plan, list)
        assert len(plan) > 0
        assert all("step" in step for step in plan)

    def test_step_to_commands(self, generator, sample_proposal):
        """Test converting step to shell commands."""
        commands = generator._step_to_commands("Create file", sample_proposal)

        assert isinstance(commands, list)
        assert any("Create file" in cmd for cmd in commands)


class TestExecutionScriptGenerator:
    """Tests for ExecutionScriptGenerator."""

    @pytest.fixture
    def generator(self):
        """Create an ExecutionScriptGenerator instance."""
        return ExecutionScriptGenerator()

    @pytest.fixture
    def sample_proposal(self):
        """Create a sample proposal."""
        return SolutionProposal(
            index=0,
            title="Test Proposal",
            description="A test proposal",
            pros=["Pro 1"],
            cons=["Con 1"],
            risks=["Risk 1"],
            estimated_effort="1 week",
            agent_contributions={"architect": "Design system", "coder": "Implement API"},
            implementation_plan=["Setup environment", "Implement API", "Write tests", "Validate"],
        )

    @pytest.fixture
    def sample_state(self):
        """Create a sample state."""
        return MagicMock()

    def test_generate_script(self, generator, sample_proposal, sample_state):
        """Test generating execution script."""
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_path = Path(tmpdir) / "repo"
            repo_path.mkdir()

            script = generator.generate(sample_proposal, sample_state, repo_path, dry_run=False)

            assert isinstance(script, str)
            assert "#!/bin/bash" in script
            assert "set -euo pipefail" in script
            assert "Setup environment" in script

    def test_generate_dry_run_script(self, generator, sample_proposal, sample_state):
        """Test generating dry-run script."""
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_path = Path(tmpdir) / "repo"
            repo_path.mkdir()

            script = generator.generate(sample_proposal, sample_state, repo_path, dry_run=True)

            assert isinstance(script, str)
            assert "#!/bin/bash" in script
            assert "DRY-RUN" in script


class TestSandboxRunner:
    """Tests for SandboxRunner."""

    @pytest.fixture
    def runner(self):
        """Create a SandboxRunner instance."""
        return SandboxRunner()

    @pytest.mark.asyncio
    async def test_runner_run_success(self, runner):
        """Test runner run success."""
        with tempfile.TemporaryDirectory() as tmpdir:
            sandbox_dir = Path(tmpdir)
            script_name = "test.sh"
            script_path = sandbox_dir / script_name
            script_path.write_text("#!/bin/bash\necho hello")
            script_path.chmod(0o755)

            with patch(
                "src.orchestra.sandbox.runner.asyncio.create_subprocess_exec",
                new_callable=AsyncMock,
            ) as mock_subprocess:
                mock_process = AsyncMock()
                mock_process.returncode = 0
                mock_process.communicate = AsyncMock(return_value=(b"hello\n", b""))
                mock_subprocess.return_value = mock_process

                result = await runner.run(sandbox_dir, script_name, dry_run=False)

                assert result.success is True
                assert "hello" in result.output
                mock_subprocess.assert_called()

    @pytest.mark.asyncio
    async def test_runner_run_dry_run(self, runner):
        """Test runner run in dry-run mode."""
        with tempfile.TemporaryDirectory() as tmpdir:
            sandbox_dir = Path(tmpdir)
            script_name = "test.sh"
            script_path = sandbox_dir / script_name
            script_path.write_text("#!/bin/bash\necho hello")

            with patch(
                "src.orchestra.sandbox.runner.asyncio.create_subprocess_exec",
                new_callable=AsyncMock,
            ) as mock_subprocess:
                mock_process = AsyncMock()
                mock_process.returncode = 0
                mock_process.communicate = AsyncMock(return_value=(b"hello\n", b""))
                mock_subprocess.return_value = mock_process

                result = await runner.run(sandbox_dir, script_name, dry_run=True)

                assert result.success is True
                assert result.dry_run is True
                assert "hello" in result.output


class TestSandboxExecutor:
    """Tests for SandboxExecutor (main composed executor)."""

    @pytest.fixture
    def executor(self):
        """Create a SandboxExecutor instance."""
        return SandboxExecutor()

    @pytest.fixture
    def sample_user(self):
        """Create a sample user."""
        return User(
            id=1,
            login="testuser",
            full_name=None,
            email=None,
            avatar_url=None,
            html_url="http://example.com/testuser",
            type="User",
            site_admin=False,
        )

    @pytest.fixture
    def sample_repo(self, sample_user):
        """Create a sample repository."""
        return Repository(
            id=1,
            name="test-repo",
            full_name="user/repo",
            description=None,
            private=False,
            html_url="http://example.com/user/repo",
            clone_url="http://example.com/user/repo.git",
            ssh_url="git@example.com:user/repo.git",
            default_branch="main",
            owner=sample_user,
            created_at="2024-01-01T00:00:00Z",
            updated_at="2024-01-01T00:00:00Z",
            language="Python",
        )

    @pytest.fixture
    def sample_issue(self, sample_user, sample_repo):
        """Create a sample issue."""
        return Issue(
            id=1,
            number=1,
            title="Test Issue",
            body="Test body",
            state="open",
            labels=[],
            assignee=None,
            assignees=[],
            milestone=None,
            comments=0,
            created_at="2024-01-01T00:00:00Z",
            updated_at="2024-01-01T00:00:00Z",
            closed_at=None,
            author=sample_user,
            repository=sample_repo,
            html_url="http://example.com/user/repo/issues/1",
        )

    @pytest.fixture
    def sample_proposal(self):
        """Create a sample proposal."""
        return SolutionProposal(
            index=0,
            title="Test Proposal",
            description="A test proposal",
            pros=["Pro 1"],
            cons=["Con 1"],
            risks=["Risk 1"],
            estimated_effort="1 week",
            agent_contributions={"architect": "Design system", "coder": "Implement API"},
            implementation_plan=["Setup environment", "Implement API", "Write tests", "Validate"],
        )

    @pytest.fixture
    def sample_state(self, sample_issue, sample_repo, sample_user):
        """Create a sample orchestra state."""
        return OrchestraState(
            delivery_id="test-123",
            event_type="issues",
            trigger_command="/orchestra architect design system",
            trigger_type="slash_command",
            payload=IssuesPayload(
                action="opened",
                issue=sample_issue,
                repository=sample_repo,
                sender=sample_user,
            ),
            repository={"id": 1, "name": "test-repo", "full_name": "user/repo"},
            issue={"id": 1, "number": 1, "title": "Test Issue"},
            sender={"id": 1, "login": "testuser"},
        )

    @pytest.mark.asyncio
    async def test_executor_execute(self, executor, sample_proposal, sample_state):
        """Test executing a proposal."""
        with patch.object(
            executor.base_executor, "_prepare_sandbox", new_callable=AsyncMock
        ) as mock_prepare:
            with patch.object(
                executor.plan_generator, "generate", return_value=[{"step": "test"}]
            ) as mock_generate:
                with patch.object(
                    executor.script_generator, "generate", return_value="#!/bin/bash\necho test"
                ) as mock_script:
                    with patch.object(executor.runner, "run", new_callable=AsyncMock) as mock_run:
                        with patch.object(
                            executor.cleanup, "cleanup", new_callable=AsyncMock
                        ) as mock_cleanup:
                            mock_run.return_value = MagicMock(
                                success=True, output="output", error=None
                            )

                            result = await executor.execute(
                                sample_proposal, sample_state, dry_run=False
                            )

                            assert result.success is True
                            assert result.output == "output"
                            mock_prepare.assert_called_once()
                            mock_generate.assert_called_once()
                            mock_script.assert_called_once()
                            mock_run.assert_called_once()
                            mock_cleanup.assert_called_once()

    @pytest.mark.asyncio
    async def test_executor_execute_failure(self, executor, sample_proposal, sample_state):
        """Test executing a proposal with failure."""
        with patch.object(
            executor.base_executor, "_prepare_sandbox", new_callable=AsyncMock
        ) as mock_prepare:
            with patch.object(
                executor.plan_generator, "generate", return_value=[{"step": "test"}]
            ) as mock_generate:
                with patch.object(
                    executor.script_generator, "generate", return_value="#!/bin/bash\necho test"
                ) as mock_script:
                    with patch.object(executor.runner, "run", new_callable=AsyncMock) as mock_run:
                        with patch.object(
                            executor.cleanup, "cleanup", new_callable=AsyncMock
                        ) as mock_cleanup:
                            mock_run.return_value = MagicMock(
                                success=False, output="", error="error"
                            )

                            result = await executor.execute(
                                sample_proposal, sample_state, dry_run=False
                            )

                            assert result.success is False
                            assert result.error == "error"
                            mock_prepare.assert_called_once()
                            mock_generate.assert_called_once()
                            mock_script.assert_called_once()
                            mock_run.assert_called_once()
                            mock_cleanup.assert_called_once()


class TestSandboxCleanup:
    """Tests for SandboxCleanup."""

    @pytest.fixture
    def cleanup(self):
        """Create a SandboxCleanup instance."""
        return SandboxCleanup()

    @pytest.mark.asyncio
    async def test_cleanup_on_success(self, cleanup):
        """Test cleanup on success removes sandbox."""
        with tempfile.TemporaryDirectory() as tmpdir:
            sandbox_dir = Path(tmpdir) / "sandbox"
            sandbox_dir.mkdir()
            (sandbox_dir / "test.txt").write_text("test")

            await cleanup.cleanup(sandbox_dir, success=True)

            assert not sandbox_dir.exists()

    @pytest.mark.asyncio
    async def test_cleanup_on_failure_keep(self, cleanup):
        """Test cleanup on failure keeps sandbox when configured."""
        with tempfile.TemporaryDirectory() as tmpdir:
            sandbox_dir = Path(tmpdir) / "sandbox"
            sandbox_dir.mkdir()
            (sandbox_dir / "test.txt").write_text("test")

            # Temporarily set keep_on_failure to True
            cleanup.keep_on_failure = True
            await cleanup.cleanup(sandbox_dir, success=False)

            assert sandbox_dir.exists()

    @pytest.mark.asyncio
    async def test_cleanup_on_failure_remove(self, cleanup):
        """Test cleanup on failure removes sandbox when not configured to keep."""
        with tempfile.TemporaryDirectory() as tmpdir:
            sandbox_dir = Path(tmpdir) / "sandbox"
            sandbox_dir.mkdir()
            (sandbox_dir / "test.txt").write_text("test")

            # Ensure keep_on_failure is False
            cleanup.keep_on_failure = False
            await cleanup.cleanup(sandbox_dir, success=False)

            assert not sandbox_dir.exists()

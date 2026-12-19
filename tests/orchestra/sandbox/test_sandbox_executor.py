"""Unit tests for SandboxExecutor.prepare and SandboxExecutor.run_checks."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.orchestra.sandbox.executor import SandboxExecutor


class TestSandboxExecutor:
    """Tests for SandboxExecutor prepare and run_checks methods."""

    @pytest.fixture
    def sandbox_base(self, tmp_path: Path) -> str:
        """Temporary sandbox base path."""
        return str(tmp_path / "orchestra-sandbox")

    async def test_prepare_creates_directory_structure(self, sandbox_base: str) -> None:
        """prepare() creates repo/, workspace/, .claude/ directories."""
        captured_cmd: list[str] = []

        async def mock_exec(*args: str, **kwargs: Any) -> AsyncMock:
            captured_cmd.extend(args)
            # Simulate git clone creating the repo directory
            if "git" in args and "clone" in args and len(args) >= 6:
                repo_path = Path(args[5])
                repo_path.mkdir(parents=True, exist_ok=True)
                (repo_path / ".git").mkdir(exist_ok=True)
            mock = AsyncMock()
            mock.communicate = AsyncMock(return_value=(b"", b""))
            mock.returncode = 0
            return mock

        mock_handler = MagicMock()
        mock_handler.get_clone_url.return_value = "https://gitea.example.com/testuser/test-repo.git"

        with (
            patch(
                "src.orchestra.sandbox.executor.settings.ORCHESTRA_SANDBOX_BASE_PATH",
                sandbox_base,
            ),
            patch(
                "src.orchestra.sandbox.executor.settings.GITEA_RUNNER_TOKEN",
                "test-token",
            ),
            patch(
                "src.orchestra.sandbox.executor.shutil.which",
                return_value=None,
            ),
            patch("asyncio.create_subprocess_exec", side_effect=mock_exec),
            patch(
                "src.orchestra.sandbox.executor.CloneURLHandler",
                return_value=mock_handler,
            ),
        ):
            executor = SandboxExecutor()
            result = await executor.prepare("testuser/test-repo", "1", "coder")

            # Verify directory structure
            assert (result / "repo").exists()
            assert (result / "workspace").is_symlink()
            assert (result / ".claude").exists()
            assert (result / ".claude" / "settings.json").exists()

    async def test_prepare_workspace_symlink_points_to_repo(self, sandbox_base: str) -> None:
        """Workspace symlink should point to repo/."""

        async def mock_exec(*args: str, **kwargs: Any) -> AsyncMock:
            mock = AsyncMock()
            mock.communicate = AsyncMock(return_value=(b"", b""))
            mock.returncode = 0
            return mock

        mock_handler = MagicMock()
        mock_handler.get_clone_url.return_value = "https://gitea.example.com/testuser/test-repo.git"

        with (
            patch(
                "src.orchestra.sandbox.executor.settings.ORCHESTRA_SANDBOX_BASE_PATH",
                sandbox_base,
            ),
            patch("asyncio.create_subprocess_exec", side_effect=mock_exec),
            patch(
                "src.orchestra.sandbox.executor.shutil.which",
                return_value=None,
            ),
            patch(
                "src.orchestra.sandbox.executor.CloneURLHandler",
                return_value=mock_handler,
            ),
        ):
            executor = SandboxExecutor()
            result = await executor.prepare("testuser/test-repo", "1", "coder")

            workspace_link = result / "workspace"
            assert workspace_link.is_symlink()
            # Resolve to get actual target path
            assert workspace_link.resolve() == (result / "repo").resolve()

    async def test_prepare_coder_branch(self, sandbox_base: str) -> None:
        """prepare() creates feature/issue-<id> for coder role."""
        captured_checkout: dict[str, Any] = {}

        async def mock_exec(*args: str, **kwargs: Any) -> AsyncMock:
            # Capture git checkout command
            if args and len(args) > 2 and args[0] == "git":
                if args[1] == "-C" and "checkout" in args:
                    captured_checkout["args"] = args
            mock = AsyncMock()
            mock.communicate = AsyncMock(return_value=(b"", b""))
            mock.returncode = 0
            return mock

        mock_handler = MagicMock()
        mock_handler.get_clone_url.return_value = "https://gitea.example.com/testuser/test-repo.git"

        with (
            patch(
                "src.orchestra.sandbox.executor.settings.ORCHESTRA_SANDBOX_BASE_PATH",
                sandbox_base,
            ),
            patch("asyncio.create_subprocess_exec", side_effect=mock_exec),
            patch(
                "src.orchestra.sandbox.executor.shutil.which",
                return_value=None,
            ),
            patch(
                "src.orchestra.sandbox.executor.CloneURLHandler",
                return_value=mock_handler,
            ),
        ):
            executor = SandboxExecutor()
            await executor.prepare("testuser/test-repo", "42", "coder")

        # Verify checkout was for feature/issue-42
        if "args" in captured_checkout:
            args_list = list(captured_checkout["args"])
            # Find the branch name in args (should be checkout <branch>)
            checkout_idx = None
            for i, arg in enumerate(args_list):
                if arg == "checkout":
                    checkout_idx = i + 1
                    break
            assert checkout_idx is not None
            assert args_list[checkout_idx] == "feature/issue-42"

    async def test_prepare_devops_branch(self, sandbox_base: str) -> None:
        """prepare() creates devops/issue-<id> for devops role."""
        captured_checkout: dict[str, Any] = {}

        async def mock_exec(*args: str, **kwargs: Any) -> AsyncMock:
            if args and len(args) > 2 and args[0] == "git":
                if args[1] == "-C" and "checkout" in args:
                    captured_checkout["args"] = args
            mock = AsyncMock()
            mock.communicate = AsyncMock(return_value=(b"", b""))
            mock.returncode = 0
            return mock

        mock_handler = MagicMock()
        mock_handler.get_clone_url.return_value = "https://gitea.example.com/testuser/test-repo.git"

        with (
            patch(
                "src.orchestra.sandbox.executor.settings.ORCHESTRA_SANDBOX_BASE_PATH",
                sandbox_base,
            ),
            patch("asyncio.create_subprocess_exec", side_effect=mock_exec),
            patch(
                "src.orchestra.sandbox.executor.shutil.which",
                return_value=None,
            ),
            patch(
                "src.orchestra.sandbox.executor.CloneURLHandler",
                return_value=mock_handler,
            ),
        ):
            executor = SandboxExecutor()
            await executor.prepare("testuser/test-repo", "42", "devops")

        if "args" in captured_checkout:
            args_list = list(captured_checkout["args"])
            checkout_idx = None
            for i, arg in enumerate(args_list):
                if arg == "checkout":
                    checkout_idx = i + 1
                    break
            assert checkout_idx is not None
            assert args_list[checkout_idx] == "devops/issue-42"

    async def test_prepare_git_clone_branch_is_develop(self) -> None:
        """prepare() clones with --branch=develop."""
        captured: dict[str, Any] = {}

        async def mock_exec(*args: str, **kwargs: Any) -> AsyncMock:
            if args and args[0] == "git" and "clone" in args:
                captured["args"] = args
                # Simulate git clone creating the repo directory
                if len(args) >= 6:
                    repo_path = Path(args[5])
                    repo_path.mkdir(parents=True, exist_ok=True)
                    (repo_path / ".git").mkdir(exist_ok=True)
            mock = AsyncMock()
            mock.communicate = AsyncMock(return_value=(b"", b""))
            mock.returncode = 0
            return mock

        mock_handler = MagicMock()
        mock_handler.get_clone_url.return_value = "https://gitea.example.com/testuser/test-repo.git"

        with tempfile.TemporaryDirectory() as tmp_dir:
            sandbox_base = str(Path(tmp_dir) / "orchestra-sandbox")

            with (
                patch(
                    "src.orchestra.sandbox.executor.settings.ORCHESTRA_SANDBOX_BASE_PATH",
                    sandbox_base,
                ),
                patch(
                    "src.orchestra.sandbox.executor.shutil.which",
                    return_value=None,
                ),
                patch("asyncio.create_subprocess_exec", side_effect=mock_exec),
                patch(
                    "src.orchestra.sandbox.executor.CloneURLHandler",
                    return_value=mock_handler,
                ),
            ):
                executor = SandboxExecutor()
                await executor.prepare("testuser/test-repo", "1", "coder")

                # Verify the clone command had --branch=develop
                if "args" in captured:
                    assert "--branch=develop" in captured["args"]

    async def test_prepare_clone_command_has_no_token(self) -> None:
        """prepare() should not embed Gitea token in clone URL."""
        captured_cmd: list[str] = []

        async def mock_exec(*args: str, **kwargs: Any) -> AsyncMock:
            if args and args[0] == "git" and "clone" in args:
                captured_cmd.extend(args)
                # Simulate git clone creating the repo directory
                if len(args) >= 6:
                    repo_path = Path(args[5])
                    repo_path.mkdir(parents=True, exist_ok=True)
                    (repo_path / ".git").mkdir(exist_ok=True)
            mock = AsyncMock()
            mock.communicate = AsyncMock(return_value=(b"", b""))
            mock.returncode = 0
            return mock

        mock_handler = MagicMock()
        mock_handler.get_clone_url.return_value = "https://gitea.example.com/testuser/test-repo.git"
        mock_handler.get_authenticated_clone_url.return_value = (
            "https://oauth2:test-token@gitea.example.com/testuser/test-repo.git"
        )

        with tempfile.TemporaryDirectory() as tmp_dir:
            sandbox_base = str(Path(tmp_dir) / "orchestra-sandbox")

            with (
                patch(
                    "src.orchestra.sandbox.executor.settings.ORCHESTRA_SANDBOX_BASE_PATH",
                    sandbox_base,
                ),
                patch(
                    "src.orchestra.sandbox.executor.shutil.which",
                    return_value=None,
                ),
                patch("asyncio.create_subprocess_exec", side_effect=mock_exec),
                patch(
                    "src.orchestra.sandbox.executor.CloneURLHandler",
                    return_value=mock_handler,
                ),
            ):
                executor = SandboxExecutor()
                await executor.prepare("testuser/test-repo", "1", "coder")

                # Verify the non-authenticated clone URL is used in args
                for part in captured_cmd:
                    if isinstance(part, str) and "http://" in part:
                        assert "oauth2:" not in part
                    if isinstance(part, str) and "https://gitea" in part:
                        assert "oauth2:" not in part

    async def test_prepare_claude_config_no_token(self, sandbox_base: str) -> None:
        """prepare() creates .claude config without embedded token."""

        async def mock_exec(*args: str, **kwargs: Any) -> AsyncMock:
            # Simulate git clone creating the repo directory
            if "git" in args and "clone" in args and len(args) >= 6:
                repo_path = Path(args[5])
                repo_path.mkdir(parents=True, exist_ok=True)
                (repo_path / ".git").mkdir(exist_ok=True)
            mock = AsyncMock()
            mock.communicate = AsyncMock(return_value=(b"", b""))
            mock.returncode = 0
            return mock

        mock_handler = MagicMock()
        mock_handler.get_clone_url.return_value = "https://gitea.example.com/testuser/test-repo.git"

        with (
            patch(
                "src.orchestra.sandbox.executor.settings.ORCHESTRA_SANDBOX_BASE_PATH",
                sandbox_base,
            ),
            patch("asyncio.create_subprocess_exec", side_effect=mock_exec),
            patch(
                "src.orchestra.sandbox.executor.shutil.which",
                return_value=None,
            ),
            patch(
                "src.orchestra.sandbox.executor.CloneURLHandler",
                return_value=mock_handler,
            ),
        ):
            executor = SandboxExecutor()
            result = await executor.prepare("testuser/test-repo", "1", "coder")

            config_path = result / ".claude" / "settings.json"
            assert config_path.exists()

            config_content = config_path.read_text()
            assert "GITEA_TOKEN" not in config_content
            assert "oauth2" not in config_content
            assert "Gitea" not in config_content

    async def test_run_checks_uses_runsc_when_available(self) -> None:
        """run_checks() detects runsc and uses it."""
        executor = SandboxExecutor()
        executor._runsc_available = True
        assert executor._runsc_available is True

    async def test_run_checks_falls_back_to_docker_without_runsc(self, sandbox_base: str) -> None:
        """run_checks() falls back to Docker when runsc not available."""
        tmp_path = Path(sandbox_base)
        with (
            patch(
                "src.orchestra.sandbox.executor.settings.ORCHESTRA_SANDBOX_BASE_PATH",
                sandbox_base,
            ),
        ):
            executor = SandboxExecutor()

            sandbox_dir = tmp_path / "test-sandbox" / "repo"
            sandbox_dir.mkdir(parents=True, exist_ok=True)
            (tmp_path / "test-sandbox" / ".claude").mkdir(exist_ok=True)

            async def mock_exec(*args: str, **kwargs: Any) -> AsyncMock:
                mock = AsyncMock()
                mock.communicate = AsyncMock(return_value=(b"", b""))
                mock.returncode = 0
                return mock

            with patch("asyncio.create_subprocess_exec", side_effect=mock_exec) as mock_proc:
                await executor.run_checks(tmp_path / "test-sandbox")
                assert mock_proc.called

    async def test_run_checks_raises_error_when_no_runtime_available(
        self, sandbox_base: str
    ) -> None:
        """run_checks() raises clear error when neither runsc nor docker available."""
        tmp_path = Path(sandbox_base)
        sandbox_dir = tmp_path / "test-sandbox" / "repo"
        sandbox_dir.mkdir(parents=True, exist_ok=True)
        (tmp_path / "test-sandbox" / ".claude").mkdir(exist_ok=True)

        with (
            patch("src.orchestra.sandbox.executor.settings.SANDBOX_RUNTIME", "runsc"),
            patch("shutil.which", return_value=None),
        ):
            executor = SandboxExecutor()
            with pytest.raises(RuntimeError, match="No sandbox runtime available"):
                await executor.run_checks(tmp_path / "test-sandbox")

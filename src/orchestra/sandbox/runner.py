"""Sandbox Runner.

Runs execution scripts in gVisor sandbox.
All classes and functions use strict typing with full type annotations and Google-style docstrings.
"""

from __future__ import annotations

import asyncio
import shutil
import time
from typing import TYPE_CHECKING

from src.config import settings
from src.observability.logging import get_logger
from src.orchestra.state.execution_result import ExecutionResult

if TYPE_CHECKING:
    from pathlib import Path

logger = get_logger(__name__)

# Constants
_MAX_SUMMARY_LINES_BEFORE_BREAK: int = 5


class SandboxRunner:
    """Runs execution scripts in gVisor sandbox.

    Attributes:
        runsc_path: Path to runsc binary.
        default_timeout: Default execution timeout in seconds.
        default_memory: Default memory limit for sandbox.
        default_cpus: Default CPU limit for sandbox.
    """

    def __init__(self) -> None:
        """Initialize the sandbox runner with settings from config."""
        self.runsc_path: str = shutil.which("runsc") or "/usr/local/bin/runsc"
        self.default_timeout: int = settings.SANDBOX_TIMEOUT
        self.default_memory: str = settings.SANDBOX_MEMORY
        self.default_cpus: float = settings.SANDBOX_CPUS

    async def run(
        self,
        sandbox_dir: Path,
        script_name: str,
        dry_run: bool = False,
    ) -> ExecutionResult:
        """Run the execution script in gVisor sandbox or directly for dry-run.

        Args:
            sandbox_dir: Sandbox workspace directory.
            script_name: Name of the script to execute.
            dry_run: Whether this is a dry run.

        Returns:
            ExecutionResult with outcome.
        """
        if dry_run:
            return await self._run_dry_run(sandbox_dir, script_name)

        return await self._run_production(sandbox_dir, script_name)

    async def _run_dry_run(self, sandbox_dir: Path, script_name: str) -> ExecutionResult:
        """Run script directly without sandbox for dry-run.

        Args:
            sandbox_dir: Sandbox workspace directory.
            script_name: Name of the script to execute.

        Returns:
            ExecutionResult with outcome.
        """
        start_time = time.time()
        script_path = sandbox_dir / script_name

        logger.info("Running dry-run (no sandbox)", script=script_name)
        try:
            proc = await asyncio.create_subprocess_exec(
                "/bin/bash",
                str(script_path),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
                cwd=str(sandbox_dir),
            )

            stdout, _ = await asyncio.wait_for(
                proc.communicate(),
                timeout=self.default_timeout,
            )
            output = stdout.decode("utf-8", errors="replace")
            execution_time = time.time() - start_time

            success = proc.returncode == 0
            error = None if success else f"Script exited with code {proc.returncode}"
            return ExecutionResult(
                success=success,
                output=output,
                error=error,
                execution_time_seconds=execution_time,
                dry_run=True,
            )
        except TimeoutError:
            execution_time = time.time() - start_time
            return ExecutionResult(
                success=False,
                output="",
                error=f"Dry-run timed out after {self.default_timeout}s",
                execution_time_seconds=execution_time,
                dry_run=True,
            )
        except Exception as e:
            execution_time = time.time() - start_time
            return ExecutionResult(
                success=False,
                output="",
                error=f"Dry-run failed: {e!s}",
                execution_time_seconds=execution_time,
                dry_run=True,
            )

    async def _run_production(self, sandbox_dir: Path, script_name: str) -> ExecutionResult:
        """Run script in gVisor sandbox for production.

        Args:
            sandbox_dir: Sandbox workspace directory.
            script_name: Name of the script to execute.

        Returns:
            ExecutionResult with outcome.
        """
        start_time = time.time()

        # runsc only accepts resource/network flags on `run` (OCI bundles). `do` is the
        # only form usable without building a bundle; it takes no memory/CPU limits.
        # shortcut: no per-sandbox CPU/memory limit, add when moving to OCI bundles.
        # --rootless avoids cgroup setup (unavailable in an unprivileged container) and
        # falls back to host networking; requires seccomp=unconfined on the container.
        runsc_cmd = [
            self.runsc_path,
            "--rootless=true",
            "--ignore-cgroups",
            "do",
            "-force-overlay=false",  # Persist script changes to sandbox_dir.
            f"-volume={sandbox_dir}:/workspace",
            "-cwd=/workspace",
            "--",
            "/bin/bash",
            f"/workspace/{script_name}",
        ]

        logger.info("Running in sandbox", command=" ".join(runsc_cmd[:10]) + "...")

        try:
            # Run with timeout
            proc = await asyncio.create_subprocess_exec(
                *runsc_cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
                cwd=str(sandbox_dir),
            )

            stdout, _ = await asyncio.wait_for(
                proc.communicate(),
                timeout=self.default_timeout,
            )
            output = stdout.decode("utf-8", errors="replace")
            execution_time = time.time() - start_time

            if proc.returncode == 0:
                # Extract changes summary
                changes_summary = self._extract_changes_summary(output, sandbox_dir)
                return ExecutionResult(
                    success=True,
                    output=output,
                    changes_summary=changes_summary,
                    execution_time_seconds=execution_time,
                    dry_run=False,
                )

            return ExecutionResult(
                success=False,
                output=output,
                error=f"Sandbox exited with code {proc.returncode}",
                execution_time_seconds=execution_time,
                dry_run=False,
            )

        except TimeoutError:
            execution_time = time.time() - start_time
            return ExecutionResult(
                success=False,
                output="",
                error=f"Sandbox execution timed out after {self.default_timeout}s",
                execution_time_seconds=execution_time,
                dry_run=False,
            )
        except Exception as e:
            execution_time = time.time() - start_time
            return ExecutionResult(
                success=False,
                output="",
                error=f"Sandbox execution failed: {e!s}",
                execution_time_seconds=execution_time,
                dry_run=False,
            )

    def _extract_changes_summary(self, output: str, _sandbox_dir: Path) -> str:
        """Extract a summary of changes from execution output.

        Args:
            output: Execution output string.
            _sandbox_dir: Sandbox workspace directory (unused).

        Returns:
            Summary of changes as string.
        """
        lines = output.split("\n")
        summary_lines: list[str] = []

        # Look for git status/diff output
        in_git_section = False
        for line in lines:
            if "git status" in line or "git diff" in line:
                in_git_section = True
            if in_git_section:
                summary_lines.append(line)
                if line.strip() == "" and len(summary_lines) > _MAX_SUMMARY_LINES_BEFORE_BREAK:
                    break

        if summary_lines:
            return "\n".join(summary_lines[:20])

        # Fallback: look for file operations
        file_ops = [
            log_line
            for log_line in lines
            if any(op in log_line for op in ["Creating", "Modifying", "Deleting", "Writing"])
        ]
        if file_ops:
            return "\n".join(file_ops[:10])

        return "Execution completed. Check full output for details."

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
        """Run the execution script in gVisor sandbox.

        Args:
            sandbox_dir: Sandbox workspace directory.
            script_name: Name of the script to execute.
            dry_run: Whether this is a dry run (script contains dry-run logic).

        Returns:
            ExecutionResult with outcome.
        """
        start_time = time.time()

        # Build runsc command - always use sandbox for consistency
        # Bind sandbox_dir to /workspace so /workspace/repo exists inside sandbox
        # This runsc version only supports minimal flags; omit resource limits
        runsc_cmd = [
            self.runsc_path,
            "run",
            f"--bind={sandbox_dir}:/workspace",
            "--",
            "/bin/bash",
            f"/workspace/{script_name}",
        ]

        logger.info("Running in sandbox", script=script_name, dry_run=dry_run)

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
                    dry_run=dry_run,
                )

            return ExecutionResult(
                success=False,
                output=output,
                error=f"Sandbox exited with code {proc.returncode}",
                execution_time_seconds=execution_time,
                dry_run=dry_run,
            )

        except TimeoutError:
            execution_time = time.time() - start_time
            return ExecutionResult(
                success=False,
                output="",
                error=f"Sandbox execution timed out after {self.default_timeout}s",
                execution_time_seconds=execution_time,
                dry_run=dry_run,
            )
        except Exception as e:
            execution_time = time.time() - start_time
            return ExecutionResult(
                success=False,
                output="",
                error=f"Sandbox execution failed: {e!s}",
                execution_time_seconds=execution_time,
                dry_run=dry_run,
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

"""Sandbox Runner.

Runs execution scripts in gVisor sandbox.
All classes and functions use strict typing with full type annotations and Google-style docstrings.
"""

from __future__ import annotations

import asyncio
import shutil
import time
from pathlib import Path

from src.config import settings
from src.observability.logging import get_logger
from src.orchestra.state.execution_result import ExecutionResult

logger = get_logger(__name__)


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
        start_time = time.time()

        script_path = sandbox_dir / script_name

        if dry_run:
            # For dry-run, just execute the script directly without runsc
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

                return ExecutionResult(
                    success=proc.returncode == 0,
                    output=output,
                    error=None if proc.returncode == 0 else f"Script exited with code {proc.returncode}",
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

        # Build runsc command for production run
        runsc_cmd = [
            self.runsc_path,
            "run",
            "--rootless",
            "--network=none",  # No network access
            f"--cpus={self.default_cpus}",
            f"--memory={self.default_memory}",
            "--tmpfs=/workspace:size=1G,exec,mode=755",
            f"--bind={sandbox_dir}:/workspace",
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
            else:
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

    def _extract_changes_summary(self, output: str, sandbox_dir: Path) -> str:
        """Extract a summary of changes from execution output.

        Args:
            output: Execution output string.
            sandbox_dir: Sandbox workspace directory.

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
                if line.strip() == "" and len(summary_lines) > 5:
                    break

        if summary_lines:
            return "\n".join(summary_lines[:20])

        # Fallback: look for file operations
        file_ops = [l for l in lines if any(op in l for op in ["Creating", "Modifying", "Deleting", "Writing"])]
        if file_ops:
            return "\n".join(file_ops[:10])

        return "Execution completed. Check full output for details."

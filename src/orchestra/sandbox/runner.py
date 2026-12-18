"""Sandbox Runner.

Runs execution scripts in a sandboxed environment.
All classes and functions use strict typing with full type annotations and Google-style docstrings.
"""

from __future__ import annotations

import asyncio
import shutil
import time
from typing import TYPE_CHECKING

from src.config import settings
from src.observability.logging import LoggingConfig
from src.orchestra.state.execution_result import ExecutionResult

if TYPE_CHECKING:
    from pathlib import Path

logger = LoggingConfig.get_logger(__name__)

# Constants
_MAX_SUMMARY_LINES_BEFORE_BREAK: int = 5


class SandboxRunner:
    """Runs execution scripts in a sandboxed environment.

    Current implementation: executes directly in the runner container
    (non-sandboxed) for e2e testing.
    TODO: Implement Docker-in-Docker sandbox with network isolation and
    resource limits.
    gVisor code path is preserved under src/orchestra/sandbox/gvisor_runner.py for future use.

    Attributes:
        runsc_path: Path to runsc binary (for gVisor configuration).
        default_timeout: Default execution timeout in seconds.
        default_memory: Default memory limit for sandbox (reserved).
        default_cpus: Default CPU limit for sandbox (reserved).
    """

    def __init__(self) -> None:
        """Initialize the sandbox runner with settings from config."""
        # Check if Docker is available for container-based sandbox
        self.docker_path: str = shutil.which("docker") or "/usr/local/bin/docker"

        # Track gVisor runner configuration (not used in current implementation)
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
        """Run the execution script in a sandboxed environment.

        Current implementation: simple subprocess execution (no real isolation).
        Future: Docker-in-Docker with --network=none, --read-only, resource limits.
        gVisor code is preserved in separate module for reference.

        Args:
            sandbox_dir: Sandbox workspace directory.
            script_name: Name of the script to execute.
            dry_run: Whether this is a dry run (script contains dry-run logic).

        Returns:
            ExecutionResult with outcome.
        """
        start_time = time.time()
        script_path = sandbox_dir / script_name

        logger.info(
            "Running execution script",
            script=script_name,
            sandbox=str(sandbox_dir),
            dry_run=dry_run,
        )

        try:
            # For now, execute directly in the runner container
            # TODO: Replace with Docker-in-Docker execution for proper isolation:
            """
            docker run --rm \
                --network=none \
                --read-only \
                --tmpfs=/workspace:size=1G,exec \
                -v {sandbox_dir}:/workspace:ro \
                gitea-orchestra-base:latest \
                /bin/bash /workspace/{script_name}
            """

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
                dry_run=dry_run,
            )
        except TimeoutError:
            execution_time = time.time() - start_time
            return ExecutionResult(
                success=False,
                output="",
                error=f"Script timed out after {self.default_timeout}s",
                execution_time_seconds=execution_time,
                dry_run=dry_run,
            )
        except Exception as e:
            execution_time = time.time() - start_time
            return ExecutionResult(
                success=False,
                output="",
                error=f"Script failed: {e!s}",
                execution_time_seconds=execution_time,
                dry_run=dry_run,
            )

    async def _run_production(
        self, sandbox_dir: Path, script_name: str, dry_run: bool = False
    ) -> ExecutionResult:
        """Run script in gVisor sandbox for production.

        Args:
            sandbox_dir: Sandbox workspace directory.
            script_name: Name of the script to execute.
            dry_run: Whether this is a dry run.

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
                    dry_run=dry_run,
                )

            return ExecutionResult(
                success=False,
                output=output,
                error=f"Script exited with code {proc.returncode}",
                execution_time_seconds=execution_time,
                dry_run=dry_run,
            )

        except TimeoutError:
            execution_time = time.time() - start_time
            return ExecutionResult(
                success=False,
                output="",
                error=f"Script execution timed out after {self.default_timeout}s",
                execution_time_seconds=execution_time,
                dry_run=dry_run,
            )
        except Exception as e:
            execution_time = time.time() - start_time
            return ExecutionResult(
                success=False,
                output="",
                error=f"Script execution failed: {e!s}",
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

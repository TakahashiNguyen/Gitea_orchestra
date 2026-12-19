"""Sandbox Cleanup.

Handles cleanup of sandbox directories, including TTL-based background cleanup.
All classes and functions use strict typing with full type annotations and Google-style docstrings.
"""

from __future__ import annotations

import asyncio
import contextlib
import shutil
import time
from typing import TYPE_CHECKING

from src.config import settings
from src.observability.logging import LoggingConfig

if TYPE_CHECKING:
    from pathlib import Path

from src.orchestra.constants import SANDBOX_BASE_PATH, SANDBOX_TTL_DAYS

logger = LoggingConfig.get_logger(__name__)

# TTL cleanup interval (1 hour)
_TTL_CLEANUP_INTERVAL_SECONDS: int = 3600


class SandboxCleanup:
    """Handles cleanup of sandbox directories.

    Attributes:
        keep_on_failure: Whether to keep sandbox on failure for debugging.
    """

    def __init__(self) -> None:
        """Initialize the sandbox cleanup handler."""
        self.keep_on_failure: bool = settings.SANDBOX_KEEP_ON_FAILURE
        self._ttl_task: asyncio.Task[None] | None = None

    async def cleanup(self, sandbox_dir: Path, success: bool = True) -> None:
        """Clean up sandbox directory.

        Args:
            sandbox_dir: Sandbox workspace directory.
            success: Whether the execution was successful.
        """
        if success and not self.keep_on_failure:
            await self._remove_directory(sandbox_dir)
        elif not success and self.keep_on_failure:
            logger.info("Keeping sandbox for debugging", path=str(sandbox_dir))
        else:
            await self._remove_directory(sandbox_dir)

    async def _remove_directory(self, sandbox_dir: Path) -> None:
        """Remove sandbox directory.

        Args:
            sandbox_dir: Sandbox workspace directory to remove.
        """
        try:
            if sandbox_dir.exists():
                shutil.rmtree(sandbox_dir)
                logger.debug("Cleaned up sandbox", path=str(sandbox_dir))
        except Exception as e:
            logger.warning("Failed to cleanup sandbox", path=str(sandbox_dir), error=str(e))

    async def cleanup_expired_sandboxes(
        self, base_path: Path | None = None, ttl_days: int | None = None
    ) -> int:
        """Remove sandbox directories older than the TTL.

        Iterates over sandbox dirs under ``base_path`` (default: SANDBOX_BASE_PATH
        from constants) and removes those whose mtime is older than ``ttl_days``
        (default: SANDBOX_TTL_DAYS from constants).

        Args:
            base_path: Root directory containing sandbox dirs.
            ttl_days: Max age in days for sandbox dirs.

        Returns:
            Number of sandbox directories removed.
        """
        if base_path is None:
            base_path = SANDBOX_BASE_PATH
        if ttl_days is None:
            ttl_days = SANDBOX_TTL_DAYS

        if not base_path.exists():
            return 0

        cutoff = time.time() - (ttl_days * 86400)
        removed = 0

        for sandbox_dir in base_path.iterdir():
            if not sandbox_dir.is_dir():
                continue
            try:
                mtime = sandbox_dir.stat().st_mtime
            except OSError as e:
                logger.warning("Could not stat sandbox dir", path=str(sandbox_dir), error=str(e))
                continue
            if mtime < cutoff:
                logger.info(
                    "Removing expired sandbox",
                    path=str(sandbox_dir),
                    age_days=round((time.time() - mtime) / 86400, 1),
                )
                try:
                    shutil.rmtree(sandbox_dir)
                    removed += 1
                except Exception as e:
                    logger.warning(
                        "Failed to remove expired sandbox", path=str(sandbox_dir), error=str(e)
                    )
        return removed

    def start_ttl_cleanup_job(self, base_path: Path | None = None) -> asyncio.Task[None]:
        """Start a background job that periodically removes expired sandboxes.

        The job runs every hour and removes sandbox dirs older than
        SANDBOX_TTL_DAYS. Safe to call multiple times; only one task runs.

        Args:
            base_path: Root directory containing sandbox dirs.

        Returns:
            The running background asyncio task.
        """
        if self._ttl_task is not None and not self._ttl_task.done():
            return self._ttl_task

        self._ttl_task = asyncio.create_task(self._ttl_cleanup_loop(base_path))
        logger.info("Started TTL sandbox cleanup job")
        return self._ttl_task

    async def stop_ttl_cleanup_job(self) -> None:
        """Stop the background TTL cleanup job if running."""
        if self._ttl_task is not None and not self._ttl_task.done():
            self._ttl_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._ttl_task
            logger.info("Stopped TTL sandbox cleanup job")
        self._ttl_task = None

    async def _ttl_cleanup_loop(self, base_path: Path | None) -> None:
        """Periodically remove expired sandbox directories."""
        while True:
            try:
                removed = await self.cleanup_expired_sandboxes(base_path)
                if removed:
                    logger.info("TTL cleanup removed sandboxes", count=removed)
            except Exception as e:
                logger.warning("TTL cleanup failed", error=str(e))
            await asyncio.sleep(_TTL_CLEANUP_INTERVAL_SECONDS)

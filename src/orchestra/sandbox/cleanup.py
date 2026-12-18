"""Sandbox Cleanup.

Handles cleanup of sandbox directories.
All classes and functions use strict typing with full type annotations and Google-style docstrings.
"""

from __future__ import annotations

import shutil
from typing import TYPE_CHECKING

from src.config import settings
from src.observability.logging import LoggingConfig

if TYPE_CHECKING:
    from pathlib import Path

logger = LoggingConfig.get_logger(__name__)


class SandboxCleanup:
    """Handles cleanup of sandbox directories.

    Attributes:
        keep_on_failure: Whether to keep sandbox on failure for debugging.
    """

    def __init__(self) -> None:
        """Initialize the sandbox cleanup handler."""
        self.keep_on_failure: bool = settings.SANDBOX_KEEP_ON_FAILURE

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

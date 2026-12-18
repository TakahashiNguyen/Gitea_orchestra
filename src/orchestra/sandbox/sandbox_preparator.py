"""Sandbox Preparator.

Prepares sandbox environment with repository clone and branch checkout.
All classes use strict typing with full type annotations and Google-style docstrings.
"""

from __future__ import annotations

import asyncio
import uuid
from typing import TYPE_CHECKING

from src.observability.logging import LoggingConfig

if TYPE_CHECKING:
    from pathlib import Path

    from src.orchestra.sandbox.branch_resolver import BranchResolver
    from src.orchestra.sandbox.clone_url_handler import CloneURLHandler
    from src.orchestra.sandbox.path_validator import PathValidator
    from src.orchestra.state.orchestra_state import OrchestraState
    from src.orchestra.state.solution_proposal import SolutionProposal

logger = LoggingConfig.get_logger(__name__)

# Constants
_CLONE_FAILED_MESSAGE: str = "Failed to clone repository: "
_NO_PAYLOAD_MESSAGE: str = "Cannot clone repository: payload is None (checkpoint recovery issue)"


class SandboxPreparator:
    """Prepares sandbox environment with repository clone and branch checkout.

    Attributes:
        sandbox_root: Root directory for sandbox workspaces.
        clone_url_handler: Handler for clone URL generation and rewriting.
        branch_resolver: Resolver for target branch.
        path_validator: Validator for safe file paths.
    """

    def __init__(
        self,
        sandbox_root: Path,
        clone_url_handler: CloneURLHandler,
        branch_resolver: BranchResolver,
        path_validator: PathValidator,
    ) -> None:
        """Initialize the sandbox preparator.

        Args:
            sandbox_root: Root directory for sandbox workspaces.
            clone_url_handler: Handler for clone URL generation.
            branch_resolver: Resolver for target branch.
            path_validator: Validator for safe file paths.
        """
        self._sandbox_root = sandbox_root
        self._clone_url_handler = clone_url_handler
        self._branch_resolver = branch_resolver
        self._path_validator = path_validator

    @property
    def sandbox_root(self) -> Path:
        """Get sandbox root directory."""
        return self._sandbox_root

    async def prepare(
        self,
        sandbox_dir: Path,
        state: OrchestraState,
        _proposal: SolutionProposal,
    ) -> None:
        """Prepare sandbox with repository clone and environment.

        Args:
            sandbox_dir: Directory for sandbox workspace.
            state: Current orchestra state.
            _proposal: Solution proposal to execute (unused).
        """
        sandbox_dir.mkdir(parents=True, exist_ok=True)

        # Clone repository
        payload = state.payload
        repo_url = self._clone_url_handler.get_clone_url(payload, state)
        repo_dir = sandbox_dir / "repo"

        if not repo_url:
            raise RuntimeError(_NO_PAYLOAD_MESSAGE)

        logger.info("Cloning repository", url=repo_url, target=str(repo_dir))

        # Use git to clone
        proc = await asyncio.create_subprocess_exec(
            "git",
            "clone",
            "--depth",
            "1",
            repo_url,
            str(repo_dir),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        _stdout, stderr = await proc.communicate()

        if proc.returncode != 0:
            # Try with token authentication
            auth_url = self._clone_url_handler.get_authenticated_clone_url(payload, state)
            proc = await asyncio.create_subprocess_exec(
                "git",
                "clone",
                "--depth",
                "1",
                auth_url,
                str(repo_dir),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            _stdout, stderr = await proc.communicate()

            if proc.returncode != 0:
                raise RuntimeError(_CLONE_FAILED_MESSAGE + stderr.decode())

        # Checkout relevant branch
        branch = self._branch_resolver.resolve(payload, state)
        if branch and branch != "main":
            proc = await asyncio.create_subprocess_exec(
                "git",
                "-C",
                str(repo_dir),
                "checkout",
                branch,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            await proc.communicate()

    def generate_execution_id(self) -> str:
        """Generate a unique execution ID.

        Returns:
            Short unique execution ID.
        """
        return str(uuid.uuid4())[:8]

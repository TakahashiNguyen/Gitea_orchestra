"""Path Validator.

Validates and resolves file paths within sandbox workspace to prevent path traversal.
All classes use strict typing with full type annotations and Google-style docstrings.
"""

from __future__ import annotations

from pathlib import Path


class PathValidator:
    """Validates and resolves file paths within sandbox workspace.

    Rejects absolute paths, ``..`` segments, and any path that resolves outside
    the sandbox workspace. This prevents LLM-controlled or proposal-controlled
    strings from writing arbitrary files outside the sandbox.

    Attributes:
        workspace_root: Root directory of the sandbox workspace.
        _path_escapes_message: Error message for path traversal attempts.
    """

    _PATH_ESCAPES_MESSAGE: str = "File path escapes sandbox workspace: "

    def __init__(self, workspace_root: Path) -> None:
        """Initialize the path validator with workspace root.

        Args:
            workspace_root: Root directory of the sandbox workspace.
        """
        self.workspace_root: Path = workspace_root

    def resolve_safe_path(self, file_path: str) -> Path:
        """Resolve a file path within the sandbox workspace, rejecting path traversal.

        Args:
            file_path: User- or LLM-supplied relative file path.

        Returns:
            Resolved path safely contained within ``workspace_root``.

        Raises:
            ValueError: If the path escapes the sandbox workspace.
        """
        # Reject absolute paths
        if file_path.startswith("/") or file_path.startswith("\\"):
            raise ValueError(self._PATH_ESCAPES_MESSAGE + file_path)

        # Reject path traversal segments
        parts = Path(file_path).parts
        if ".." in parts:
            raise ValueError(self._PATH_ESCAPES_MESSAGE + file_path)

        target = (self.workspace_root / file_path).resolve()
        try:
            target.relative_to(self.workspace_root.resolve())
        except ValueError as e:
            raise ValueError(self._PATH_ESCAPES_MESSAGE + file_path) from e

        return target

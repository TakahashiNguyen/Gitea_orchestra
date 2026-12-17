"""Execution Result Model.

Result of executing a proposal in the sandbox environment.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ExecutionResult(BaseModel):
    """Result of executing a proposal in the sandbox environment.

    Attributes:
        success: Whether the execution completed successfully.
        output: Standard output from the execution.
        error: Error message if execution failed.
        changes_summary: Human-readable summary of changes made.
        artifacts: Additional artifacts produced during execution.
        execution_time_seconds: Wall-clock execution time in seconds.
        dry_run: Whether this was a dry-run (no actual changes).
    """

    success: bool
    output: str
    error: str | None = None
    changes_summary: str | None = None
    artifacts: dict[str, Any] = Field(default_factory=dict)
    execution_time_seconds: float = Field(default=0.0, ge=0.0)
    dry_run: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)

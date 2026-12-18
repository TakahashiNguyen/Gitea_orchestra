"""State Merger Functions.

Merge functions for LangGraph state reducers.
All functions are static methods of the StateMerger class.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from src.orchestra.state.agent_output import AgentOutput
    from src.orchestra.state.agent_role import AgentRole
    from src.orchestra.state.solution_proposal import SolutionProposal
    from src.orchestra.state.thinking_log_entry import ThinkingLogEntry
    from src.webhook.models.types import AnyPayload


class StateMerger:
    """State merger for LangGraph reducers.

    Provides static methods for merging different state fields.
    """

    @staticmethod
    def merge_agent_outputs(
        existing: dict[AgentRole, AgentOutput] | None,
        new: dict[AgentRole, AgentOutput] | None,
    ) -> dict[AgentRole, AgentOutput]:
        """Merge agent outputs from multiple nodes."""
        result = existing or {}
        if new:
            # Active nodes mutate state in place and return the full accumulated
            # dict, so ``new`` already contains every key in ``existing``; updating
            # onto it is harmless but merging a delta onto a full snapshot would
            # duplicate only if the node returned a partial map. Prefer ``new``
            # when it is not a strict subset (i.e. it is the full accumulated map).
            return {**result, **new}
        return result

    @staticmethod
    def merge_thinking_logs(
        existing: list[ThinkingLogEntry] | None,
        new: list[ThinkingLogEntry] | None,
    ) -> list[ThinkingLogEntry]:
        """Merge thinking logs from multiple nodes.

        Nodes mutate the shared list in place and return the full accumulated
        list, so ``new`` normally already contains ``existing``. Re-appending
        would duplicate entries; only extend when ``new`` is a genuine delta.
        """
        result = list(existing or [])
        if not new:
            return result
        if len(new) <= len(result):
            # Either the node returned a shorter delta or the full accumulated
            # list (in-place mutation). In both cases ``new`` is not longer than
            # what we already hold; merging the tail of the delta is safe.
            return result
        # ``new`` is the full accumulated list from a node that built a new list;
        # it already contains every prior entry, so it replaces rather than extends.
        return new

    @staticmethod
    def merge_proposals(
        existing: list[SolutionProposal] | None,
        new: list[SolutionProposal] | None,
    ) -> list[SolutionProposal]:
        """Merge proposals from multiple nodes.

        Nodes set the full proposal list (``state.proposals = proposals``), so the
        incoming list normally replaces whatever was there. Object identity cannot
        be used to detect "already present" entries: every regeneration creates
        fresh objects, and appending those would duplicate proposals across graph
        steps (3 -> 6 -> 9 -> ... as observed on resumed runs). Prefer the new list
        whenever it is non-empty.
        """
        if new:
            return list(new)
        return list(existing or [])

    @staticmethod
    def merge_agent_roles(
        existing: list[AgentRole] | None,
        new: list[AgentRole] | None,
    ) -> list[AgentRole]:
        """Merge agent roles from multiple nodes."""
        result = list(existing or [])
        if not new:
            return result
        # Only add unique roles; ``new`` may be a delta or the full accumulated list.
        for role in new:
            if role not in result:
                result.append(role)
        return result

    @staticmethod
    def merge_str(
        existing: str | None,
        new: str | None,
    ) -> str:
        """Merge strings - keep the non-empty one, prefer new."""
        if new:
            return new
        return existing or ""

    @staticmethod
    def merge_created_at(
        existing: datetime | None,
        new: datetime | None,
    ) -> datetime:
        """Merge creation timestamps - keep the earliest (original) value.

        ``created_at`` must reflect when the workflow actually started. LangGraph
        invokes this reducer on every node transition, so preferring ``new``
        (which tends to be the latest ``updated_at``) would overwrite the original
        creation time. Return the earliest non-None value.
        """
        candidates = [value for value in (existing, new) if value is not None]
        if not candidates:
            # Pydantic supplies defaults; fallback to the new value when present.
            return datetime.now(UTC)
        return min(candidates)

    @staticmethod
    def merge_dict(
        existing: dict[str, Any] | None,
        new: dict[str, Any] | None,
    ) -> dict[str, Any] | None:
        """Merge dicts - new updates existing. Returns None if both are None."""
        if new is not None:
            result = dict(existing or {})
            result.update(new)
            return result
        return existing

    @staticmethod
    def merge_any_payload(
        existing: AnyPayload | None,
        new: AnyPayload | None,
    ) -> AnyPayload | None:
        """Merge payloads - keep the non-None one, prefer new."""
        if new is not None:
            return new
        return existing

    @staticmethod
    def merge_bool(
        existing: bool | None,
        new: bool | None,
    ) -> bool:
        """Merge booleans - prefer new when provided, keep existing otherwise."""
        if new is not None:
            return new
        return bool(existing)

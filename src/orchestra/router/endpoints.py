"""FastAPI endpoints for orchestra service."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, HTTPException

from src.gitea_client.client import GiteaClient
from src.observability.logging import LoggingConfig
from src.orchestra.router.models import HumanSelectionRequest, LogsResponse, StatusResponse
from src.orchestra.state.serialization import MinimalOrchestraState
from src.orchestra.state.serializer import StateSerializer

if TYPE_CHECKING:
    from src.orchestra.state.orchestra_state import OrchestraState

logger = LoggingConfig.get_logger(__name__)

router = APIRouter(tags=["orchestra"])

_EXPECTED_IDENTIFIER_PARTS = 4


def _parse_identifier(issue_or_pr_identifier: str) -> tuple[str, str, str, int] | None:
    """Parse issue/PR identifier into components.

    Args:
        issue_or_pr_identifier: String in format "owner/repo/type/number"

    Returns:
        Tuple of (owner, repo, ref_type, number) or None if invalid.
    """
    parts = issue_or_pr_identifier.split("/")
    if len(parts) != _EXPECTED_IDENTIFIER_PARTS:
        return None

    owner, repo, ref_type, number_str = parts
    try:
        number = int(number_str)
    except ValueError:
        return None

    return owner, repo, ref_type, number


async def _get_state_for_status(issue_or_pr_identifier: str) -> OrchestraState | None:
    """Get orchestra state for status checking using issue/PR identifier.

    Args:
        issue_or_pr_identifier: String in format "owner/repo/type/number"
        (e.g., "owner/repo/issue/42" or "owner/repo/pr/10")

    Returns:
        OrchestraState if found, None otherwise.
    """
    parsed = _parse_identifier(issue_or_pr_identifier)
    if parsed is None:
        return None

    owner, repo, ref_type, number = parsed

    try:
        async with GiteaClient() as client:
            if ref_type == "issue":
                comments = await client.get_issue_comments(owner, repo, number)
            elif ref_type == "pr":
                comments = await client.get_pr_comments(owner, repo, number)
            else:
                return None

            # Search for ORCHESTRA_STATE marker in comments (newest first)
            for comment in reversed(comments):
                body = (
                    comment.get("body", "")
                    if isinstance(comment, dict)
                    else getattr(comment, "body", "")
                )
                encoded = StateSerializer.extract_state_marker(body)
                if encoded:
                    minimal_state = StateSerializer.decode_state_from_comment(encoded)
                    if minimal_state:
                        return minimal_state.to_orchestra_state()
    except Exception as e:
        logger.warning(
            "Failed to fetch state for status",
            error=str(e),
            identifier=issue_or_pr_identifier,
        )

    return None


async def _update_state_comment(state: OrchestraState, issue_or_pr_identifier: str) -> None:
    """Update the Gitea comment with the new state.

    Args:
        state: Updated orchestra state.
        issue_or_pr_identifier: String in format "owner/repo/type/number"
    """
    parsed = _parse_identifier(issue_or_pr_identifier)
    if parsed is None:
        return

    owner, repo, ref_type, number = parsed

    try:
        async with GiteaClient() as client:
            if ref_type == "issue":
                comments = await client.get_issue_comments(owner, repo, number)
            elif ref_type == "pr":
                comments = await client.get_pr_comments(owner, repo, number)
            else:
                return

            # Find the comment with ORCHESTRA_STATE marker
            for comment in reversed(comments):
                body = (
                    comment.get("body", "")
                    if isinstance(comment, dict)
                    else getattr(comment, "body", "")
                )
                encoded = StateSerializer.extract_state_marker(body)
                if encoded:
                    # Found the comment with state - update it
                    minimal_state = MinimalOrchestraState.from_orchestra_state(state)
                    new_encoded = StateSerializer.encode_state_for_comment(minimal_state)
                    new_body = StateSerializer.embed_state_marker(body, new_encoded)
                    comment_id = (
                        comment.get("id")
                        if isinstance(comment, dict)
                        else getattr(comment, "id", None)
                    )
                    if comment_id:
                        await client.edit_issue_comment(owner, repo, comment_id, new_body)
                    break
    except Exception as e:
        logger.warning(
            "Failed to update state comment",
            error=str(e),
            identifier=issue_or_pr_identifier,
        )


@router.post("/resume")
async def resume_human_selection(request: HumanSelectionRequest) -> dict[str, Any]:
    """Resume execution with human selection via HTTP endpoint.

    This endpoint allows external systems to resume an orchestration.
    The state is retrieved from Gitea comments based on the issue/PR info.

    Args:
        request: Human selection request.

    Returns:
        Acknowledgment response.
    """
    try:
        # Find existing state from comments
        # The delivery_id in stateless mode contains the issue/PR reference
        # Format: "owner/repo/type/number" (e.g., "owner/repo/issue/42")
        state = await _get_state_for_status(request.delivery_id)
        if state is None:
            return {
                "status": "error",
                "delivery_id": request.delivery_id,
                "error": "No orchestration state found in comments",
            }

        # Apply human selection based on action
        if request.action == "execute":
            state.human_selection = {
                "action": "execute",
                "index": request.index,
                "dry_run": request.dry_run,
            }
            state.status = "executing"
        elif request.action == "refine":
            state.human_selection = {
                "action": "refine",
                "feedback": request.feedback or "",
            }
            state.status = "refining"
        elif request.action == "abort":
            state.human_selection = {
                "action": "abort",
            }
            state.status = "aborted"
        else:
            return {
                "status": "error",
                "delivery_id": request.delivery_id,
                "error": f"Invalid action: {request.action}",
            }

        # Update the comment with new state (encode and post back)
        await _update_state_comment(state, request.delivery_id)

        logger.info(
            "Human selection applied via HTTP resume",
            delivery_id=request.delivery_id,
            action=request.action,
        )
    except Exception as e:
        logger.exception("Failed to process human selection", error=str(e))
        raise HTTPException(status_code=500, detail=str(e)) from e
    else:
        return {
            "status": "received",
            "delivery_id": request.delivery_id,
            "action": request.action,
            "index": request.index,
            "dry_run": request.dry_run,
        }


@router.get("/status/{delivery_id}")
async def get_status(delivery_id: str) -> StatusResponse:
    """Get status of an ongoing orchestration from Gitea comments.

    Args:
        delivery_id: Issue/PR identifier in format "owner/repo/type/number"

    Returns:
        StatusResponse with current status.
    """
    try:
        state = await _get_state_for_status(delivery_id)
        if state is None:
            return StatusResponse(
                delivery_id=delivery_id,
                status="not_found",
                current_step=None,
                proposals_count=None,
                error="Delivery ID not found or no state in comments",
            )

        current_agent_str = state.current_agent.value if state.current_agent else None

        return StatusResponse(
            delivery_id=delivery_id,
            status=state.status,
            current_step=(state.current_agent.value if state.current_agent else state.status),
            proposals_count=len(state.proposals),
            error=state.error,
            current_agent=current_agent_str,
            repo_info=state.repo_info,
            issue_or_pr_info=state.issue_or_pr_info,
            thinking_logs=[
                {
                    "timestamp": log.timestamp.isoformat(),
                    "agent_role": log.agent_role.value if log.agent_role else None,
                    "phase": log.phase,
                    "content": log.content,
                }
                for log in state.thinking_logs[-20:]  # Last 20 logs
            ],
        )
    except Exception as e:
        logger.exception("Failed to get status", error=str(e))
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.get("/logs/{delivery_id}")
async def get_logs(delivery_id: str, cursor: int | None = None) -> LogsResponse:
    """Get streaming logs for an orchestration from Gitea comments.

    Args:
        delivery_id: Issue/PR identifier in format "owner/repo/type/number"
        cursor: Optional cursor for pagination (index of last log seen).

    Returns:
        LogsResponse with log entries.
    """
    try:
        state = await _get_state_for_status(delivery_id)
        if state is None:
            return LogsResponse(
                delivery_id=delivery_id,
                logs=[],
                cursor=None,
            )

        logs = state.thinking_logs
        if cursor is not None:
            logs = logs[cursor:]

        return LogsResponse(
            delivery_id=delivery_id,
            logs=[
                {
                    "timestamp": log.timestamp.isoformat(),
                    "agent_role": log.agent_role.value if log.agent_role else None,
                    "phase": log.phase,
                    "content": log.content,
                }
                for log in logs
            ],
            cursor=len(state.thinking_logs),
        )
    except Exception as e:
        logger.exception("Failed to get logs", error=str(e))
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.get("/health")
async def health_check() -> dict[str, str]:
    """Health check for orchestra service.

    Returns:
        Health status dictionary.
    """
    return {
        "status": "healthy",
        "service": "ai-orchestra",
        "version": "1.0.0",
    }

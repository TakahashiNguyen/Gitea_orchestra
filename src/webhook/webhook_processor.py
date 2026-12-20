"""Background webhook processing for Orchestra.

Handles webhook event processing, approval commands, and payload validation
as static methods of WebhookProcessor.
"""

from __future__ import annotations

import asyncio
import json
from typing import TYPE_CHECKING, Any

from fastapi import HTTPException, status
from pydantic import ValidationError

from src.config import settings
from src.gitea_orchestra.mcp_client import GiteaMCPClient
from src.observability.logging import LoggingConfig
from src.orchestra.state.new_models.slash_command import SlashCommand
from src.orchestra.state.new_models.state_manager import StateManager
from src.orchestra.state.new_models.workflow_state import WorkflowConfig, WorkflowStatus
from src.orchestra.workflow_executor import WorkflowExecutor
from src.webhook.webhook_context import WebhookContext
from src.webhook.models.parser import WebhookPayloadParser
from src.webhook.models.payloads.issue_comment_payload import IssueCommentPayload

if TYPE_CHECKING:
    from structlog.stdlib import BoundLogger

parse_webhook_payload = WebhookPayloadParser.parse_webhook_payload

_GLOBAL_ACTIONS: frozenset[str] = frozenset({"approve", "reject", "status", "cancel"})


class WebhookProcessor:
    """Processes webhook events and approval commands in the background."""

    @staticmethod
    async def process_webhook_background(
        event_type: str,
        _payload_dict: dict[str, Any],
        trigger_command: SlashCommand,
        context: WebhookContext,
    ) -> None:
        """Background task to process webhook event.

        Runs the sequential role workflow.

        Args:
            event_type: Gitea event type.
            payload_dict: Raw webhook payload.
            trigger_command: Parsed slash command.
            context: Webhook processing context.
        """
        _logger = LoggingConfig.get_logger(__name__)

        _logger.info(
            "Starting background webhook processing",
            delivery_id=context.delivery_id,
            event_type=event_type,
            issue_id=context.issue_number,
            role=trigger_command.role.value,
            action=trigger_command.action,
        )

        # Initialize state manager
        state_manager = StateManager()

        # Check idempotency
        idempotency_key = WebhookProcessor.generate_idempotency_key(
            context.issue_number, context.comment_id, trigger_command.raw_command
        )
        if state_manager.check_idempotency(
            context.owner, context.repo, context.issue_number, idempotency_key
        ):
            _logger.info(
                "Duplicate request detected (idempotency), skipping",
                issue_id=context.issue_number,
            )
            return

        # Acquire file lock
        lock = state_manager.acquire_lock(
            context.owner, context.repo, context.issue_number, trigger_command.role
        )
        if lock is None:
            _logger.warning(
                "Could not acquire lock, another workflow running",
                issue_id=context.issue_number,
            )
            return

        try:
            # Initialize workflow state
            config = WorkflowConfig(
                require_approval=settings.ORCHESTRA_REQUIRE_APPROVAL,
                sandbox_ttl_days=settings.ORCHESTRA_SANDBOX_TTL_DAYS,
                max_concurrent_jobs=settings.ORCHESTRA_MAX_CONCURRENT_JOBS,
                job_timeout_seconds=settings.ORCHESTRA_JOB_TIMEOUT_SECONDS,
            )

            state = state_manager.init_workflow(
                owner=context.owner,
                repo=context.repo,
                issue_id=context.issue_number,
                idempotency_key=idempotency_key,
                config=config,
            )

            # Update state with repo info
            state.metadata.update(
                {
                    "owner": context.owner,
                    "repo": context.repo,
                    "delivery_id": context.delivery_id,
                    "comment_id": context.comment_id,
                    "comment_author": context.comment_author,
                    "trigger_command": trigger_command.raw_command,
                }
            )

            # Start the first phase based on trigger command
            state_manager.update_state(
                context.owner, context.repo, context.issue_number, state
            )

            # Execute the role workflow
            async def run_workflow() -> None:
                await WorkflowExecutor.run_workflow(
                    context.issue_number,
                    context.owner,
                    context.repo,
                    trigger_command.role,
                    trigger_command.action,
                )

            task = asyncio.create_task(run_workflow())
            _ = task  # Store reference to prevent task being garbage collected

            _logger.info(
                "Workflow execution started",
                issue_id=context.issue_number,
            )

        except Exception as e:
            _logger.exception(
                "Background: Failed to process webhook event",
                error=str(e),
                delivery_id=context.delivery_id,
                issue_id=context.issue_number,
            )
        finally:
            # Release lock
            state_manager.release_lock(lock)
            _logger.info(
                "Lock released",
                delivery_id=context.delivery_id,
                issue_id=context.issue_number,
            )

    @staticmethod
    async def process_approval_command(
        trigger_command: SlashCommand,
        context: WebhookContext,
    ) -> None:
        """Background task to handle approval/rejection commands.

        Args:
            trigger_command: Parsed slash command (approve/reject).
            context: Webhook processing context.
        """
        _logger = LoggingConfig.get_logger(__name__)

        _logger.info(
            "Processing approval command",
            delivery_id=context.delivery_id,
            issue_id=context.issue_number,
            role=trigger_command.role.value,
            action=trigger_command.action,
            author=context.comment_author,
        )

        state_manager = StateManager()

        # Get current state
        state = state_manager.get_state(
            context.owner, context.repo, context.issue_number
        )
        if not state:
            _logger.error("No workflow state found for approval", issue_id=context.issue_number)
            return

        # Check if workflow is awaiting approval for this role
        if state.status != WorkflowStatus.AWAITING_APPROVAL:
            _logger.warning(
                "Workflow not awaiting approval",
                issue_id=context.issue_number,
                status=state.status.value,
            )
            async with GiteaMCPClient().connect() as mcp_client:
                await mcp_client.comment_issue(
                    owner=context.owner,
                    repo=context.repo,
                    number=context.issue_number,
                    body=(
                        f"⚠️ Cannot {trigger_command.action}: workflow is not awaiting "
                        f"approval (status: {state.status.value})"
                    ),
                )
            return

        if state.current_role is None or state.current_role != trigger_command.role:
            current_role_str = state.current_role.value if state.current_role else "none"
            _logger.warning(
                "Approval for wrong role",
                current=current_role_str,
                requested=trigger_command.role.value,
            )
            async with GiteaMCPClient().connect() as mcp_client:
                await mcp_client.comment_issue(
                    owner=context.owner,
                    repo=context.repo,
                    number=context.issue_number,
                    body=(
                        f"⚠️ Cannot {trigger_command.action}: workflow is awaiting "
                        f"approval for {current_role_str}, not {trigger_command.role.value}"
                    ),
                )
            return

        if trigger_command.action == "approve":
            # Grant approval and continue workflow
            state.complete_phase(trigger_command.role)
            state_manager.update_state(
                context.owner, context.repo, context.issue_number, state
            )

            async with GiteaMCPClient().connect() as mcp_client:
                await mcp_client.comment_issue(
                    owner=context.owner,
                    repo=context.repo,
                    number=context.issue_number,
                    body=(
                        f"✅ **{trigger_command.role.value.capitalize()} phase approved**\n\n"
                        f"Continuing workflow..."
                    ),
                )

            # Resume workflow execution
            async def resume() -> None:
                await WorkflowExecutor.run_workflow(
                    context.issue_number,
                    context.owner,
                    context.repo,
                    trigger_command.role,
                    "continue",
                )

            task = asyncio.create_task(resume())
            _ = task  # Store reference to prevent task being garbage collected

        elif trigger_command.action == "reject":
            # Reject and fail workflow
            state.status = WorkflowStatus.FAILED
            state.error = f"Phase {trigger_command.role.value} rejected by {context.comment_author}"
            state_manager.update_state(
                context.owner, context.repo, context.issue_number, state
            )

            async with GiteaMCPClient().connect() as mcp_client:
                await mcp_client.comment_issue(
                    owner=context.owner,
                    repo=context.repo,
                    number=context.issue_number,
                    body=(
                        f"❌ **{trigger_command.role.value.capitalize()} phase rejected**\n\n"
                        f"Workflow stopped. Reason: {trigger_command.args or 'No reason provided'}"
                    ),
                )

    @staticmethod
    def generate_idempotency_key(issue_id: int, comment_id: int, command: str) -> str:
        """Generate idempotency key from issue, comment, and command.

        Args:
            issue_id: Issue number.
            comment_id: Comment ID.
            command: Slash command string.

        Returns:
            SHA256 hash truncated to 32 characters.
        """
        import hashlib

        content = f"{issue_id}:{comment_id}:{command}"
        return hashlib.sha256(content.encode()).hexdigest()[:32]

    @staticmethod
    def extract_comment_author(comment: Any) -> str:
        """Extract author login from a comment object."""
        comment_user = comment.user
        if comment_user:
            if isinstance(comment_user, dict):
                return str(comment_user.get("login", "unknown"))
            return str(comment_user.login)
        return "unknown"

    @staticmethod
    def extract_repo_info(payload: IssueCommentPayload) -> tuple[str, str, int | None]:
        """Extract owner, repo, and issue number from payload."""
        owner: str = ""
        repo: str = ""
        issue_number: int | None = None
        if payload.repository:
            repo_owner = payload.repository.owner
            if repo_owner:
                if isinstance(repo_owner, dict):
                    owner = repo_owner.get("login", "")
                elif hasattr(repo_owner, "login"):
                    owner = repo_owner.login
                else:
                    owner = str(repo_owner)
            repo = payload.repository.name or ""
        if payload.issue:
            issue_number = payload.issue.number
        return owner, repo, issue_number

    @staticmethod
    def parse_and_validate_payload(
        event_type: str, body: bytes, _logger: BoundLogger
    ) -> tuple[dict[str, Any], IssueCommentPayload] | None:
        """Parse JSON payload and validate it is an IssueCommentPayload.

        Returns (payload_dict, payload) on success, or None if parsing/validation failed
        (an HTTPException is raised) or the payload type/action is wrong.
        """
        try:
            payload_dict = json.loads(body.decode("utf-8"))
        except json.JSONDecodeError as e:
            _logger.exception("Invalid JSON payload", error=str(e))
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid JSON payload",
            ) from e

        if not isinstance(payload_dict, dict):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Payload must be an object, got {type(payload_dict).__name__}",
            )

        try:
            payload = parse_webhook_payload(event_type, payload_dict)
        except (ValidationError, TypeError) as e:
            _logger.exception("Payload validation failed", error=str(e), event_type=event_type)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid payload for event {event_type}",
            ) from e

        if not isinstance(payload, IssueCommentPayload):
            _logger.info("Payload is not IssueCommentPayload", payload_type=type(payload).__name__)
            return None

        if payload.action != "created":
            _logger.info("Ignoring non-created action", action=payload.action)
            return None

        return payload_dict, payload

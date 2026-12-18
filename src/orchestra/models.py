"""Pydantic v2 models for Orchestra state, locks, proposals, findings, and webhook payloads."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field

# =============================================================================
# ENUMS
# =============================================================================


class WorkflowStatus(StrEnum):
    """Overall workflow status."""

    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    AWAITING_APPROVAL = "awaiting_approval"


class PhaseStatus(StrEnum):
    """Individual phase status."""

    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    AWAITING_APPROVAL = "awaiting_approval"


class AgentRole(StrEnum):
    """Agent roles in the orchestra."""

    ARCHITECT = "architect"
    CODER = "coder"
    REVIEWER = "reviewer"
    DEVOPS = "devops"
    SECURITY = "security"


class GiteaEventType(StrEnum):
    """Gitea webhook event types we handle."""

    ISSUE_COMMENT = "issue_comment"
    PULL_REQUEST = "pull_request"


class IssueCommentAction(StrEnum):
    """Issue comment actions."""

    CREATED = "created"


class PullRequestAction(StrEnum):
    """Pull request actions."""

    MERGED = "merged"


class FindingSeverity(StrEnum):
    """Severity levels for findings."""

    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


class FindingTarget(StrEnum):
    """Target role for a finding."""

    ARCHITECT = "architect"
    CODER = "coder"
    DEVOPS = "devops"


class FindingStatus(StrEnum):
    """Status of a finding."""

    OPEN = "open"
    IN_PROGRESS = "in_progress"
    FIXED = "fixed"
    ACCEPTED_RISK = "accepted_risk"
    FALSE_POSITIVE = "false_positive"


# =============================================================================
# WEBHOOK PAYLOAD MODELS (Gitea)
# =============================================================================


class GiteaUser(BaseModel):
    """Gitea user."""

    id: int
    login: str
    full_name: str | None = None
    email: str | None = None


class GiteaRepository(BaseModel):
    """Gitea repository."""

    id: int
    name: str
    full_name: str
    owner: GiteaUser
    html_url: str
    clone_url: str
    ssh_url: str
    default_branch: str = "main"
    private: bool = False


class GiteaIssue(BaseModel):
    """Gitea issue."""

    id: int
    number: int
    title: str
    body: str | None = None
    state: str
    user: GiteaUser
    labels: list[dict[str, Any]] = Field(default_factory=list)
    assignees: list[GiteaUser] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime
    html_url: str
    comments: int = 0
    repository: GiteaRepository | None = None


class GiteaComment(BaseModel):
    """Gitea comment."""

    id: int
    body: str
    user: GiteaUser
    created_at: datetime
    updated_at: datetime
    html_url: str


class GiteaPullRequest(BaseModel):
    """Gitea pull request."""

    id: int
    number: int
    title: str
    body: str | None = None
    state: str
    head: dict[str, Any]
    base: dict[str, Any]
    user: GiteaUser
    draft: bool = False
    created_at: datetime
    updated_at: datetime
    merged_at: datetime | None = None
    html_url: str
    merged: bool = False
    mergeable: bool | None = None


class IssueCommentPayload(BaseModel):
    """Gitea issue_comment webhook payload."""

    action: str  # "created"
    issue: GiteaIssue
    comment: GiteaComment
    repository: GiteaRepository
    sender: GiteaUser


class PullRequestPayload(BaseModel):
    """Gitea pull_request webhook payload."""

    action: str  # "merged", "opened", etc.
    pull_request: GiteaPullRequest
    repository: GiteaRepository
    sender: GiteaUser


# =============================================================================
# SLASH COMMAND MODEL
# =============================================================================


class SlashCommand(BaseModel):
    """Parsed slash command from issue comment."""

    role: AgentRole
    action: str
    args: str = ""
    raw_command: str
    issue_id: int
    comment_id: int
    idempotency_key: str

    @property
    def arg_dict(self) -> dict[str, str]:
        """Parse args string into dict (--key=value or --flag)."""
        result = {}
        parts = self.args.split()
        i = 0
        while i < len(parts):
            part = parts[i]
            if part.startswith("--"):
                key = part[2:]
                if "=" in key:
                    k, v = key.split("=", 1)
                    result[k] = v
                elif i + 1 < len(parts) and not parts[i + 1].startswith("--"):
                    result[key] = parts[i + 1]
                    i += 1
                else:
                    result[key] = "true"
            i += 1
        return result


# =============================================================================
# LOCK MODEL
# =============================================================================


class LockInfo(BaseModel):
    """File-based lock information."""

    holder_role: AgentRole
    acquired_at: datetime
    expires_at: datetime
    pid: int
    issue_id: int

    @classmethod
    def create(cls, issue_id: int, role: AgentRole, ttl_seconds: int = 1800) -> LockInfo:
        """Create a new lock with TTL."""
        now = datetime.now(UTC)
        return cls(
            holder_role=role,
            acquired_at=now,
            expires_at=now.replace(second=now.second + ttl_seconds),
            pid=__import__("os").getpid(),
            issue_id=issue_id,
        )

    def is_expired(self) -> bool:
        """Check if lock has expired."""
        return datetime.now(UTC) > self.expires_at

    def to_file_content(self) -> str:
        """Serialize to JSON for lock file."""
        return self.model_dump_json(indent=2)

    @classmethod
    def from_file_content(cls, content: str) -> LockInfo:
        """Deserialize from lock file content."""
        data = json.loads(content)
        # Convert string timestamps back to datetime
        data["acquired_at"] = datetime.fromisoformat(data["acquired_at"])
        data["expires_at"] = datetime.fromisoformat(data["expires_at"])
        data["holder_role"] = AgentRole(data["holder_role"])
        return cls.model_validate(data)


# =============================================================================
# WORKFLOW STATE MODELS
# =============================================================================


class PhaseRecord(BaseModel):
    """Record of a completed phase."""

    role: AgentRole
    status: PhaseStatus
    started_at: datetime
    completed_at: datetime | None = None
    pr_number: int | None = None
    error: str | None = None


class WorkflowConfig(BaseModel):
    """Workflow configuration (copied from constants at init)."""

    require_approval: dict[AgentRole, bool] = Field(
        default_factory=lambda: {
            AgentRole.ARCHITECT: True,
            AgentRole.CODER: True,
            AgentRole.DEVOPS: True,
            AgentRole.REVIEWER: False,
            AgentRole.SECURITY: False,
        }
    )
    sandbox_ttl_days: int = 7
    max_concurrent_jobs: int = 3
    job_timeout_seconds: int = 1800
    max_feedback_loops: int = 3


class WorkflowState(BaseModel):
    """Main workflow state persisted to .agent-workflow/<issue_id>/state.json."""

    issue_id: int
    pr_number: int | None = None
    current_role: AgentRole | None = None
    status: WorkflowStatus = WorkflowStatus.PENDING
    last_updated: datetime = Field(default_factory=lambda: datetime.now(UTC))
    idempotency_key: str
    participants: list[AgentRole] = Field(default_factory=list)
    config: WorkflowConfig = Field(default_factory=WorkflowConfig)
    phase_history: list[PhaseRecord] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None
    processed_keys: list[str] = Field(default_factory=list)  # Idempotency history
    feedback_loop_count: dict[str, int] = Field(default_factory=dict)  # Per target role

    def update_role(
        self, role: AgentRole, status: WorkflowStatus = WorkflowStatus.IN_PROGRESS
    ) -> None:
        """Update current role and status."""
        self.current_role = role
        self.status = status
        self.last_updated = datetime.now(UTC)
        if role not in self.participants:
            self.participants.append(role)

    def complete_phase(
        self,
        role: AgentRole,
        pr_number: int | None = None,
        error: str | None = None,
    ) -> None:
        """Mark a phase as completed."""
        phase_record = PhaseRecord(
            role=role,
            status=PhaseStatus.COMPLETED if error is None else PhaseStatus.FAILED,
            started_at=datetime.now(UTC),
            completed_at=datetime.now(UTC),
            pr_number=pr_number,
            error=error,
        )
        # Find existing incomplete record for this role or add new
        for i, pr in enumerate(self.phase_history):
            if pr.role == role and pr.completed_at is None:
                self.phase_history[i] = phase_record
                break
        else:
            self.phase_history.append(phase_record)
        self.last_updated = datetime.now(UTC)

    def start_phase(self, role: AgentRole) -> None:
        """Mark a phase as started."""
        phase_record = PhaseRecord(
            role=role,
            status=PhaseStatus.IN_PROGRESS,
            started_at=datetime.now(UTC),
        )
        self.phase_history.append(phase_record)
        self.update_role(role)

    def await_approval(self, role: AgentRole) -> None:
        """Mark workflow as awaiting human approval."""
        self.status = WorkflowStatus.AWAITING_APPROVAL
        self.current_role = role
        self.last_updated = datetime.now(UTC)

    def record_processed_key(self, key: str) -> None:
        """Record an idempotency key as processed."""
        if key not in self.processed_keys:
            self.processed_keys.append(key)
            self.last_updated = datetime.now(UTC)

    def is_key_processed(self, key: str) -> bool:
        """Check if idempotency key was already processed."""
        return key in self.processed_keys

    def increment_feedback_loop(self, target_role: str) -> int:
        """Increment feedback loop counter for a target role. Returns new count."""
        current = self.feedback_loop_count.get(target_role, 0) + 1
        self.feedback_loop_count[target_role] = current
        self.last_updated = datetime.now(UTC)
        return current

    def get_feedback_loop_count(self, target_role: str) -> int:
        """Get current feedback loop count for a target role."""
        return self.feedback_loop_count.get(target_role, 0)

    def reset_feedback_loop(self, target_role: str) -> None:
        """Reset feedback loop counter for a target role."""
        if target_role in self.feedback_loop_count:
            del self.feedback_loop_count[target_role]
            self.last_updated = datetime.now(UTC)


# =============================================================================
# PROPOSAL MODELS
# =============================================================================


class ADR(BaseModel):
    """Architecture Decision Record."""

    title: str
    context: str
    decision: str
    consequences: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class Component(BaseModel):
    """System component description."""

    name: str
    description: str
    responsibilities: list[str]
    interfaces: list[str] = Field(default_factory=list)


class TechStack(BaseModel):
    """Technology stack choices."""

    languages: list[str] = Field(default_factory=list)
    frameworks: list[str] = Field(default_factory=list)
    databases: list[str] = Field(default_factory=list)
    infrastructure: list[str] = Field(default_factory=list)
    tools: list[str] = Field(default_factory=list)


class Diagrams(BaseModel):
    """Generated diagrams (Mermaid code)."""

    activity: str = ""
    sequence: str = ""


class ArchitectProposal(BaseModel):
    """Architect's proposal output."""

    overview: str
    decisions: list[ADR] = Field(default_factory=list)
    components: list[Component] = Field(default_factory=list)
    tech_stack: TechStack = Field(default_factory=TechStack)
    diagrams: Diagrams = Field(default_factory=Diagrams)
    options: list[dict[str, Any]] = Field(default_factory=list)  # 3+ options for user
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ImplementationStep(BaseModel):
    """Single implementation step."""

    file_path: str
    action: Literal["create", "modify", "delete"]
    description: str
    priority: int = 0


class TestStrategy(BaseModel):
    """Testing strategy."""

    unit_tests: list[str] = Field(default_factory=list)
    integration_tests: list[str] = Field(default_factory=list)
    e2e_tests: list[str] = Field(default_factory=list)


class CoderProposal(BaseModel):
    """Coder's implementation plan."""

    implementation_plan: list[ImplementationStep] = Field(default_factory=list)
    file_list: list[str] = Field(default_factory=list)
    test_strategy: TestStrategy = Field(default_factory=TestStrategy)
    options: list[dict[str, Any]] = Field(default_factory=list)  # 3+ options for user
    estimated_effort: str = ""
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ReviewFinding(BaseModel):
    """Single review finding."""

    id: str = Field(
        default_factory=lambda: hashlib.sha256(str(datetime.now(UTC)).encode()).hexdigest()[:12]
    )
    severity: FindingSeverity
    file: str
    line: int | None = None
    target: FindingTarget
    message: str
    suggestion: str | None = None
    rule_id: str | None = None
    status: FindingStatus = FindingStatus.OPEN
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ReviewerProposal(BaseModel):
    """Reviewer's findings."""

    findings: list[ReviewFinding] = Field(default_factory=list)
    summary: str = ""
    approved: bool = False
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class DevOpsProposal(BaseModel):
    """DevOps deployment plan."""

    ci_cd_config: dict[str, Any] = Field(default_factory=dict)
    k8s_manifests: dict[str, str] = Field(default_factory=dict)
    deploy_strategy: str = ""
    rollback_plan: str = ""
    options: list[dict[str, Any]] = Field(default_factory=list)  # 3+ options for user
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class Vulnerability(BaseModel):
    """Security vulnerability finding."""

    id: str = Field(
        default_factory=lambda: hashlib.sha256(str(datetime.now(UTC)).encode()).hexdigest()[:12]
    )
    severity: FindingSeverity
    cve_id: str | None = None
    file: str
    line: int | None = None
    description: str
    remediation: str
    references: list[str] = Field(default_factory=list)
    status: FindingStatus = FindingStatus.OPEN
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ThreatModel(BaseModel):
    """Threat model entry."""

    asset: str
    threat: str
    impact: FindingSeverity
    likelihood: Literal["high", "medium", "low"]
    mitigation: str


class SecurityProposal(BaseModel):
    """Security audit findings."""

    vulnerabilities: list[Vulnerability] = Field(default_factory=list)
    threat_model: list[ThreatModel] = Field(default_factory=list)
    secrets_found: list[dict[str, Any]] = Field(default_factory=list)  # Redacted!
    dependency_issues: list[dict[str, Any]] = Field(default_factory=list)
    risk_accepted: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


# Union type for all proposals
ProposalType = (
    ArchitectProposal | CoderProposal | ReviewerProposal | DevOpsProposal | SecurityProposal
)


# =============================================================================
# HISTORY EVENT
# =============================================================================


class HistoryEvent(BaseModel):
    """Immutable event log entry."""

    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    event_type: str  # "phase_start", "phase_complete", "approval_requested", "approval_granted", "error", "cleanup"
    role: AgentRole | None = None
    message: str
    metadata: dict[str, Any] = Field(default_factory=dict)


# =============================================================================
# UTILITY FUNCTIONS
# =============================================================================


def generate_idempotency_key(issue_id: int, comment_id: int, command: str) -> str:
    """Generate idempotency key: sha256(f"{issue_id}:{comment_id}:{command}")[:32]."""
    content = f"{issue_id}:{comment_id}:{command}"
    return hashlib.sha256(content.encode()).hexdigest()[:32]


def parse_slash_command(text: str, issue_id: int, comment_id: int) -> SlashCommand | None:
    """Parse slash command from text. Returns None if not valid."""
    from src.orchestra.constants import SLASH_COMMAND_PATTERN, VALID_ACTIONS

    match = re.match(SLASH_COMMAND_PATTERN, text.strip(), re.IGNORECASE)
    if not match:
        return None

    role_str = match.group(1).lower()
    action = match.group(2).lower()
    args = match.group(3) or ""

    # Handle global commands
    if action in VALID_ACTIONS["global"]:
        try:
            target_role = AgentRole(role_str)
        except ValueError:
            return None
        return SlashCommand(
            role=target_role,
            action=action,
            args=args.strip(),
            raw_command=text.strip(),
            issue_id=issue_id,
            comment_id=comment_id,
            idempotency_key=generate_idempotency_key(issue_id, comment_id, text.strip()),
        )

    try:
        role = AgentRole(role_str)
    except ValueError:
        return None

    # Validate action for role
    if action not in VALID_ACTIONS.get(role.value, ()):
        return None

    return SlashCommand(
        role=role,
        action=action,
        args=args.strip(),
        raw_command=text.strip(),
        issue_id=issue_id,
        comment_id=comment_id,
        idempotency_key=generate_idempotency_key(issue_id, comment_id, text.strip()),
    )


def redact_secrets(text: str) -> str:
    """Redact secrets from text before logging/storing."""
    import re

    from src.orchestra.constants import SECRET_PATTERNS

    result = text
    for pattern in SECRET_PATTERNS:
        result = re.sub(pattern, r"\1=***REDACTED***", result, flags=re.IGNORECASE)
    return result


def validate_proposal_schema(role: AgentRole, data: dict[str, Any]) -> ProposalType:
    """Validate and return typed proposal based on role."""
    role_proposal_map = {
        AgentRole.ARCHITECT: ArchitectProposal,
        AgentRole.CODER: CoderProposal,
        AgentRole.REVIEWER: ReviewerProposal,
        AgentRole.DEVOPS: DevOpsProposal,
        AgentRole.SECURITY: SecurityProposal,
    }
    model_class = role_proposal_map.get(role)
    if model_class is None:
        raise ValueError(f"Unknown role: {role}")
    return model_class.model_validate(data)

"""File-based Workflow State Models.

These models represent the persistent state stored in .agent-workflow/<issue_id>/
for the new Orchestra architecture using Claude Code CLI and slash-commands.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field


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


class PhaseRecord(BaseModel):
    """Record of a completed phase."""

    role: AgentRole
    status: PhaseStatus
    started_at: datetime
    completed_at: datetime | None = None
    pr_number: int | None = None
    error: str | None = None


class WorkflowConfig(BaseModel):
    """Workflow configuration (from settings)."""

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
    feedback_loop_count: int = Field(
        default=0, description="Number of reviewer/security feedback loops"
    )
    processed_keys: list[str] = Field(
        default_factory=list,
        description="History of idempotency keys to prevent replay after restart",
    )
    metadata: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None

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
        self, role: AgentRole, pr_number: int | None = None, error: str | None = None
    ) -> None:
        """Mark a phase as completed."""
        phase_record = PhaseRecord(
            role=role,
            status=PhaseStatus.COMPLETED if error is None else PhaseStatus.FAILED,
            started_at=datetime.now(UTC),  # Will be overridden by actual start time
            completed_at=datetime.now(UTC),
            pr_number=pr_number,
            error=error,
        )
        # Find existing or add new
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
    estimated_effort: str = ""  # e.g., "2-3 hours"
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ReviewFinding(BaseModel):
    """Single review finding."""

    id: str
    severity: Literal["critical", "high", "medium", "low", "info"]
    file: str
    line: int | None = None
    target: Literal["architect", "coder", "devops"]
    suggestion: str
    status: Literal["open", "fixed", "wont_fix", "false_positive"] = "open"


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
    environment_config: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class Vulnerability(BaseModel):
    """Security vulnerability finding."""

    severity: Literal["critical", "high", "medium", "low"]
    cve_id: str | None = None
    file: str
    line: int | None = None
    description: str
    remediation: str
    references: list[str] = Field(default_factory=list)


class ThreatModel(BaseModel):
    """Threat model entry."""

    asset: str
    threat: str
    impact: Literal["critical", "high", "medium", "low"]
    likelihood: Literal["high", "medium", "low"]
    mitigation: str


class SecurityProposal(BaseModel):
    """Security audit findings."""

    vulnerabilities: list[Vulnerability] = Field(default_factory=list)
    threat_model: list[ThreatModel] = Field(default_factory=list)
    secrets_found: list[dict[str, Any]] = Field(default_factory=list)
    dependency_issues: list[dict[str, Any]] = Field(default_factory=list)
    risk_accepted: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


# Union type for all proposals
ProposalType = (
    ArchitectProposal | CoderProposal | ReviewerProposal | DevOpsProposal | SecurityProposal
)


class HistoryEvent(BaseModel):
    """Immutable event log entry."""

    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    event_type: str
    # phase_start, phase_complete, approval_requested, approval_granted, error, cleanup
    role: AgentRole | None = None
    message: str
    metadata: dict[str, Any] = Field(default_factory=dict)

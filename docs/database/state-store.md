# Database: File-Based State Store

## Overview

Gitea Orchestra uses a **file-based state store** at `.agent-workflow/<issue_id>/` for all
workflow persistence. No external database is required. This design ensures:
- Zero infrastructure dependencies
- Git-ops friendly (can be committed for audit)
- Simple backup/restore (copy directory)
- Human-readable debugging

---

## Directory Structure

```
.agent-workflow/
└── <issue_id>/
    ├── state.json              # Current workflow state (Pydantic WorkflowState)
    ├── context.md              # Accumulated context (Markdown, human-readable)
    ├── locks/
    │   └── <role>.lock         # File-based lock per role
    ├── proposals/
    │   ├── architect.json      # ArchitectProposal
    │   ├── coder.json          # CoderProposal
    │   ├── reviewer.json       # ReviewerProposal
    │   ├── devops.json         # DevOpsProposal
    │   └── security.json       # SecurityProposal
    └── history/
        └── events.jsonl        # Immutable event log (JSONL, one event per line)
```

---

## File Schemas

### state.json (WorkflowState)

```python
class WorkflowState(BaseModel):
    issue_id: int
    pr_number: int | None = None
    current_role: AgentRole | None = None
    status: WorkflowStatus = WorkflowStatus.PENDING
    last_updated: datetime = Field(default_factory=datetime.utcnow)
    idempotency_key: str
    participants: list[str] = Field(default_factory=list)
    config: dict[str, bool] = Field(default_factory=dict)  # require_approval per role
    phase_history: list[PhaseRecord] = Field(default_factory=list)
    error: str | None = None
    loop_counters: dict[str, int] = Field(default_factory=dict)  # role -> count
```

**AgentRole**: `architect | coder | reviewer | devops | security`

**WorkflowStatus**: `pending | in_progress | completed | failed | awaiting_approval | awaiting_user`

### PhaseRecord

```python
class PhaseRecord(BaseModel):
    role: AgentRole
    status: WorkflowStatus
    started_at: datetime
    completed_at: datetime | None = None
    pr_number: int | None = None
    error: str | None = None
```

### context.md

Markdown file appended at each phase transition. Human-readable log for debugging.

```
## 2026-12-18T10:30:00Z - Architect Phase Started
Issue #42: Add user authentication

## 2026-12-18T10:35:00Z - Architect Proposal Written
- Overview: JWT-based auth with refresh tokens
- ADRs: 0001-use-jwt-for-auth
- Components: AuthService, TokenStore, UserRepository
- Tech Stack: Python, FastAPI, Redis, PostgreSQL

## 2026-12-18T10:40:00Z - Awaiting Architect Approval
```

### locks/<role>.lock

```json
{
  "holder_role": "architect",
  "acquired_at": "2026-12-18T10:30:00.123456Z",
  "expires_at": "2026-12-18T11:00:00.123456Z",
  "pid": 12345,
  "hostname": "runner-1"
}
```

- **Acquired**: `flock()` on file open (exclusive)
- **TTL**: `expires_at` = `acquired_at + JOB_TIMEOUT_SECONDS` (default 30 min)
- **Stale detection**: If `now > expires_at`, lock is stale and can be stolen

### proposals/<role>.json

Each role's output proposal (immutable once written).

| File | Model | Description |
|------|-------|-------------|
| `architect.json` | `ArchitectProposal` | Overview, ADRs, components, tech_stack, diagrams |
| `coder.json` | `CoderProposal` | Plan, files_changed, test_strategy |
| `reviewer.json` | `ReviewerProposal` | Findings, approved |
| `devops.json` | `DevOpsProposal` | Pipelines, manifests, config |
| `security.json` | `SecurityProposal` | Vulnerabilities, threat_model, recommendations |

### history/events.jsonl

Immutable append-only log. One JSON object per line.

```json
{"timestamp": "2026-12-18T10:30:00.123456Z", "event": "phase_started", "role": "architect", "data": {}}
{"timestamp": "2026-12-18T10:35:00.123456Z", "event": "proposal_written", "role": "architect", "data": {"files": ["docs/architecture/overview.md"]}}
{"timestamp": "2026-12-18T10:40:00.123456Z", "event": "awaiting_approval", "role": "architect", "data": {}}
{"timestamp": "2026-12-18T10:45:00.123456Z", "event": "approved", "role": "architect", "data": {"user": "alice"}}
```

**Event Types**: `phase_started`, `proposal_written`, `awaiting_approval`, `approved`, `rejected`, `phase_completed`, `feedback_loop`, `loop_cap_reached`, `user_pinged`, `workflow_completed`, `workflow_failed`, `cleanup_started`, `cleanup_completed`.

---

## State Manager API

```python
class StateManager:
    def __init__(self, base_path: str | None = None) -> None:
        self.base_path = Path(base_path or ".agent-workflow")

    def get_state(self, issue_id: int) -> WorkflowState | None:
        """Load state.json or return None."""

    def update_state(self, issue_id: int, state: WorkflowState) -> None:
        """Write state.json atomically (write temp + rename)."""

    def _write_proposal(self, issue_id: int, role: AgentRole, proposal: BaseModel) -> None:
        """Write proposals/<role>.json."""

    def _read_proposal(self, issue_id: int, role: AgentRole) -> BaseModel | None:
        """Read proposals/<role>.json."""

    def _append_context(self, issue_id: int, markdown: str) -> None:
        """Append to context.md."""

    def _append_history(self, issue_id: int, event: dict) -> None:
        """Append JSON line to history/events.jsonl."""

    def archive(self, issue_id: int) -> None:
        """Move .agent-workflow/<id>/ to .agent-workflow/archive/<id>/."""
```

---

## Concurrency Model

- **File locks** (`.lock` files) provide mutual exclusion per role per issue.
- **Single writer** for `state.json` (orchestrator holds lock for current role).
- **Atomic writes**: write to temp file, `os.rename()` for durability.
- **Readers** (MCP, agents) read without locks (eventual consistency acceptable).

---

## Idempotency

Stored in `state.json.idempotency_key`:
```
key = hash(issue_id + comment_id + trigger_command)
```
- Checked on every webhook before processing.
- Prevents duplicate workflow starts from webhook retries.

---

## Cleanup & Archival

| Trigger | Action |
|---------|--------|
| PR `develop` → `main` merged | `StateManager.archive(issue_id)` + sandbox cleanup |
| TTL (7 days) | Background task archives stale workflows |
| `/orchestra cleanup` | Manual archive + sandbox cleanup |

**Archive location**: `.agent-workflow/archive/<issue_id>/` (preserved for audit).

---

## Migration / Versioning

- `state.json` includes implicit version via Pydantic model.
- On schema change: add optional fields with defaults; never remove required fields.
- If breaking change needed: create new `state.v2.json` and migrate on read.

---

## Traceability

| UC | Files |
|----|-------|
| UC-01 | `state.json` (init), `locks/architect.lock`, `history/events.jsonl` |
| UC-02 | `proposals/architect.json`, `context.md`, `history/` |
| UC-03 | `proposals/coder.json`, `locks/coder.lock` |
| UC-04 | `proposals/reviewer.json`, `proposals/coder.json` (updated), `loop_counters` |
| UC-05 | `proposals/devops.json` |
| UC-06 | `proposals/security.json`, target proposals updated |
| UC-07 | `state.json` (status transitions) |
| UC-08 | Archive, lock release, sandbox cleanup |

---

## Related

- [state-diagram.md](../state-diagram.md) - State machine
- [architecture/data-flow.md](../architecture/data-flow.md) - DFD Level 1
- [api/endpoints.md](../api/endpoints.md) - State inspection endpoints

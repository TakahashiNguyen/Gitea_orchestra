# UC-07: Approve Phase

**Version**: 1.0  
**Date**: 2026-12-18  
**Status**: Implemented  
**Priority**: High  

---

## 1. Summary

| Attribute | Value |
|-----------|-------|
| **Actor(s)** | Primary: User; Secondary: Orchestrator (resumes) |
| **Trigger** | User comments `/orchestra <role> approve` or `/orchestra <role> reject` on issue |
| **Preconditions** | Workflow paused at AWAITING_APPROVAL for that role |
| **Postconditions** | Workflow resumes (approve) or role restarts (reject) |
| **Guarantees** | Idempotent; only whitelisted users; role must match current phase |

---

## 2. Basic Flow - Approve

```plantuml
@startuml
    participant User
    participant Gitea
    participant WH as Webhook Handler
    participant LP as Lock & Idempotency
    participant WE as WorkflowExecutor
    participant SM as State Manager
    participant GH as Gitea
    User->>Gitea: Comment "/orchestra architect approve"
    Gitea->>WH: POST /webhook (issue_comment.created)
    WH->>WH: Verify HMAC, whitelist, parse command
    WH->>LP: Check idempotency, acquire lock (architect)
    LP->>WE: execute(trigger_role=architect, action=approve)
    WE->>SM: Load state (status=AWAITING_APPROVAL, current_role=architect)
    WE->>WE: Validate role matches current_role
    WE->>WE: Resume workflow from next phase
    WE->>SM: Update state (status=IN_PROGRESS, current_role=coder)
    WE->>GH: Comment "Approved. Proceeding to Coder phase..."
    WE-->>WH: Success
    WH-->>Gitea: 200 OK
@enduml```

| Step | Actor | Action | System Response |
|------|-------|--------|-----------------|
| 1 | User | Comment `/orchestra architect approve` | — |
| 2 | Gitea | Webhook to `/webhook` | — |
| 3 | Webhook Handler | Verify, parse role=architect, action=approve | — |
| 4 | Idempotency | Check key not processed | Duplicate → ignore |
| 5 | Lock | Acquire architect lock | Busy → retry |
| 6 | Orchestrator | Execute with action=approve | — |
| 7 | Orchestrator | Validate state.current_role == architect | Mismatch → error comment |
| 8 | Orchestrator | Advance to next role (coder) | — |
| 9 | Orchestrator | Post progress comment | User sees status |

---

## 3. Basic Flow - Reject

```plantuml
@startuml
    participant User
    participant Gitea
    participant WH as Webhook Handler
    participant WE as WorkflowExecutor
    participant SM as State Manager
    participant GH as Gitea
    User->>Gitea: Comment "/orchestra architect reject --reason=missing authz"
    Gitea->>WH: POST /webhook
    WH->>WE: execute(trigger_role=architect, action=reject, args="--reason=missing authz")
    WE->>SM: Load state
    WE->>WE: Validate role matches
    WE->>WE: Restart Architect phase with feedback
    WE->>SM: Update state (status=IN_PROGRESS, current_role=architect)
    WE->>GH: Comment "Rejected. Restarting Architect with feedback..."
    WE-->>WH: Success
@enduml```

| Step | Actor | Action | System Response |
|------|-------|--------|-----------------|
| 1 | User | Comment `/orchestra architect reject --reason=...` | — |
| 2-5 | System | Webhook, parse, lock | — |
| 6 | Orchestrator | Execute with action=reject | — |
| 7 | Orchestrator | Restart current role with feedback | Architect re-runs with reason |
| 8 | Orchestrator | Post status comment | — |

---

## 4. Alternative / Error Flows

| Flow | Trigger | Behavior |
|------|---------|----------|
| A1 | User comments `/orchestra <role> status` | Orchestrator returns current state, no state change |
| A2 | User comments `/orchestra cancel` | Workflow stopped, state=FAILED, locks released |
| A3 | User comments `/orchestra cleanup` | Sandbox deleted, locks released, state archived |
| E1 | Role mismatch (e.g., approve coder when architect pending) | Comment "Current phase is architect, not coder" |
| E2 | Not in AWAITING_APPROVAL | Comment "No approval pending for this role" |
| E3 | User not whitelisted | 403, comment "Not authorized" |
| E4 | Invalid syntax | Comment usage help |

---

## 5. Business Rules & Constraints

| Rule | Description | Enforcement |
|------|-------------|-------------|
| BR-1 | Only roles with REQUIRE_APPROVAL=true have approval gates | Architect, Coder, DevOps |
| BR-2 | Reviewer, Security have no approval gate | Autonomous (UC-04, UC-06) |
| BR-3 | Approval must match current_role | State machine enforcement |
| BR-4 | Reject restarts the same phase | Not previous phase |
| BR-5 | Idempotency prevents double-approve | `hash(issue_id + comment_id + command)` |
| BR-6 | Global actions: status, cancel, cleanup | Available at any phase |

---

## 6. Non-Functional Requirements

| NFR | Target | Measurement |
|-----|--------|-------------|
| Approval latency | < 2s | Webhook + lock + state update |
| Status response | < 1s | Read state, format comment |

---

## 7. Data & Interfaces

### Inputs
| Name | Type | Source | Validation |
|------|------|--------|------------|
| `comment.body` | string | Gitea webhook | Regex + role in APPROVAL_ROLES |
| `comment.id` | int | Gitea webhook | Idempotency key |

### Outputs
| Name | Type | Destination | Format |
|------|------|-------------|--------|
| Progress comment | Markdown | Gitea issue | Bot comment |
| Updated state | JSON | `.agent-workflow/<id>/state.json` | WorkflowState |

### State Changes
| Store | Change | Trigger |
|-------|--------|---------|
| `state.json` | status=IN_PROGRESS, current_role=next | Approve |
| `state.json` | status=IN_PROGRESS, current_role=same | Reject |
| `state.json` | status=FAILED | Cancel |

---

## 8. Security & Privacy

| Aspect | Requirement |
|--------|-------------|
| Authentication | HMAC + user whitelist |
| Authorization | Only whitelisted users; only current phase role |
| Data Protection | No secrets in comments |
| Audit | All approval/reject logged with user, timestamp |

---

## 9. Traceability

| Links |
|-------|
| **Requirements**: DESIGN.md §3.2, §5.3 |
| **Design**: state-diagram.md (ARCH_HUMAN_REVIEW, CODE_HUMAN_REVIEW, DEVOPS_HUMAN_REVIEW) |
| **Code**: `src/orchestra/router/endpoints.py::resume`, `src/orchestra/webhook_processor.py`, `src/orchestra/constants.py:30-36,222` |
| **Tests**: `tests/test_orchestra_router.py`, `tests/e2e/test_orchestra_e2e.py` |
| **ADR**: `docs/adr/0001-record-architecture-decisions.md` |

---

## 10. Open Questions / Risks

| ID | Question / Risk | Owner | Status |
|----|-----------------|-------|--------|
| Q1 | Should reject allow "go back to previous phase"? | — | Current: restart same phase only |
| Q2 | Timeout for approval (auto-reject)? | — | Not implemented; manual only |

---

## 11. Change Log

| Version | Date | Author | Changes |
|---------|------|--------|---------|
| 1.0 | 2026-12-18 | | Initial from DESIGN.md |

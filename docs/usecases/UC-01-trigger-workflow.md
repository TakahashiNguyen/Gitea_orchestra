# UC-01: Trigger Workflow

**Version**: 1.0  
**Date**: 2026-12-18  
**Status**: Implemented  
**Priority**: High  

---

## 1. Summary

| Attribute | Value |
|-----------|-------|
| **Actor(s)** | Primary: User; Secondary: Gitea Server |
| **Trigger** | User posts `/orchestra <role> <action> [args]` comment on issue |
| **Preconditions** | User in `orchestra_allowed_users`; issue exists; no duplicate idempotency key |
| **Postconditions** | `.agent-workflow/<issue_id>/` created; state = PENDING; Architect phase ready |
| **Guarantees** | Idempotent (same comment → no duplicate); mutually exclusive per role (file lock) |

---

## 2. Basic Flow (Happy Path)

```plantuml
@startuml
    participant User
    participant Gitea
    participant WH as Webhook Handler
    participant LP as Lock & Idempotency
    participant SM as State Manager
    User->>Gitea: POST comment "/orchestra architect analyze"
    Gitea->>WH: POST /webhook (issue_comment.created)
    WH->>WH: HMAC verify, whitelist, anti-loop
    WH->>LP: parse command, check idempotency
    LP->>LP: acquire file lock (architect)
    LP->>SM: create .agent-workflow/<id>/, state=PENDING
    SM-->>WH: WorkflowState
    WH-->>Gitea: 200 OK (async background)
    WH->>WH: spawn workflow task (Architect)
@enduml```

| Step | Actor | Action | System Response |
|------|-------|--------|-----------------|
| 1 | User | Comment `/orchestra architect analyze` on issue #42 | — |
| 2 | Gitea | Deliver webhook to `/webhook` | — |
| 3 | Webhook Handler | Verify HMAC, user whitelist, not bot, event=issue_comment.created | Reject 4xx if fail |
| 4 | Command Parser | Extract role=architect, action=analyze | Invalid → comment error |
| 5 | Idempotency | `key = hash(issue_id + comment_id + "architect analyze")` | Duplicate → log, return 200 |
| 6 | Lock Manager | Try acquire `.agent-workflow/42/locks/architect.lock` | Busy → retry/backoff |
| 7 | State Manager | Create dir, write `state.json` (status=PENDING, current_role=architect) | — |
| 8 | Orchestrator | Start Architect phase in background | — |

---

## 3. Alternative / Error Flows

| Flow | Trigger | Behavior |
|------|---------|----------|
| A1 | Duplicate idempotency key | Log "duplicate detected", return 200 OK, no state change |
| A2 | Lock busy (another role running) | Exponential backoff retry (max `JOB_TIMEOUT_SECONDS`) |
| E1 | HMAC verification fail | Return 401, log security event |
| E2 | User not whitelisted | Return 403, comment "not authorized" on issue |
| E3 | Bot comment (anti-loop) | Silently ignore, return 200 |
| E4 | Invalid command syntax | Comment "usage: /orchestra <role> <action> [args]" on issue |
| E5 | Role not in sequence | Comment "role X not available at this phase" |

---

## 4. Business Rules & Constraints

| Rule | Description | Enforcement |
|------|-------------|-------------|
| BR-1 | Only `issue_comment.created` triggers workflow | `ALLOWED_WEBHOOK_EVENTS`, `ALLOWED_ISSUE_COMMENT_ACTIONS` |
| BR-2 | One workflow per issue at a time | File lock per role + global workflow state |
| BR-3 | Idempotency key prevents double-processing | `hash(issue_id + comment_id + command)` stored in state |
| BR-4 | Slash command only on issues (not PR comments) | Webhook handler filters `issue_comment` only |
| BR-5 | Whitelist users only | `orchestra_allowed_users` setting |

---

## 5. Non-Functional Requirements

| NFR | Target | Measurement |
|-----|--------|-------------|
| Webhook latency | < 500ms | 200 OK returned before background processing |
| Idempotency check | < 50ms | File read + hash compare |
| Lock acquisition | < 5s typical | File lock with polling |

---

## 6. Data & Interfaces

### Inputs
| Name | Type | Source | Validation |
|------|------|--------|------------|
| `comment.body` | string | Gitea webhook | Regex `^/orchestra\s+(\w+)\s+(\w+)(?:\s+(.*))?$` |
| `comment.id` | int | Gitea webhook | Used in idempotency key |
| `issue.number` | int | Gitea webhook | Directory name |

### Outputs
| Name | Type | Destination | Format |
|------|------|-------------|--------|
| `state.json` | JSON | `.agent-workflow/<id>/` | `WorkflowState` model |
| Lock file | JSON | `.agent-workflow/<id>/locks/architect.lock` | `{holder_role, acquired_at, expires_at, pid}` |

### State Changes
| Store | Change | Trigger |
|-------|--------|---------|
| `.agent-workflow/<id>/` | Created | First valid command |
| `state.json` | status=PENDING, current_role=architect | Lock acquired |

---

## 7. Security & Privacy

| Aspect | Requirement |
|--------|-------------|
| Authentication | Gitea HMAC signature (`X-Gitea-Signature`) |
| Authorization | `orchestra_allowed_users` whitelist |
| Data Protection | No secrets in webhook payload; secret redaction on state write |
| Audit | All webhook events logged with delivery ID |

---

## 8. Traceability

| Links |
|-------|
| **Requirements**: DESIGN.md §3, §8 |
| **Design**: state-diagram.md (ISSUE_CREATED → INIT_STATE) |
| **Code**: `src/webhook/webhook.py`, `src/orchestra/webhook_processor.py`, `src/orchestra/constants.py` |
| **Tests**: `tests/test_webhook_handler.py`, `tests/e2e/test_orchestra_e2e.py::test_orchestra_webhook_test_endpoint` |
| **ADR**: `docs/adr/0001-record-architecture-decisions.md` |

---

## 9. Open Questions / Risks

| ID | Question / Risk | Owner | Status |
|----|-----------------|-------|--------|
| Q1 | Should idempotency key include trigger_role or full command? | — | Current: full command |
| Q2 | Lock TTL handling for crashed agents | — | `expires_at` in lock file |

---

## 10. Change Log

| Version | Date | Author | Changes |
|---------|------|--------|---------|
| 1.0 | 2026-12-18 | | Initial from DESIGN.md |

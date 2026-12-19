# UC-08: Merge & Release

**Version**: 1.0  
**Date**: 2026-12-18  
**Status**: Implemented  
**Priority**: High  

---

## 1. Summary

| Attribute | Value |
|-----------|-------|
| **Actor(s)** | Primary: User; Secondary: Gitea (webhook), Orchestrator (cleanup) |
| **Trigger** | User merges PR `develop` → `main` on Gitea |
| **Preconditions** | UC-06 complete; state=WAIT_USER_MERGE; develop→main PR exists |
| **Postconditions** | Sandbox deleted; locks released; state archived; workflow complete |
| **Guarantees** | No agent merges (forbidden); cleanup triggered by PR merged webhook |

---

## 2. Basic Flow (Happy Path)

```plantuml
@startuml
    participant User
    participant Gitea
    participant WH as Webhook Handler
    participant SE as SandboxExecutor
    participant LM as Lock Manager
    participant SM as State Manager
    participant FS as .agent-workflow
    User->>Gitea: Merge PR develop -> main (via Web UI)
    Gitea->>WH: POST /webhook (pull_request.merged)
    WH->>WH: Verify HMAC, action=merged, base=main, head=develop
    WH->>SE: cleanup(issue_id)
    SE->>SE: rm -rf /tmp/orchestra-sandbox/<issue_id>/
    WH->>LM: release_all_locks(issue_id)
    LM->>FS: rm .agent-workflow/<issue_id>/locks/*.lock
    WH->>SM: archive_state(issue_id)
    SM->>FS: mv .agent-workflow/<issue_id>/ -> .agent-workflow/archive/<issue_id>/
    WH->>Gitea: Comment "Release complete. Workflow archived."
@enduml```

| Step | Actor | Action | System Response |
|------|-------|--------|-----------------|
| 1 | User | Click "Merge" on develop→main PR | — |
| 2 | Gitea | Send `pull_request.merged` webhook | — |
| 3 | Webhook Handler | Verify, filter action=merged | Ignore other PR actions |
| 4 | SandboxExecutor | Delete sandbox workspace | `rm -rf /tmp/orchestra-sandbox/<id>/` |
| 5 | Lock Manager | Release all role locks | Delete lock files |
| 6 | State Manager | Archive workflow state | Move to `archive/<id>/` |
| 7 | Orchestrator | Post completion comment | User sees "Release complete" |

---

## 3. Alternative / Error Flows

| Flow | Trigger | Behavior |
|------|---------|----------|
| A1 | TTL expiry (7 days) | Cron job runs cleanup, archives state |
| A2 | User comments `/orchestra cleanup` | Manual cleanup, same as merge |
| A3 | User closes issue without merge | State=FAILED, cleanup triggered |
| E1 | Sandbox deletion fails (permission) | Log error, continue; manual cleanup needed |
| E2 | Lock release fails | Log, continue; locks auto-expire via `expires_at` |
| E3 | Archive fails (disk full) | Log critical, alert; state remains in place |

---

## 4. Business Rules & Constraints

| Rule | Description | Enforcement |
|------|-------------|-------------|
| BR-1 | No agent may merge PRs | `merge_pull_request` in `FORBIDDEN_TOOLS` |
| BR-2 | Release gate = user merges develop→main | Only this action triggers cleanup |
| BR-3 | Cleanup triggered by `pull_request.merged` webhook | `ALLOWED_PR_ACTIONS = ("merged",)` |
| BR-4 | Sandbox TTL = 7 days default | `orchestra_sandbox_ttl_days` config |
| BR-5 | State archived (not deleted) | Move to `archive/` for audit |

---

## 5. Non-Functional Requirements

| NFR | Target | Measurement |
|-----|--------|-------------|
| Cleanup latency | < 30s | Sandbox rm + lock rm + archive |
| Archive durability | 100% | Move (atomic rename) on same FS |
| TTL enforcement | Daily | Cron or background task |

---

## 6. Data & Interfaces

### Inputs
| Name | Type | Source | Validation |
|------|------|--------|------------|
| PR merged payload | JSON | Gitea webhook | `action=merged`, `base=main`, `head=develop` |
| Issue ID | int | From PR metadata or state | Required |

### Outputs
| Name | Type | Destination | Format |
|------|------|-------------|--------|
| Completion comment | Markdown | Gitea issue | Bot comment |
| Archived state | Dir | `.agent-workflow/archive/<id>/` | Full state tree |

### State Changes
| Store | Change | Trigger |
|-------|--------|---------|
| Sandbox workspace | Deleted | Cleanup |
| Lock files | Deleted | Cleanup |
| `.agent-workflow/<id>/` | Moved to archive/ | Cleanup |

---

## 7. Security & Privacy

| Aspect | Requirement |
|--------|-------------|
| Authentication | HMAC on webhook |
| Authorization | User merges via Gitea UI (Gitea RBAC) |
| Data Protection | Archive retains secrets (redacted); no new exposure |
| Audit | Full workflow history preserved in archive |

---

## 8. Traceability

| Links |
|-------|
| **Requirements**: DESIGN.md §5.1, §7.4, §12 |
| **Design**: state-diagram.md (WAIT_USER_MERGE, USER_MERGED, CLEANUP_SANDBOX, CLEANUP_LOCKS) |
| **Code**: `src/webhook/webhook.py` (pull_request handler), `src/orchestra/sandbox/cleanup.py`, `src/orchestra/workflow_executor.py::_complete_workflow`, `src/orchestra/constants.py:151,199` |
| **Tests**: `tests/test_webhook_handler.py`, `tests/e2e/test_orchestra_e2e.py` |
| **ADR**: `docs/adr/0001-record-architecture-decisions.md` |

---

## 9. Open Questions / Risks

| ID | Question / Risk | Owner | Status |
|----|-----------------|-------|--------|
| Q1 | Should archive be compressed (tar.gz)? | — | Not for MVP |
| Q2 | Retention policy for archives | — | Not defined |

---

## 10. Change Log

| Version | Date | Author | Changes |
|---------|------|--------|---------|
| 1.0 | 2026-12-18 | | Initial from DESIGN.md |

# UC-02: Architecture Proposal

**Version**: 1.0  
**Date**: 2026-12-18  
**Status**: Implemented  
**Priority**: High  

---

## 1. Summary

| Attribute | Value |
|-----------|-------|
| **Actor(s)** | Primary: Architect Agent; Secondary: User (approval) |
| **Trigger** | UC-01 complete, state.current_role = architect |
| **Preconditions** | `.agent-workflow/<id>/` exists; lock held by architect; state=IN_PROGRESS |
| **Postconditions** | `proposals/architect.json` written; docs/architecture/, docs/usecases/ updated; state=AWAITING_APPROVAL |
| **Guarantees** | Consolidated docs (not per-issue); ADRs append-only; diagrams generated |

---

## 2. Basic Flow (Happy Path)

```plantuml
@startuml
    participant WF as WorkflowExecutor
    participant ARC as Architect Agent
    participant MCP as MCP Client
    participant GH as Gitea
    participant SM as State Manager
    participant FS as .agent-workflow
    WF->>ARC: run(propose, analyze)
    ARC->>MCP: get_issue, list_pull_requests, get_repository_tree
    MCP->>GH: REST calls
    GH-->>MCP: issue, repo context
    ARC->>ARC: analyze requirements
    ARC->>ARC: generate proposal (overview, ADRs, components, tech_stack, diagrams)
    ARC->>FS: write proposals/architect.json
    ARC->>MCP: create_or_update_file (docs/architecture/overview.md)
    ARC->>MCP: create_or_update_file (docs/architecture/adr/NNNN-*.md)
    ARC->>MCP: create_or_update_file (docs/usecases/use-case.md)
    ARC-->>WF: ArchitectProposal
    WF->>SM: update state (status=AWAITING_APPROVAL)
    WF->>GH: comment "Architecture ready. Approve: /orchestra architect approve"
@enduml```

| Step | Actor | Action | System Response |
|------|-------|--------|-----------------|
| 1 | Orchestrator | Invoke Architect in propose mode | — |
| 2 | Architect | Read issue, repo context via MCP | — |
| 3 | Architect | Analyze, generate full proposal | — |
| 4 | Architect | Write `proposals/architect.json` to state | — |
| 5 | Architect | Push consolidated docs to `develop` via MCP | `docs/architecture/overview.md`, `docs/architecture/adr/NNNN-*.md`, `docs/usecases/use-case.md` |
| 5 | Orchestrator | Set state = AWAITING_APPROVAL, current_role=architect | — |
| 6 | Orchestrator | Post approval request comment on issue | User sees `/orchestra architect approve` |

---

## 3. Alternative / Error Flows

| Flow | Trigger | Behavior |
|------|---------|----------|
| A1 | User requests changes (`/orchestra architect revise`) | Orchestrator restarts Architect phase with feedback |
| E1 | Guardrail fails (invalid structure, missing diagrams) | State = FAILED, comment error, no approval requested |
| E2 | MCP write fails (permissions, conflict) | Retry with backoff; fail phase after max retries |
| E3 | Architect agent error (LLM failure) | Catch, log, state = FAILED, notify user |

---

## 4. Business Rules & Constraints

| Rule | Description | Enforcement |
|------|-------------|-------------|
| BR-1 | Docs are consolidated: single `docs/architecture/overview.md` | Architect writes to fixed paths on `develop` branch |
| BR-2 | ADRs are append-only: new file per decision | `docs/architecture/adr/NNNN-title.md`, never edit existing |
| BR-3 | Diagrams must be valid Mermaid | Architect generates; guardrail validates |
| BR-4 | Human approval required before Coder | `REQUIRE_APPROVAL["architect"] = true` |
| BR-5 | Proposal immutable once written | `proposals/architect.json` not modified; new phase = new proposal |

---

## 5. Non-Functional Requirements

| NFR | Target | Measurement |
|-----|--------|-------------|
| Proposal generation | < 5 min | LLM latency + MCP calls |
| Doc write (3-5 files) | < 30s | MCP latency |
| Diagram validity | 100% | Guardrail parses Mermaid |

---

## 6. Data & Interfaces

### Inputs
| Name | Type | Source | Validation |
|------|------|--------|------------|
| Issue details | JSON | MCP `get_issue` | Required fields |
| Repo tree | JSON | MCP `get_repository_tree` | — |
| Existing PRs | list | MCP `list_pull_requests` | — |

### Outputs
| Name | Type | Destination | Format |
|------|------|-------------|--------|
| `ArchitectProposal` | JSON | `.agent-workflow/<id>/proposals/architect.json` | Pydantic model |
| `overview.md` | Markdown | `docs/architecture/overview.md` (develop branch) | Mermaid + text |
| `NNNN-*.md` | Markdown | `docs/architecture/adr/NNNN-*.md` (develop) | ADR format |
| `use-case.md` | Markdown | `docs/usecases/use-case.md` (develop) | Activity + sequence + components |

### State Changes
| Store | Change | Trigger |
|-------|--------|---------|
| `proposals/architect.json` | Created | Architect completes |
| `state.json` | status=AWAITING_APPROVAL | Guardrail pass |
| `context.md` | Appended with summary | Each phase |

---

## 7. Security & Privacy

| Aspect | Requirement |
|--------|-------------|
| Authentication | MCP uses `GITEA_RUNNER_TOKEN` |
| Authorization | Architect propose: read-only tools; apply: write docs only |
| Data Protection | Secret redaction before writing docs/state |
| Audit | All MCP calls logged with role, action, timestamp |

---

## 8. Traceability

| Links |
|-------|
| **Requirements**: DESIGN.md §2.1, §4.1, §5.1, §6 |
| **Design**: state-diagram.md (ARCHITECT_PROPOSE), architecture/overview.md |
| **Code**: `src/orchestra/agents/architect.py`, `src/orchestra/workflow_executor.py::_run_architect_phase`, `src/orchestra/state/new_models/workflow_state.py::ArchitectProposal` |
| **Prompts**: `.claude/prompts/architect.md` |
| **Tests**: `tests/test_agents.py::test_architect_agent`, `tests/test_gitea_orchestra_agent.py` |
| **ADR**: `docs/adr/0001-record-architecture-decisions.md` |

---

## 9. Open Questions / Risks

| ID | Question / Risk | Owner | Status |
|----|-----------------|-------|--------|
| Q1 | Should Architect create design PR or push directly to develop? | — | Current: push to develop |
| Q2 | ADR numbering scheme (sequential vs timestamp) | — | Sequential 0001, 0002... |

---

## 10. Change Log

| Version | Date | Author | Changes |
|---------|------|--------|---------|
| 1.0 | 2026-12-18 | | Initial from DESIGN.md |

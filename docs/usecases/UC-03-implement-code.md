# UC-03: Implement Code

**Version**: 1.0  
**Date**: 2026-12-18  
**Status**: Implemented  
**Priority**: High  

---

## 1. Summary

| Attribute | Value |
|-----------|-------|
| **Actor(s)** | Primary: Coder Agent; Secondary: User (approval) |
| **Trigger** | UC-02 approved, state.current_role = coder |
| **Preconditions** | Architect proposal exists; lock held by coder; sandbox ready |
| **Postconditions** | Feature branch pushed; PR to develop created; state=AWAITING_APPROVAL |
| **Guarantees** | Runs in gVisor sandbox; tests/lint/type-check pass; no secrets in sandbox |

---

## 2. Basic Flow (Happy Path)

```plantuml
@startuml
    participant WF as WorkflowExecutor
    participant COD as Coder Agent
    participant SBX as SandboxExecutor
    participant MCP as MCP Client
    participant GH as Gitea
    participant SM as State Manager
    WF->>SBX: setup_workspace(issue_id)
    SBX->>GH: git clone --depth=1 --branch=develop
    SBX->>SBX: checkout -b feature/issue-<id>
    SBX-->>WF: sandbox ready
    WF->>COD: run(apply, implement)
    COD->>SBX: read ArchitectProposal from state
    COD->>COD: create implementation plan
    COD->>SBX: write code files (Claude CLI)
    COD->>SBX: run pytest, ruff, mypy
    SBX-->>COD: test results
    COD->>SBX: git commit, push origin feature/issue-<id>
    COD->>MCP: create_pull_request (feature -> develop)
    MCP->>GH: PR created
    COD->>SM: write proposals/coder.json
    COD-->>WF: CoderProposal
    WF->>SM: update state (status=AWAITING_APPROVAL)
    WF->>GH: comment "Code ready. Approve: /orchestra coder approve"
@enduml```

| Step | Actor | Action | System Response |
|------|-------|--------|-----------------|
| 1 | Orchestrator | Setup sandbox workspace | Clone repo, create branch |
| 2 | Orchestrator | Invoke Coder in apply mode | — |
| 3 | Coder | Read ArchitectProposal from state | — |
| 4 | Coder | Generate implementation plan | — |
| 5 | Coder | Write code via Claude CLI in sandbox | Files in sandbox workspace |
| 6 | Coder | Run tests, lint, type-check in sandbox | Pass → continue; Fail → fix loop |
| 7 | Coder | Commit, push to feature branch | `git push origin feature/issue-<id>` |
| 8 | Coder | Create PR to develop via MCP | PR # created |
| 9 | Coder | Write `proposals/coder.json` | — |
| 10 | Orchestrator | State = AWAITING_APPROVAL | — |
| 11 | Orchestrator | Post approval request | User sees `/orchestra coder approve` |

---

## 3. Alternative / Error Flows

| Flow | Trigger | Behavior |
|------|---------|----------|
| A1 | Tests fail | Coder fixes, re-runs (internal loop, not counted in MAX_FEEDBACK_LOOPS) |
| A2 | User requests changes (`/orchestra coder fix`) | Coder restarts with feedback |
| E1 | Sandbox setup fails (clone, gVisor) | State = FAILED, notify user |
| E2 | Guardrail fails (compile/test/lint) | State = FAILED, comment details |
| E3 | MCP PR create fails | Retry; fail after max retries |

---

## 4. Business Rules & Constraints

| Rule | Description | Enforcement |
|------|-------------|-------------|
| BR-1 | Code runs in gVisor sandbox | `SandboxExecutor` uses `runsc` |
| BR-2 | Shallow clone of develop branch | `git clone --depth=1 --branch=develop` |
| BR-3 | Branch naming: `feature/issue-<id>` | Enforced in `SandboxExecutor` |
| BR-4 | All checks must pass: pytest, ruff, mypy | Guardrail in `workflow_executor.py` |
| BR-5 | Human approval required before Reviewer | `REQUIRE_APPROVAL["coder"] = true` |
| BR-6 | No secrets in sandbox | `.claude/` minimal config only; secret redaction |

---

## 5. Non-Functional Requirements

| NFR | Target | Measurement |
|-----|--------|-------------|
| Sandbox setup | < 60s | Clone + branch |
| Code generation | < 10 min | LLM + file writes |
| Test/lint/typecheck | < 5 min | Sandbox execution |
| PR creation | < 10s | MCP call |

---

## 6. Data & Interfaces

### Inputs
| Name | Type | Source | Validation |
|------|------|--------|------------|
| `ArchitectProposal` | JSON | `.agent-workflow/<id>/proposals/architect.json` | Pydantic model |
| Repo code | Files | Sandbox `repo/` | — |

### Outputs
| Name | Type | Destination | Format |
|------|------|-------------|--------|
| `CoderProposal` | JSON | `.agent-workflow/<id>/proposals/coder.json` | Pydantic model |
| Feature branch | Git ref | Gitea | `feature/issue-<id>` |
| PR to develop | PR | Gitea | MCP `create_pull_request` |
| Code files | Files | Feature branch (via sandbox push) | Source code |

### State Changes
| Store | Change | Trigger |
|-------|--------|---------|
| `proposals/coder.json` | Created | Coder completes |
| `state.json` | status=AWAITING_APPROVAL | Guardrail pass |
| Sandbox workspace | Populated | Setup + code gen |

---

## 7. Security & Privacy

| Aspect | Requirement |
|--------|-------------|
| Authentication | MCP uses `GITEA_RUNNER_TOKEN`; sandbox uses git credentials |
| Authorization | Coder apply: write feature branch, create PR to develop |
| Data Protection | No tokens in sandbox; secret redaction on all writes |
| Audit | All sandbox commands logged; MCP calls traced |

---

## 8. Traceability

| Links |
|-------|
| **Requirements**: DESIGN.md §4.1, §5.1, §7 |
| **Design**: state-diagram.md (CODER_PROPOSE), architecture/deployment.md |
| **Code**: `src/orchestra/agents/coder.py`, `src/orchestra/workflow_executor.py::_run_coder_phase`, `src/orchestra/sandbox/` |
| **Prompts**: `.claude/prompts/coder.md` |
| **Tests**: `tests/test_sandbox_executor.py`, `tests/test_sandbox.py`, `tests/test_agents.py::test_coder_agent` |
| **ADR**: `docs/adr/0001-record-architecture-decisions.md` |

---

## 9. Open Questions / Risks

| ID | Question / Risk | Owner | Status |
|----|-----------------|-------|--------|
| Q1 | Should Coder run tests in parallel? | — | Sequential for now |
| Q2 | Sandbox disk quota / cleanup on failure | — | TTL + manual cleanup command |

---

## 10. Change Log

| Version | Date | Author | Changes |
|---------|------|--------|---------|
| 1.0 | 2026-12-18 | | Initial from DESIGN.md |

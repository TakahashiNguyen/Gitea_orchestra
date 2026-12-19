# UC-05: Prepare Deployment

**Version**: 1.0  
**Date**: 2026-12-18  
**Status**: Implemented  
**Priority**: High  

---

## 1. Summary

| Attribute | Value |
|-----------|-------|
| **Actor(s)** | Primary: DevOps Agent; Secondary: User (approval) |
| **Trigger** | UC-04 passed, state.current_role = devops |
| **Preconditions** | Feature branch PR approved; lock held by devops |
| **Postconditions** | CI pipeline, K8s manifests, deploy config on feature branch; state=AWAITING_APPROVAL |
| **Guarantees** | Config valid; secrets managed; PR to develop |

---

## 2. Basic Flow (Happy Path)

```plantuml
@startuml
    participant WF as WorkflowExecutor
    participant DEV as DevOps Agent
    participant MCP as MCP Client
    participant GH as Gitea
    participant SM as State Manager
    WF->>DEV: run(apply, deploy)
    DEV->>MCP: get_pull_request (diff, files)
    DEV->>DEV: analyze deployment needs
    DEV->>DEV: generate/update CI pipeline (.github/workflows/)
    DEV->>DEV: generate K8s manifests (k8s/) if needed
    DEV->>DEV: update deploy config (deploy/, Dockerfile)
    DEV->>MCP: create_or_update_file (CI, K8s, config)
    DEV->>MCP: create_pull_request (feature -> develop)
    DEV->>SM: write proposals/devops.json
    DEV-->>WF: DevOpsProposal
    WF->>SM: update state (status=AWAITING_APPROVAL)
    WF->>GH: comment "Deployment config ready. Approve: /orchestra devops approve"
@enduml```

| Step | Actor | Action | System Response |
|------|-------|--------|-----------------|
| 1 | Orchestrator | Invoke DevOps in apply mode | — |
| 2 | DevOps | Analyze PR, repo for deployment needs | — |
| 3 | DevOps | Generate CI pipeline (GitHub Actions / Gitea Actions) | `.github/workflows/*.yml` |
| 4 | DevOps | Generate K8s manifests if needed | `k8s/*.yaml` |
| 5 | DevOps | Update deployment config | `deploy/`, `Dockerfile`, etc. |
| 6 | DevOps | Push files to feature branch via MCP | Files on `feature/issue-<id>` |
| 7 | DevOps | Create/update PR to develop | PR # |
| 8 | DevOps | Write `proposals/devops.json` | — |
| 9 | Orchestrator | State = AWAITING_APPROVAL | — |
| 10 | Orchestrator | Post approval request | User sees `/orchestra devops approve` |

---

## 3. Alternative / Error Flows

| Flow | Trigger | Behavior |
|------|---------|----------|
| A1 | User requests changes (`/orchestra devops config`) | DevOps restarts with feedback |
| E1 | Guardrail fails (config invalid, secrets exposed) | State = FAILED, comment details |
| E2 | MCP write fails | Retry; fail after max retries |
| E3 | No deployment needed (library) | DevOps proposes minimal/no config; guardrail passes |

---

## 4. Business Rules & Constraints

| Rule | Description | Enforcement |
|------|-------------|-------------|
| BR-1 | Human approval required before Security | `REQUIRE_APPROVAL["devops"] = true` |
| BR-2 | CI must pass on feature branch | Guardrail validates `.github/workflows/` syntax |
| BR-3 | Secrets in config → managed via Gitea Actions secrets | DevOps references `${{ secrets.X }}` |
| BR-4 | K8s manifests optional | Only if `tech_stack.infrastructure` includes k8s |
| BR-5 | PR target is develop (not main) | `FORBIDDEN_TOOLS` blocks `merge_pull_request` |

---

## 5. Non-Functional Requirements

| NFR | Target | Measurement |
|-----|--------|-------------|
| Config generation | < 3 min | LLM + file writes |
| PR creation | < 10s | MCP call |
| Guardrail validation | < 30s | YAML lint + schema check |

---

## 6. Data & Interfaces

### Inputs
| Name | Type | Source | Validation |
|------|------|--------|------------|
| PR diff + files | JSON | MCP `get_pull_request`, `get_file_contents` | — |
| Architect/Coder proposals | JSON | `.agent-workflow/<id>/proposals/` | Pydantic |
| Tech stack | JSON | `ArchitectProposal.tech_stack` | — |

### Outputs
| Name | Type | Destination | Format |
|------|------|-------------|--------|
| `DevOpsProposal` | JSON | `.agent-workflow/<id>/proposals/devops.json` | Pydantic |
| CI workflow | YAML | `.github/workflows/*.yml` (feature branch) | GitHub Actions |
| K8s manifests | YAML | `k8s/*.yaml` (feature branch) | Kubernetes |
| Deploy config | Various | `deploy/`, `Dockerfile` (feature branch) | — |

### State Changes
| Store | Change | Trigger |
|-------|--------|---------|
| `proposals/devops.json` | Created | DevOps completes |
| `state.json` | status=AWAITING_APPROVAL | Guardrail pass |
| Feature branch | Files added | MCP writes |

---

## 7. Security & Privacy

| Aspect | Requirement |
|--------|-------------|
| Authentication | MCP token |
| Authorization | DevOps apply: write CI/K8s/config on feature branch |
| Data Protection | No hardcoded secrets; reference Gitea Actions secrets |
| Audit | All config changes traceable via PR |

---

## 8. Traceability

| Links |
|-------|
| **Requirements**: DESIGN.md §4.1, §5.1, §7 |
| **Design**: state-diagram.md (DEVOPS_PROPOSE) |
| **Code**: `src/orchestra/agents/devops.py`, `src/orchestra/workflow_executor.py::_run_devops_phase` |
| **Prompts**: `.claude/prompts/devops.md` |
| **Tests**: `tests/test_agents.py::test_devops_agent` |
| **ADR**: `docs/adr/0001-record-architecture-decisions.md` |

---

## 9. Open Questions / Risks

| ID | Question / Risk | Owner | Status |
|----|-----------------|-------|--------|
| Q1 | Support for Gitea Actions vs GitHub Actions syntax | — | Gitea Actions compatible |
| Q2 | Multi-environment configs (staging/prod) | — | Single env for MVP |

---

## 10. Change Log

| Version | Date | Author | Changes |
|---------|------|--------|---------|
| 1.0 | 2026-12-18 | | Initial from DESIGN.md |

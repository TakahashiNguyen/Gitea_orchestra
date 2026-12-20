# UC-06: Security Scan Loop

**Version**: 1.0  
**Date**: 2026-12-18  
**Status**: Implemented  
**Priority**: High  

---

## 1. Summary

| Attribute | Value |
|-----------|-------|
| **Actor(s)** | Primary: Security Agent; Targets: Architect, Coder, DevOps (autonomous) |
| **Trigger** | UC-05 approved, state.current_role = security |
| **Preconditions** | DevOps PR approved; lock held by security |
| **Postconditions** | No critical findings OR loop cap reached → user pinged |
| **Guarantees** | No human gate; max 3 iterations per target; findings routed by kind |

---

## 2. Basic Flow (Happy Path - Clean)

```plantuml
@startuml
    participant WF as WorkflowExecutor
    participant SEC as Security Agent
    participant MCP as MCP Client
    participant GH as Gitea
    participant SM as State Manager
    WF->>SEC: run(propose, scan)
    SEC->>MCP: get_pull_request (full diff)
    SEC->>MCP: get_file_contents (key files)
    SEC->>SEC: SAST, dependency scan, threat model
    SEC->>MCP: pull_request_review_write (security review)
    SEC->>SM: write proposals/security.json (vulns=[], threat_model=clean)
    SEC-->>WF: SecurityProposal(clean=true)
    WF->>SM: state=COMPLETED
    WF->>GH: comment "All guardrails passed. Ready to merge develop -> main"
@enduml```

---

## 3. Feedback Loop Flow (Findings Exist)

```plantuml
@startuml
    participant WF as WorkflowExecutor
    participant SEC as Security Agent
    participant ARC as Architect Agent
    participant COD as Coder Agent
    participant DEV as DevOps Agent
    participant MCP as MCP Client
    participant GH as Gitea
    participant SM as State Manager
    loop while findings AND loops < 3
        WF->>SEC: run(propose, scan)
        SEC->>MCP: fetch PR diff + repo
        SEC->>SEC: SAST, deps, threat model
        SEC->>MCP: post security review
        SEC->>SM: write security.json
        SEC-->>WF: SecurityProposal(vulns, threat_model)
        par design/threat-model findings
            WF->>ARC: run(apply, revise, threat-model)
            ARC->>SM: read ArchitectProposal
            ARC->>ARC: update threat model / ADRs
            ARC->>MCP: push updated docs/architecture/
            ARC->>SM: write updated architect.json
        and code vulnerabilities
            WF->>COD: run(apply, fix, vulnerabilities)
            COD->>COD: remediate vulns
            COD->>MCP: push, update PR
            COD->>SM: write updated coder.json
        and infra/config findings
            WF->>DEV: run(apply, config, findings)
            DEV->>DEV: fix CI/K8s/secrets
            DEV->>MCP: push, update PR
            DEV->>SM: write updated devops.json
        end
        WF->>WF: loops++
    end
    alt loops >= 3
        WF->>GH: comment "MAX_FEEDBACK_LOOPS reached. Residual risk: ..."
        WF->>SM: state=AWAITING_USER (PING_USER_SEC)
    else clean
        WF->>SM: state=COMPLETED
    end
@enduml```

| Step | Actor | Action | System Response |
|------|-------|--------|-----------------|
| 1 | Orchestrator | Invoke Security in propose mode | — |
| 2 | Security | SAST, dependency scan, threat model | — |
| 3 | Security | Post security review on PR | Findings visible |
| 4 | Security | Write `security.json` | — |
| 5 | Orchestrator | Route findings by kind | `FEEDBACK_TARGETS` in constants |
| 6a | Architect | Fix threat-model / ADR issues | If design findings |
| 6b | Coder | Remediate code vulnerabilities | If code findings |
| 6c | DevOps | Fix CI/K8s/secrets config | If infra findings |
| 7 | Orchestrator | Increment loop counter, re-scan | — |
| 8 | Loop cap | If loops >= 3: ping user, pause | User must instruct |

---

## 4. Finding Routing (FEEDBACK_TARGETS)

| Finding Kind | Target Role | Example |
|--------------|-------------|---------|
| Threat model, ADR, design flaw | Architect | Missing authz in architecture |
| SAST vuln, insecure code pattern | Coder | SQL injection, hardcoded secret |
| CI misconfig, missing K8s policy, secret in config | DevOps | No SAST step, secret in Dockerfile |

Defined in `src/orchestra/constants.py:228-231`:
```python
FEEDBACK_TARGETS = {
    "reviewer": ("coder",),
    "security": ("architect", "coder", "devops"),
}
```

---

## 5. Alternative / Error Flows

| Flow | Trigger | Behavior |
|------|---------|----------|
| A1 | Target role fix fails | Log, continue loop (counts as iteration) |
| A2 | User replies `/orchestra security approve` | Accept residual risk, advance to complete |
| A3 | User replies `/orchestra <role> fix --focus=X` | Restart target with guidance |
| E1 | Security agent error | State = FAILED, notify user |
| E3 | Scan timeout | Partial results; continue |

---

## 6. Business Rules & Constraints

| Rule | Description | Enforcement |
|------|-------------|-------------|
| BR-1 | No human approval gate for Security | `REQUIRE_APPROVAL["security"] = false` |
| BR-2 | Direct Security → target role interaction | Via state files, no orchestrator mediation |
| BR-3 | Max 3 iterations per target | `MAX_FEEDBACK_LOOPS = 3` global cap |
| BR-4 | Loop cap → user ping | Orchestrator posts comment, pauses at PING_USER_SEC |
| BR-5 | User can accept residual risk | `/orchestra security approve` skips remaining |
| BR-6 | One loop = all target fixes + re-scan | Incremented after all targets push + before next Security run |

---

## 7. Non-Functional Requirements

| NFR | Target | Measurement |
|-----|--------|-------------|
| Scan latency | < 5 min | SAST + deps + threat model |
| Fix iteration | < 5 min per target | Sandbox + push |
| Total loop (3x) | < 30 min | Wall clock |

---

## 8. Data & Interfaces

### Inputs
| Name | Type | Source | Validation |
|------|------|--------|------------|
| PR diff + full repo | JSON | MCP `get_pull_request`, `get_file_contents` | — |
| All proposals | JSON | `.agent-workflow/<id>/proposals/` | Pydantic models |

### Outputs
| Name | Type | Destination | Format |
|------|------|-------------|--------|
| `SecurityProposal` | JSON | `.agent-workflow/<id>/proposals/security.json` | Pydantic |
| PR security review | Comment | Gitea PR | MCP `pull_request_review_write` |
| Target fixes | Files | Feature branch / docs | MCP writes |

### State Changes
| Store | Change | Trigger |
|-------|--------|---------|
| `proposals/security.json` | Updated each iteration | Security completes |
| `proposals/architect.json` | Updated if design fixes | Architect completes |
| `proposals/coder.json` | Updated if code fixes | Coder completes |
| `proposals/devops.json` | Updated if infra fixes | DevOps completes |
| `state.json` | loop counter incremented | Orchestrator |
| `state.json` | status=AWAITING_USER | Loop cap reached |

---

## 9. Security & Privacy

| Aspect | Requirement |
|--------|-------------|
| Authentication | MCP token |
| Authorization | Security: read PR, write security review; Targets: per their apply modes |
| Data Protection | No secrets in findings; secret redaction on all writes |
| Audit | Security review traceable via Gitea |

---

## 10. Traceability

| Links |
|-------|
| **Requirements**: DESIGN.md §4.1, §5.1, §5.2 |
| **Design**: state-diagram.md (SECURITY_PROPOSE, SEC_FEEDBACK, LOOP_BUDGET_SEC) |
| **Code**: `src/orchestra/agents/security.py`, `src/orchestra/workflow_executor.py::_run_security_phase`, `src/orchestra/workflow_executor.py::_security_arch_coder_interaction`, `src/orchestra/constants.py:53,225,228-231` |
| **Prompts**: `.claude/prompts/security.md` |
| **Tests**: `tests/test_agents.py::test_security_agent` |
| **ADR**: `docs/adr/0001-record-architecture-decisions.md` |

---

## 11. Open Questions / Risks

| ID | Question / Risk | Owner | Status |
|----|-----------------|-------|--------|
| Q1 | Should loop counter be shared across all targets or per-target? | — | Shared (global per security phase) |
| Q2 | Can Security create new ADRs or only flag? | — | Flags; Architect creates ADRs |

---

## 12. Change Log

| Version | Date | Author | Changes |
|---------|------|--------|---------|
| 1.0 | 2026-12-18 | | Initial from DESIGN.md |

# UC-04: Review & Fix Loop

**Version**: 1.0  
**Date**: 2026-12-18  
**Status**: Implemented  
**Priority**: High  

---

## 1. Summary

| Attribute | Value |
|-----------|-------|
| **Actor(s)** | Primary: Reviewer Agent, Coder Agent (autonomous) |
| **Trigger** | UC-03 PR created, state.current_role = reviewer |
| **Preconditions** | Feature branch PR exists; lock held by reviewer |
| **Postconditions** | No blocking findings OR loop cap reached → user pinged |
| **Guarantees** | No human gate; max 3 iterations (MAX_FEEDBACK_LOOPS); direct Coder interaction |

---

## 2. Basic Flow (Happy Path - No Findings)

```plantuml
@startuml
    participant WF as WorkflowExecutor
    participant REV as Reviewer Agent
    participant MCP as MCP Client
    participant GH as Gitea
    participant SM as State Manager
    WF->>REV: run(propose, review)
    REV->>MCP: get_pull_request (diff)
    REV->>MCP: get_file_contents (key files)
    REV->>REV: analyze (quality, security, perf)
    REV->>MCP: pull_request_review_write (comment, approve)
    REV->>SM: write proposals/reviewer.json (findings=[])
    REV-->>WF: ReviewerProposal(approved=true)
    WF->>SM: state=IN_PROGRESS, current_role=devops
    WF->>WF: advance to DevOps
@enduml```

---

## 3. Feedback Loop Flow (Findings Exist)

```plantuml
@startuml
    participant WF as WorkflowExecutor
    participant REV as Reviewer Agent
    participant COD as Coder Agent
    participant SBX as SandboxExecutor
    participant MCP as MCP Client
    participant GH as Gitea
    participant SM as State Manager
    loop while findings AND loops < 3
        WF->>REV: run(propose, review)
        REV->>MCP: fetch PR diff
        REV->>REV: analyze
        REV->>MCP: post review (findings)
        REV->>SM: write reviewer.json
        REV-->>WF: ReviewerProposal(findings=[...])
        WF->>COD: run(apply, fix, findings)
        COD->>SBX: checkout feature branch
        COD->>COD: apply fixes per finding
        COD->>SBX: run tests, lint
        COD->>SBX: git push
        COD->>MCP: update PR
        COD->>SM: write updated coder.json
        COD-->>WF: fix result
        WF->>WF: loops++
    end
    alt loops >= 3
        WF->>GH: comment "MAX_FEEDBACK_LOOPS reached. Unresolved: ..."
        WF->>SM: state=AWAITING_USER (PING_USER_REVIEW)
    else clean
        WF->>SM: current_role=devops
    end
@enduml```

| Step | Actor | Action | System Response |
|------|-------|--------|-----------------|
| 1 | Orchestrator | Invoke Reviewer | — |
| 2 | Reviewer | Fetch PR diff, analyze | — |
| 3 | Reviewer | Post review comment on PR | Findings visible to user |
| 4 | Reviewer | Write `reviewer.json` | — |
| 5 | Orchestrator | If findings & loops < 3 → invoke Coder fix | — |
| 6 | Coder | Apply fixes in sandbox | — |
| 7 | Coder | Run tests, push, update PR | — |
| 8 | Coder | Write updated `coder.json` | — |
| 9 | Orchestrator | Increment loop counter, re-review | — |
| 10 | Loop cap | If loops >= 3: ping user, pause | User must instruct |

---

## 4. Alternative / Error Flows

| Flow | Trigger | Behavior |
|------|---------|----------|
| A1 | Coder fix fails (tests still fail) | Log, continue loop (counts as iteration) |
| A2 | User replies `/orchestra reviewer approve` | Accept remaining findings, advance |
| A3 | User replies `/orchestra coder fix --focus=X` | Restart Coder with guidance |
| E1 | Reviewer agent error | State = FAILED, notify user |
| E2 | Sandbox unavailable | Retry; fail after timeout |

---

## 5. Business Rules & Constraints

| Rule | Description | Enforcement |
|------|-------------|-------------|
| BR-1 | No human approval gate for Reviewer | `REQUIRE_APPROVAL["reviewer"] = false` |
| BR-2 | Direct Reviewer ↔ Coder interaction | Via state files + PR comments, no orchestrator mediation |
| BR-3 | Max 3 iterations | `MAX_FEEDBACK_LOOPS = 3` in constants |
| BR-4 | Loop cap → user ping | Orchestrator posts comment, pauses at PING_USER_REVIEW |
| BR-5 | User can accept residual findings | `/orchestra reviewer approve` skips remaining |
| BR-6 | One loop = fix + re-review | Incremented after Coder push + before next Reviewer run |

---

## 6. Non-Functional Requirements

| NFR | Target | Measurement |
|-----|--------|-------------|
| Review latency | < 3 min | LLM + MCP |
| Fix iteration | < 5 min | Sandbox + push |
| Total loop (3x) | < 24 min | Wall clock |

---

## 7. Data & Interfaces

### Inputs
| Name | Type | Source | Validation |
|------|------|--------|------------|
| PR diff | JSON | MCP `get_pull_request` | — |
| Architect/Coder proposals | JSON | `.agent-workflow/<id>/proposals/` | Pydantic models |

### Outputs
| Name | Type | Destination | Format |
|------|------|-------------|--------|
| `ReviewerProposal` | JSON | `.agent-workflow/<id>/proposals/reviewer.json` | Pydantic |
| PR review | Comment | Gitea PR | MCP `pull_request_review_write` |
| Updated code | Files | Feature branch | Sandbox push |

### State Changes
| Store | Change | Trigger |
|-------|--------|---------|
| `proposals/reviewer.json` | Updated each iteration | Reviewer completes |
| `proposals/coder.json` | Updated each fix | Coder completes |
| `state.json` | loop counter incremented | Orchestrator |
| `state.json` | status=AWAITING_USER | Loop cap reached |

---

## 8. Security & Privacy

| Aspect | Requirement |
|--------|-------------|
| Authentication | MCP token for PR review |
| Authorization | Reviewer: read PR, write review; Coder: write feature branch |
| Data Protection | No secrets in review comments; secret redaction |
| Audit | All review comments traceable via Gitea |

---

## 9. Traceability

| Links |
|-------|
| **Requirements**: DESIGN.md §5.1, §5.2 |
| **Design**: state-diagram.md (REVIEWER_PROPOSE, CODER_FIX, LOOP_BUDGET_REVIEW) |
| **Code**: `src/orchestra/agents/reviewer.py`, `src/orchestra/workflow_executor.py::_run_reviewer_phase`, `src/orchestra/workflow_executor.py::_reviewer_coder_interaction`, `src/orchestra/constants.py:53,225,228` |
| **Prompts**: `.claude/prompts/reviewer.md` |
| **Tests**: `tests/test_agents.py::test_reviewer_agent`, `tests/e2e/test_agent_workflow.py` |
| **ADR**: `docs/adr/0001-record-architecture-decisions.md` |

---

## 10. Open Questions / Risks

| ID | Question / Risk | Owner | Status |
|----|-----------------|-------|--------|
| Q1 | Should loop counter be per-finding or global? | — | Global per phase |
| Q2 | Can user increase MAX_FEEDBACK_LOOPS via config? | — | Not currently; hardcoded in constants |

---

## 11. Change Log

| Version | Date | Author | Changes |
|---------|------|--------|---------|
| 1.0 | 2026-12-18 | | Initial from DESIGN.md |

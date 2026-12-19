# Activity & Sequence Diagrams (Q6)

## Activity Diagram - Overall Workflow

```plantuml
@startuml
' direction: flowchart TD
START([Webhook Received]) --> IDEMPOTENT{Idempotency\nCheck}
IDEMPOTENT --> SKIP[Log & Skip] : Duplicate
IDEMPOTENT --> LOCK{Acquire\nFile Lock} : New
LOCK --> RETRY[Exponential Backoff] : Fail
RETRY --> LOCK
LOCK --> INIT[Init .agent-workflow/\n<issue_id>/] : Success
INIT --> ARCH[Architect Phase]
package "Architect Phase" as ARCH_P {
ARCH_READ[Read Issue &\nRepo Context] --> ARCH_ANALYZE[Analyze\nRequirements]
ARCH_ANALYZE --> ARCH_PROPOSE[Generate\nProposal]
ARCH_PROPOSE --> ARCH_DOCS[Write Docs:\narchitecture/, usecase/]
ARCH_DOCS --> ARCH_DIAG[Generate Activity &\nSequence Diagrams]
ARCH_DIAG --> ARCH_PR[Create Design PR\n(optional)]
ARCH_PR --> ARCH_GUARD{Guardrail:\nStructure & Tech}
ARCH_GUARD --> ARCH_PROPOSE : Fail
ARCH_GUARD --> ARCH_HUMAN{Human Approval\nRequired?} : Pass
ARCH_HUMAN --> ARCH_WAIT[Wait for Approval] : Yes
ARCH_WAIT --> ARCH_DONE : Approve
ARCH_WAIT --> ARCH_PROPOSE : Reject
ARCH_HUMAN --> ARCH_DONE : No
}
ARCH_DONE --> CODER[Coder Phase]
package "Coder Phase" as CODER_P {
CODER_READ[Read Architect\nProposal] --> CODER_PLAN[Create\nImplementation Plan]
CODER_PLAN --> CODER_CLONE[Clone Repo to\nSandbox Workspace]
CODER_CLONE --> CODER_BRANCH[Create Branch\nfeature/issue-<id>]
CODER_BRANCH --> CODER_WRITE[Generate Code via\nClaude CLI in Sandbox]
CODER_WRITE --> CODER_TEST[Run Tests, Lint,\nType-check in Sandbox]
CODER_TEST --> CODER_PR[Create PR to\ndevelop]
CODER_PR --> CODER_GUARD{Guardrail:\nCompile, Test, Lint}
CODER_GUARD --> CODER_PLAN : Fail
CODER_GUARD --> CODER_HUMAN{Human Approval\nRequired?} : Pass
CODER_HUMAN --> CODER_WAIT[Wait for Approval] : Yes
CODER_WAIT --> CODER_DONE : Approve
CODER_WAIT --> CODER_PLAN : Reject
CODER_HUMAN --> CODER_DONE : No
}
CODER_DONE --> REVIEWER[Reviewer Phase]
package "Reviewer Phase - No Human Gate" as REVIEWER_P {
REV_FETCH[Fetch PR Diff] --> REV_RUN[Run Code Review]
REV_RUN --> REV_WRITE[Write Findings to\n.agent-workflow/]
REV_WRITE --> REV_POST[Post Review on PR]
REV_POST --> REV_INTERACT[Direct Interaction\nwith Coder]
REV_INTERACT --> REV_CHECK{Findings\nFixed?}
REV_CHECK --> REV_RUN : No
REV_CHECK --> REV_DONE : Yes
}
REV_DONE --> DEVOPS[DevOps Phase]
package "DevOps Phase" as DEVOPS_P {
DEV_ANALYZE[Analyze Deployment\nNeeds] --> DEV_CI[Generate/Update\nCI Pipeline]
DEV_CI --> DEV_K8S[Generate K8s\nManifests]
DEV_K8S --> DEV_CONFIG[Update Deploy\nConfig]
DEV_CONFIG --> DEV_GUARD{Guardrail:\nConfig Valid?}
DEV_GUARD --> DEV_ANALYZE : Fail
DEV_GUARD --> DEV_HUMAN{Human Approval\nRequired?} : Pass
DEV_HUMAN --> DEV_WAIT[Wait for Approval] : Yes
DEV_WAIT --> DEV_DONE : Approve
DEV_WAIT --> DEV_ANALYZE : Reject
DEV_HUMAN --> DEV_DONE : No
}
DEV_DONE --> SEC[Security Phase]
package "Security Phase - No Human Gate" as SEC_P {
SEC_SCAN[Scan Code &\nSecrets] --> SEC_DEPS[Scan Dependencies]
SEC_DEPS --> SEC_THREAT[Threat Modeling]
SEC_THREAT --> SEC_WRITE[Write Findings to\n.agent-workflow/]
SEC_WRITE --> SEC_POST[Post Security Review]
SEC_POST --> SEC_INTERACT[Direct Interaction\nwith Arch/Coder]
SEC_INTERACT --> SEC_CHECK{Findings\nFixed?}
SEC_CHECK --> SEC_SCAN : No
SEC_CHECK --> SEC_DONE : Yes
}
SEC_DONE --> READY[Ready to Merge]
READY --> USER_MERGE[User Creates PR\ndevelop → main]
USER_MERGE --> CLEANUP_SAND[Cleanup Sandbox\nWorkspace]
CLEANUP_SAND --> CLEANUP_LOCK[Cleanup Locks &\nArchive State]
CLEANUP_LOCK --> END([Complete])
SKIP --> END
' style stripped: style START fill:#e8f5e9,stroke:#2e7d32
' style stripped: style END fill:#c8e6c9,stroke:#2e7d32
' style stripped: style SKIP fill:#ffcdd2,stroke:#c62828
' style stripped: style ARCH_HUMAN fill:#e3f2fd,stroke:#1565c0
' style stripped: style CODER_HUMAN fill:#e3f2fd,stroke:#1565c0
' style stripped: style DEV_HUMAN fill:#e3f2fd,stroke:#1565c0
' style stripped: style REV_INTERACT fill:#e8eaf6,stroke:#3f51b5
' style stripped: style SEC_INTERACT fill:#e8eaf6,stroke:#3f51b5
@enduml```

## Sequence Diagram - Webhook to Completion

```plantuml
@startuml
    participant User
    participant Gitea
    participant Webhook as Webhook Handler
    participant Lock as File Lock
    participant State as .agent-workflow/
    participant Architect
    participant Coder
    participant Sandbox
    participant Reviewer
    participant DevOps
    participant Security
    participant PR as Pull Request

    Note over User,Security: Trigger: User comments `/orchestra architect analyze` on Issue

    User->>Gitea: Comment on Issue
    Gitea->>Webhook: POST /webhook (HMAC verified)
    Webhook->>Webhook: Verify HMAC, check whitelist, anti-loop
    Webhook->>Lock: Acquire lock for issue_id
    alt Lock acquired
        Webhook->>State: Init issue directory
        Webhook->>Architect: Start (async background)
        
        Architect->>State: Read issue context
        Architect->>Gitea: MCP: get_issue, list_pull_requests
        Architect->>Architect: Analyze & generate proposal
        Architect->>State: Write architect.json proposal
        Architect->>Gitea: MCP: create files in docs/architecture/, docs/usecase/
        Architect->>Gitea: MCP: create_pull_request (design PR)
        Architect->>State: Guardrail validation
        alt Human approval required (config)
            Architect->>Gitea: MCP: comment_issue "Waiting for approval"
            User->>Gitea: Approve comment
            Gitea->>Webhook: Trigger next phase
        end
        Architect->>Coder: Handoff (via state)
        
        Coder->>State: Read architect proposal
        Coder->>Sandbox: Create workspace, clone repo
        Coder->>Sandbox: Create feature branch
        Coder->>Sandbox: Claude CLI generate code
        Coder->>Sandbox: Run tests, lint, type-check
        Coder->>Gitea: MCP: create_pull_request to develop
        Coder->>State: Guardrail validation
        alt Human approval required (config)
            Coder->>Gitea: MCP: comment_pr "Waiting for approval"
            User->>Gitea: Approve comment
            Gitea->>Webhook: Trigger next phase
        end
        Coder->>Reviewer: Handoff
        
        Reviewer->>Gitea: MCP: get_pull_request, get_diff
        Reviewer->>Reviewer: Run code review
        Reviewer->>State: Write reviewer.json findings
        Reviewer->>Gitea: MCP: pull_request_review_write (post review)
        loop Direct interaction with Coder
            Reviewer->>Coder: Findings via state/comments
            Coder->>Sandbox: Fix code
            Coder->>Gitea: MCP: push fixes to PR branch
            Reviewer->>Gitea: MCP: get_pull_request (re-check)
        end
        Reviewer->>DevOps: Handoff
        
        DevOps->>State: Read context
        DevOps->>DevOps: Generate CI/CD, K8s, config
        DevOps->>Gitea: MCP: create/update files (.github/workflows/, k8s/)
        DevOps->>State: Guardrail validation
        alt Human approval required (config)
            DevOps->>Gitea: MCP: comment_pr "Waiting for approval"
            User->>Gitea: Approve comment
            Gitea->>Webhook: Trigger next phase
        end
        DevOps->>Security: Handoff
        
        Security->>Gitea: MCP: get_pull_request, get_files
        Security->>Security: Scan code, deps, threat model
        Security->>State: Write security.json findings
        Security->>Gitea: MCP: pull_request_review_write (security review)
        loop Direct interaction with Architect/Coder
            Security->>Architect: Findings via state
            Architect->>Gitea: MCP: update docs/architecture/
            Security->>Coder: Findings via state
            Coder->>Sandbox: Fix vulnerabilities
            Coder->>Gitea: MCP: push fixes
        end
        
        Security->>State: Mark READY_TO_MERGE
        Security->>Gitea: MCP: comment_issue "All gates passed. Ready for develop→main PR"
        
        User->>Gitea: Create PR develop → main (manual)
        User->>Gitea: Merge PR
        Gitea->>Webhook: push event (merged)
        Webhook->>Sandbox: Cleanup workspace
        Webhook->>Lock: Release lock
        Webhook->>State: Archive state
    else Lock failed
        Webhook->>Gitea: MCP: comment_issue "Another workflow running, retry later"
    end
@enduml```

## Sequence Diagram - Direct Interaction (Reviewer ↔ Coder, Security ↔ Arch/Coder)

```plantuml
@startuml
    participant Reviewer
    participant State as .agent-workflow/
    participant Coder
    participant Sandbox
    participant Gitea

    Reviewer->>State: Write findings (reviewer.json)
    Reviewer->>Gitea: Post PR review comment
    
    loop Until findings resolved
        Reviewer->>State: Signal "findings ready for Coder"
        Coder->>State: Read findings
        Coder->>Sandbox: Apply fixes (Claude CLI)
        Coder->>Sandbox: Run tests
        Coder->>Gitea: Push fixes to feature branch
        Coder->>State: Signal "fixes pushed"
        Reviewer->>Gitea: Fetch updated PR diff
        Reviewer->>Reviewer: Re-review changes
        alt Still has issues
            Reviewer->>State: Write new findings
            Reviewer->>Gitea: Post follow-up review
        else All resolved
            Reviewer->>State: Mark REVIEWER_DONE
        end
    end
@enduml```

```plantuml
@startuml
    participant Security
    participant State as .agent-workflow/
    participant Architect
    participant Coder
    participant Sandbox
    participant Gitea

    Security->>State: Write findings (security.json)
    Security->>Gitea: Post security review
    
    loop Until findings resolved
        Security->>State: Signal findings for Architect/Coder
        
        par Architect fixes
            Architect->>State: Read security findings
            Architect->>Gitea: Update docs/architecture/ (threat model, decisions)
            Architect->>State: Signal "architecture updated"
        and Coder fixes
            Coder->>State: Read security findings
            Coder->>Sandbox: Apply security fixes (Claude CLI)
            Coder->>Sandbox: Run security tests
            Coder->>Gitea: Push fixes to feature branch
            Coder->>State: Signal "fixes pushed"
        end
        
        Security->>Gitea: Re-scan PR
        Security->>Security: Verify fixes
        alt Still has vulnerabilities
            Security->>State: Write new findings
            Security->>Gitea: Post follow-up security review
        else All resolved
            Security->>State: Mark SECURITY_DONE
        end
    end
@enduml```
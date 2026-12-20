# Orchestra State Machine - Multi-Role Agent Workflow

```plantuml
@startuml
    [*] --> ISSUE_CREATED: /orchestra command comment

' --- INITIALIZATION ---
    ISSUE_CREATED --> IDEMPOTENCY_CHECK: key = hash(issue_id + comment_id + command)
    IDEMPOTENCY_CHECK --> DUPLICATE_DETECTED: already processed
    IDEMPOTENCY_CHECK --> ACQUIRE_LOCK: new
    DUPLICATE_DETECTED --> [*]: skip, log only

    ACQUIRE_LOCK --> INIT_STATE: file lock acquired
    ACQUIRE_LOCK --> LOCK_FAILED: lock busy
    LOCK_FAILED --> ACQUIRE_LOCK: retry, exponential backoff

    INIT_STATE --> ARCHITECT_PROPOSE: create .agent-workflow issue_id dir

' --- ARCHITECT PHASE ---
    state ARCHITECT_PROPOSE {
        [*] --> ARCH_READ: read issue, repo context
        ARCH_READ --> ARCH_ANALYZE
        ARCH_ANALYZE --> ARCH_DOCS: write docs/architecture + docs/usecases (consolidated)
        ARCH_DOCS --> ARCH_DIAGRAMS: C4, UML, DFD, activity, sequence
        ARCH_DIAGRAMS --> ARCH_ADR: append docs/adr/00NN-*.md
    }

    ARCHITECT_PROPOSE --> GUARDRAIL_ARCH: structure, tech choices valid?
    GUARDRAIL_ARCH --> FAILURE: invalid
    GUARDRAIL_ARCH --> ARCH_HUMAN_REVIEW: valid
    ARCH_HUMAN_REVIEW --> ARCHITECT_DONE: user approves via comment
    ARCH_HUMAN_REVIEW --> ARCHITECT_PROPOSE: changes requested

' --- CODER PHASE ---
    ARCHITECT_DONE --> CODER_PROPOSE
    state CODER_PROPOSE {
        [*] --> CODER_PLAN: read architect proposal
        CODER_PLAN --> CODER_CLONE: sandbox workspace
        CODER_CLONE --> CODER_BRANCH: branch feature/issue-N
        CODER_BRANCH --> CODER_WRITE: Claude CLI in gVisor sandbox
        CODER_WRITE --> CODER_TEST: pytest, ruff, mypy
        CODER_TEST --> CODER_PR: PR into develop
    }

    CODER_PROPOSE --> GUARDRAIL_CODE: compile, test, lint pass?
    GUARDRAIL_CODE --> FAILURE: fail
    GUARDRAIL_CODE --> CODE_HUMAN_REVIEW: pass
    CODE_HUMAN_REVIEW --> REVIEWER_PROPOSE: user approves via comment
    CODE_HUMAN_REVIEW --> CODER_PROPOSE: changes requested

' --- REVIEWER PHASE (autonomous, direct feedback loop, no human gate) ---
    REVIEWER_PROPOSE --> REVIEW_PASSED: no blocking findings
    REVIEWER_PROPOSE --> CODER_FIX: findings, direct handoff, NO human gate
    state CODER_FIX {
        [*] --> FIX_CODE: fix findings on feature branch
        FIX_CODE --> FIX_PUSH: push, update PR
    }
    CODER_FIX --> LOOP_BUDGET_REVIEW
    LOOP_BUDGET_REVIEW --> REVIEWER_PROPOSE: loops_used < MAX_FEEDBACK_LOOPS (3)
    LOOP_BUDGET_REVIEW --> PING_USER_REVIEW: cap reached
    PING_USER_REVIEW --> REVIEWER_PROPOSE: user replies with instruction
    PING_USER_REVIEW --> [*]: user accepts remaining findings

    REVIEW_PASSED --> DEVOPS_PROPOSE

' --- DEVOPS PHASE ---
    state DEVOPS_PROPOSE {
        [*] --> DEVOPS_ANALYZE: deployment needs
        DEVOPS_ANALYZE --> DEVOPS_CI: generate or update CI pipeline
        DEVOPS_CI --> DEVOPS_K8S: manifests if needed
        DEVOPS_K8S --> DEVOPS_CONFIG: deploy config on feature branch
    }

    DEVOPS_PROPOSE --> GUARDRAIL_DEVOPS: config valid, secrets managed?
    GUARDRAIL_DEVOPS --> FAILURE: fail
    GUARDRAIL_DEVOPS --> DEVOPS_HUMAN_REVIEW: pass
    DEVOPS_HUMAN_REVIEW --> SECURITY_PROPOSE: user approves via comment
    DEVOPS_HUMAN_REVIEW --> DEVOPS_PROPOSE: changes requested

' --- SECURITY PHASE (autonomous, direct feedback loops, no human gate) ---
    SECURITY_PROPOSE --> SECURITY_PASSED: no critical findings
    SECURITY_PROPOSE --> SEC_FEEDBACK: findings, direct handoff, NO human gate
    state SEC_FEEDBACK {
        [*] --> SEC_ROUTE: route finding by kind
        SEC_ROUTE --> SEC_TO_ARCH: design or threat-model fix to Architect
        SEC_ROUTE --> SEC_TO_CODER: code fix to Coder
        SEC_ROUTE --> SEC_TO_DEVOPS: infra or config fix to DevOps
    }
    SEC_FEEDBACK --> LOOP_BUDGET_SEC
    LOOP_BUDGET_SEC --> SECURITY_PROPOSE: loops_used < MAX_FEEDBACK_LOOPS (3)
    LOOP_BUDGET_SEC --> PING_USER_SEC: cap reached
    PING_USER_SEC --> SECURITY_PROPOSE: user replies with instruction
    PING_USER_SEC --> [*]: user accepts residual risk

' --- RELEASE GATE (user only) ---
    SECURITY_PASSED --> READY_TO_MERGE: all guardrails passed
    READY_TO_MERGE --> WAIT_USER_MERGE: bot comments PR link, release gate = user merges develop to main
    WAIT_USER_MERGE --> USER_MERGED: user merges develop to main
    WAIT_USER_MERGE --> [*]: user closes issue or TTL archive
    USER_MERGED --> CLEANUP_SANDBOX: delete sandbox workspace
    CLEANUP_SANDBOX --> CLEANUP_LOCKS: release locks, archive state
    CLEANUP_LOCKS --> [*]

' --- FAILURE PATHS ---
    FAILURE --> ROLLBACK_STATE: rollback .agent-workflow state
    ROLLBACK_STATE --> NOTIFY_USER: comment error on issue
    NOTIFY_USER --> [*]

' Styling
' style stripped: classDef waiting fill:#e8f5e9,stroke:#2e7d32;
' style stripped: classDef running fill:#fff3e0,stroke:#ef6c00;
' style stripped: classDef human fill:#e3f2fd,stroke:#1565c0;
' style stripped: classDef guard fill:#fce4ec,stroke:#c2185b;
' style stripped: classDef success fill:#c8e6c9,stroke:#2e7d32;
' style stripped: classDef fail fill:#ffcdd2,stroke:#c62828;
' style stripped: classDef nohuman fill:#e8eaf6,stroke:#3f51b5;
' style stripped: classDef loopcap fill:#fff9c4,stroke:#f9a825;

' style stripped: class ISSUE_CREATED,IDEMPOTENCY_CHECK,ACQUIRE_LOCK,INIT_STATE waiting;
' style stripped: class ARCHITECT_PROPOSE,CODER_PROPOSE,REVIEWER_PROPOSE,DEVOPS_PROPOSE,SECURITY_PROPOSE running;
' style stripped: class ARCH_HUMAN_REVIEW,CODE_HUMAN_REVIEW,DEVOPS_HUMAN_REVIEW human;
' style stripped: class GUARDRAIL_ARCH,GUARDRAIL_CODE,GUARDRAIL_DEVOPS guard;
' style stripped: class ARCHITECT_DONE,REVIEW_PASSED,SECURITY_PASSED,READY_TO_MERGE,USER_MERGED,CLEANUP_SANDBOX,CLEANUP_LOCKS success;
' style stripped: class DUPLICATE_DETECTED,LOCK_FAILED,FAILURE,ROLLBACK_STATE,NOTIFY_USER fail;
' style stripped: class CODER_FIX,SEC_FEEDBACK,SEC_TO_ARCH,SEC_TO_CODER,SEC_TO_DEVOPS nohuman;
' style stripped: class LOOP_BUDGET_REVIEW,LOOP_BUDGET_SEC,PING_USER_REVIEW,PING_USER_SEC loopcap;
@enduml```

---

## Feedback Loops (no human gate)

Reviewer and Security are autonomous: their findings go straight back to the
producing roles. No human approval sits inside a loop.

| Source | Targets | Mechanism | Human gate |
|--------|---------|-----------|------------|
| Reviewer | Coder | findings posted on PR, Coder fixes on feature branch, Reviewer re-reviews | **NO** |
| Security | Architect, Coder, DevOps | finding routed by kind: design/threat-model to Architect, code to Coder, infra/config to DevOps | **NO** |

Defined in `src/orchestra/constants.py`: `AUTONOMOUS_ROLES`, `FEEDBACK_TARGETS`.

## MAX_FEEDBACK_LOOPS Cap

`MAX_FEEDBACK_LOOPS = 3` (`src/orchestra/constants.py`) caps each
Reviewer-Coder and Security-to-role loop.

- One loop = one fix + re-check iteration (Coder fix + re-review, or target-role fix + re-scan).
- While `loops_used < MAX_FEEDBACK_LOOPS`: the loop repeats autonomously.
- When the cap is reached: the bot pings the user with a comment on the issue
  listing the unresolved findings, and the workflow pauses at `PING_USER_*`.
- The workflow resumes only when the user replies with an
  `/orchestra <role> <action>` instruction or accepts the remaining findings.

## Release Gate (user only)

- No role may merge: `merge_pull_request` is in `FORBIDDEN_TOOLS`
  (`src/orchestra/constants.py`).
- When all guardrails pass, the bot posts the `develop -> main` PR link and the
  workflow waits at `WAIT_USER_MERGE`.
- The release gate is the **user merging `develop` into `main`**. The
  `pull_request` webhook event with action `merged`
  (`ALLOWED_PR_ACTIONS = ("merged",)`) then triggers sandbox/lock cleanup.

---

## Cấu trúc docs (Consolidated)

```
docs/
├── README.md                     # Docs index
├── DESIGN.md                     # Approved design document
├── state-diagram.md              # State machine (this file)
├── activity-sequence-diagrams.md # Activity + sequence diagrams
├── architecture/                 # C4 + UML + DFD + deployment
│   ├── overview.md               # C4 context / container / component
│   ├── uml-diagrams.md           # UML class diagram + feedback-loop sequence
│   ├── data-flow.md              # DFD level 0 / level 1
│   └── deployment.md             # Deployment diagram (docker compose + gVisor)
├── usecases/                     # Consolidated use cases (not per-issue)
│   ├── actors.md                 # Actors & responsibilities
│   ├── use-case-diagram.md       # Use case diagram
│   ├── traceability.md           # UC <-> code <-> tests mapping
│   ├── _template.md              # Use case template
│   ├── UC-01-trigger-workflow.md
│   ├── UC-02-architecture-proposal.md
│   ├── UC-03-implement-code.md
│   ├── UC-04-review-fix-loop.md
│   ├── UC-05-prepare-deployment.md
│   ├── UC-06-security-scan-loop.md
│   ├── UC-07-approve-phase.md
│   └── UC-08-merge-release.md
├── database/
│   └── state-store.md            # .agent-workflow file store schema
├── api/
│   └── endpoints.md              # REST endpoints + slash commands
└── adr/                          # Append-only decision records
    ├── README.md                 # ADR process
    └── 0001-record-architecture-decisions.md
```

Docs are **consolidated**: updated in place as the system evolves, never
duplicated per issue. ADRs are **append-only**: an existing ADR file is never
edited; a changed decision gets a new numbered ADR that supersedes the old one.

> Note: `src/orchestra/workflow_executor.py` currently writes runtime-generated
> docs to `docs/usecase/` and `docs/architecture/adr/`; those paths are to be
> aligned with this tree (see `docs/README.md`).

---

## Idempotency Key
```
key = hash(issue_id + comment_id + trigger_command)
```

---

## File-based Lock
```
.agent-workflow/<issue_id>/locks/<role>.lock
Content: { "holder_role": "architect", "acquired_at": "ISO8601", "expires_at": "ISO8601", "pid": 12345 }
```

---

## Human Approval Config
| Role | Require Human Approval |
|------|------------------------|
| Architect | **YES** (configurable) |
| Coder | **YES** (configurable) |
| Reviewer | NO (direct loop with Coder) |
| DevOps | **YES** (configurable) |
| Security | NO (direct loops with Architect/Coder/DevOps) |

Source: `REQUIRE_APPROVAL` in `src/orchestra/constants.py`.

---

## Sandbox Workspace
```
/tmp/orchestra-sandbox/<issue_id>/
├── repo/                 # Cloned repo (shallow clone, branch develop)
├── .claude/              # Claude config for this session
├── workspace/            # Working directory for code generation
└── .agent-workflow/      # Symlink to main .agent-workflow/<issue_id>/
```
**Lifecycle**: Created at CODER_PROPOSE start → Deleted at CLEANUP_SANDBOX
after the user merges `develop` -> `main` (or after TTL / manual `/orchestra cleanup`).

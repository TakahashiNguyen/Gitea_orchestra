# Use Case Diagram

```mermaid
flowchart TB
    %% Actors
    USER((User))
    GITEA((Gitea Server))

    %% Use Cases
    UC1[UC-01: Trigger Workflow]
    UC2[UC-02: Architecture Proposal]
    UC3[UC-03: Implement Code]
    UC4[UC-04: Review & Fix Loop]
    UC5[UC-05: Prepare Deployment]
    UC6[UC-06: Security Scan Loop]
    UC7[UC-07: Approve Phase]
    UC8[UC-08: Merge & Release]

    %% User interactions
    USER --> UC1
    USER --> UC7
    USER --> UC8

    %% Gitea interactions
    GITEA --> UC1
    GITEA --> UC8

    %% Workflow sequence
    UC1 --> UC2
    UC2 --> UC7
    UC7 --> UC3
    UC3 --> UC7
    UC7 --> UC4
    UC4 --> UC3
    UC4 --> UC5
    UC5 --> UC7
    UC7 --> UC6
    UC6 --> UC2
    UC6 --> UC3
    UC6 --> UC5
    UC6 --> UC8

    %% Notes
    subgraph LOOPS [Feedback Loops (Autonomous)]
        UC4 -.->|Reviewer ↔ Coder| UC3
        UC6 -.->|Security → Arch/Coder/DevOps| UC2
        UC6 -.->|Security → Coder| UC3
        UC6 -.->|Security → DevOps| UC5
    end

    subgraph GATES [Human Approval Gates]
        UC7
    end

    subgraph RELEASE [Release Gate (User Only)]
        UC8
    end

    classDef uc fill:#e3f2fd,stroke:#1565c0;
    classDef actor fill:#e8eaf6,stroke:#3f51b5;
    classDef loop fill:#fff9c4,stroke:#f9a825,stroke-dasharray: 5 5;
    classDef gate fill:#e8f5e9,stroke:#2e7d32;
    classDef release fill:#fce4ec,stroke:#c2185b;

    class UC1,UC2,UC3,UC4,UC5,UC6,UC7,UC8 uc;
    class USER,GITEA actor;
    class LOOPS loop;
    class GATES gate;
    class RELEASE release;
```

## Use Case List

| ID | Name | Primary Actor | Trigger | Description |
|----|------|---------------|---------|-------------|
| UC-01 | Trigger Workflow | User | `/orchestra <role> <action>` comment | Webhook received, validated, state initialized |
| UC-02 | Architecture Proposal | Architect | UC-01 complete | Analyze issue, create ADRs, components, diagrams, docs |
| UC-03 | Implement Code | Coder | UC-02 approved | Sandbox setup, implement, test, PR to develop |
| UC-04 | Review & Fix Loop | Reviewer ↔ Coder | UC-03 PR created | Review code, post findings, Coder fixes, re-review (loop ≤ 3) |
| UC-05 | Prepare Deployment | DevOps | UC-04 passed | Generate CI, K8s manifests, config on feature branch |
| UC-06 | Security Scan Loop | Security → Arch/Coder/DevOps | UC-05 complete | SAST, deps, threat model; route findings, fix, re-scan (loop ≤ 3) |
| UC-07 | Approve Phase | User | UC-02, UC-03, UC-05 guardrails pass | User comments `/orchestra <role> approve` to proceed |
| UC-08 | Merge & Release | User | UC-06 passed | User merges develop → main; cleanup sandbox & locks |

## Use Case Relationships

```
UC-01 (Trigger) ──includes──► UC-02 (Architecture)
UC-02 ──includes──► UC-07 (Approve Architect)
UC-07 ──includes──► UC-03 (Implement)
UC-03 ──includes──► UC-07 (Approve Coder)
UC-07 ──includes──► UC-04 (Review Loop)
UC-04 ──extends──► UC-03 (when findings exist)
UC-04 ──includes──► UC-05 (Deploy Prep)
UC-05 ──includes──► UC-07 (Approve DevOps)
UC-07 ──includes──► UC-06 (Security Loop)
UC-06 ──extends──► UC-02, UC-03, UC-05 (when findings exist)
UC-06 ──includes──► UC-08 (Merge & Release)
UC-08 ──extends──► cleanup (sandbox, locks, state archive)
```

## Loop Constraints

| Loop | Max Iterations | Cap Action |
|------|----------------|------------|
| Reviewer → Coder | 3 | Ping user, pause at `PING_USER_REVIEW` |
| Security → Architect | 3 | Ping user, pause at `PING_USER_SEC` |
| Security → Coder | 3 | Ping user, pause at `PING_USER_SEC` |
| Security → DevOps | 3 | Ping user, pause at `PING_USER_SEC` |

Cap defined by `MAX_FEEDBACK_LOOPS = 3` in `src/orchestra/constants.py`.

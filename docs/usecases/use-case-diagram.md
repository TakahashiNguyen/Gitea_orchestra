# Use Case Diagram

```plantuml
@startuml
' direction: flowchart TB
' Actors
actor "User" as USER
actor "Gitea Server" as GITEA
' Use Cases
rectangle "UC-01: Trigger Workflow" as UC1
rectangle "UC-02: Architecture Proposal" as UC2
rectangle "UC-03: Implement Code" as UC3
rectangle "UC-04: Review & Fix Loop" as UC4
rectangle "UC-05: Prepare Deployment" as UC5
rectangle "UC-06: Security Scan Loop" as UC6
rectangle "UC-07: Approve Phase" as UC7
rectangle "UC-08: Merge & Release" as UC8
' User interactions
USER --> UC1
USER --> UC7
USER --> UC8
' Gitea interactions
GITEA --> UC1
GITEA --> UC8
' Workflow sequence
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
' Notes
package "Feedback Loops (Autonomous)" as LOOPS {
UC4 ..> UC3 : Reviewer ↔ Coder
UC6 ..> UC2 : Security → Arch/Coder/DevOps
UC6 ..> UC3 : Security → Coder
UC6 ..> UC5 : Security → DevOps
}
package "Human Approval Gates" as GATES {
' raw: UC7
}
package "Release Gate (User Only)" as RELEASE {
' raw: UC8
}
' style stripped: classDef uc fill:#e3f2fd,stroke:#1565c0;
' style stripped: classDef actor fill:#e8eaf6,stroke:#3f51b5;
' style stripped: classDef loop fill:#fff9c4,stroke:#f9a825,stroke-dasharray: 5 5;
' style stripped: classDef gate fill:#e8f5e9,stroke:#2e7d32;
' style stripped: classDef release fill:#fce4ec,stroke:#c2185b;
' style stripped: class UC1,UC2,UC3,UC4,UC5,UC6,UC7,UC8 uc;
' style stripped: class USER,GITEA actor;
' style stripped: class LOOPS loop;
' style stripped: class GATES gate;
' style stripped: class RELEASE release;
@enduml```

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

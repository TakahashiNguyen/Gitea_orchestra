# C4 Container Diagram

```plantuml
@startuml
package "Orchestra Application" as APP {
    rectangle "Webhook Handler\nFastAPI + HMAC" as WH
    rectangle "File Lock Manager" as LOCK
    rectangle "State Manager\n.agent-workflow/" as STATE

    package "Role Agents" as ROLES {
        rectangle "Architect\nClaude CLI" as ARCH
        rectangle "Coder\nClaude CLI + Sandbox" as CODER
        rectangle "Reviewer\nClaude CLI" as REV
        rectangle "DevOps\nClaude CLI" as DEV
        rectangle "Security\nClaude CLI" as SEC
    }

    rectangle "Sandbox Executor\ngVisor/runsc" as SANDBOX
    rectangle "Gitea MCP Client\nAnthropic SDK" as MCP
}

rectangle "Gitea" as GITEA
database "gVisor Sandbox" as SGV

WH -->|Validate| LOCK
LOCK -->|Acquire| STATE
STATE -->|Init| ARCH
ARCH ..>|Handoff| CODER
CODER -->|Clone/Build/Test| SANDBOX
CODER ..>|Handoff| REV
REV ..>|Direct Interaction| CODER
REV ..>|Handoff| DEV
DEV ..>|Handoff| SEC
SEC ..>|Direct Interaction| ARCH
SEC ..>|Direct Interaction| CODER
SEC ..>|Complete| STATE
STATE ..>|Cleanup| SANDBOX
ROLES --> MCP
MCP --> GITEA
@enduml
```

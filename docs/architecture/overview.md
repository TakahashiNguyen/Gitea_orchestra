# Architecture Overview (C4)

## C4 Context Diagram

```plantuml
@startuml
left to right direction
package "External" as EXT {
rectangle "User Gitea Web UI" as USER
rectangle "Gitea Server Webhooks + MCP" as GITEA
}
package "Gitea Orchestra" as SYS {
rectangle "Orchestra Application" as APP
}
USER --> GITEA : Slash Command /orchestra ...
GITEA --> APP : POST /webhook
APP --> GITEA : MCP Tools
APP ..> SGV[(gVisor\nSandbox)] : Sandbox
' style stripped: classDef ext fill:#e8eaf6,stroke:#3f51b5;
' style stripped: classDef sys fill:#c8e6c9,stroke:#2e7d32;
' style stripped: classDef sandbox fill:#fff3e0,stroke:#ef6c00;
' style stripped: class USER,GITEA ext;
' style stripped: class APP sys;
' style stripped: class SGV sandbox;
@enduml```

**System Boundary**: Orchestra Application receives webhooks, runs agents in
sandboxes, and acts on Gitea via MCP.

---

## C4 Container Diagram

```plantuml
@startuml
' direction: flowchart TB
package "Orchestra Application" as APP {
rectangle "Webhook Handler FastAPI + HMAC" as WH
rectangle "File Lock Manager" as LOCK
rectangle "State Manager .agent-workflow/" as STATE
package "Role Agents" as ROLES {
rectangle "Architect Claude CLI" as ARCH
rectangle "Coder Claude CLI + Sandbox" as CODER
rectangle "Reviewer Claude CLI" as REV
rectangle "DevOps Claude CLI" as DEV
rectangle "Security Claude CLI" as SEC
}
rectangle "Sandbox Executor gVisor/runsc" as SANDBOX
rectangle "Gitea MCP Client Anthropic SDK" as MCP
}
WH --> LOCK : Validate
LOCK --> STATE : Acquire
STATE --> ARCH : Init
ARCH ..> CODER : Handoff
CODER --> SANDBOX : Clone/Build/Test
CODER ..> REV : Handoff
REV ..> CODER : Direct Interaction
REV ..> DEV : Handoff
DEV ..> SEC : Handoff
SEC ..> ARCH : Direct Interaction
SEC ..> CODER : Direct Interaction
SEC ..> STATE : Complete
STATE ..> SANDBOX : Cleanup
ROLES --> MCP
MCP --> GITEA[(Gitea)]
' style stripped: classDef fastapi fill:#e3f2fd,stroke:#1565c0;
' style stripped: classDef role fill:#fff3e0,stroke:#ef6c00;
' style stripped: classDef infra fill:#e8f5e9,stroke:#2e7d32;
' style stripped: classDef state fill:#fce4ec,stroke:#c2185b;
' style stripped: classDef external fill:#e8eaf6,stroke:#3f51b5;
' style stripped: class WH fastapi;
' style stripped: class ARCH,CODER,REV,DEV,SEC role;
' style stripped: class SANDBOX,MCP infra;
' style stripped: class LOCK,STATE state;
' style stripped: class GITEA external;
@enduml```

---

## C4 Component Diagram (Role Internals)

```plantuml
@startuml
' direction: flowchart TB
package "Role Agent (per phase)" as ROLE {
rectangle "Propose Mode read-only MCP tools" as PROP
rectangle "Apply Mode write MCP tools" as APPLY
rectangle "Claude Code SDK claude-code-sdk Python" as SDK
rectangle ".claude/prompts/<role>.md" as PROMPT
}
PROP --> SDK : loads
APPLY --> SDK : loads
SDK --> PROMPT : reads
SDK --> PROP : calls
SDK --> APPLY : calls
' style stripped: classDef mode fill:#e3f2fd,stroke:#1565c0;
' style stripped: classDef sdk fill:#fff3e0,stroke:#ef6c00;
' style stripped: classDef prompt fill:#e8f5e9,stroke:#2e7d32;
' style stripped: class PROP,APPLY mode;
' style stripped: class SDK sdk;
' style stripped: class PROMPT prompt;
@enduml```

---

## Technology Stack

| Layer | Technology | Purpose |
|-------|------------|---------|
| Web Framework | FastAPI (async) | Webhook handler, REST endpoints |
| Configuration | Pydantic Settings v2 (`src/config.py`) | Env-validated settings |
| LLM Execution | Claude Code CLI (`claude-code-sdk`) | Agent execution |
| Sandbox | gVisor (`runsc`) | Isolation for Coder |
| MCP Client | Anthropic SDK `async_mcp_tool` + Gitea MCP Server | Gitea operations |
| State Storage | File-based JSON/Markdown (`.agent-workflow/`) | Persistent workflow state |
| Locking | File-based (`.agent-workflow/<issue_id>/locks/`) | Per-role mutual exclusion |
| Observability | structlog, Prometheus, OpenTelemetry | Logs, metrics, traces |
| Testing | pytest, pytest-asyncio | Unit + integration tests |

---

## Deployment Topology (summary)

```plantuml
@startuml
' direction: flowchart TB
package "Docker Compose" as DOCKER {
rectangle "Gitea 28.4 SQLite" as GIT
rectangle "Redis 7-alpine" as REDIS
rectangle "ai-orchestra-runner FastAPI + gVisor" as RUNNER
}
RUNNER ..> SAND[(Sandbox\nWorkspaces)] : runsc
RUNNER --> GIT : MCP
RUNNER --> REDIS : Locks/Queue
RUNNER --> FS[(Host FS\n.agent-workflow/)] : State
' style stripped: classDef svc fill:#e3f2fd,stroke:#1565c0;
' style stripped: classDef data fill:#e8f5e9,stroke:#2e7d32;
' style stripped: classDef sandbox fill:#fff3e0,stroke:#ef6c00;
' style stripped: class GIT,REDIS,RUNNER svc;
' style stripped: class FS data;
' style stripped: class SAND sandbox;
@enduml```

Full deployment diagram: [deployment.md](deployment.md).

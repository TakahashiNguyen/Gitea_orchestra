# Architecture Overview (C4)

## C4 Context Diagram

```mermaid
flowchart LR
    subgraph EXT [External]
        USER[User\nGitea Web UI]
        GITEA[Gitea Server\nWebhooks + MCP]
    end

    subgraph SYS [Gitea Orchestra]
        APP[Orchestra Application]
    end

    USER -->|Slash Command\n/orchestra ...| GITEA
    GITEA -->|POST /webhook| APP
    APP -->|MCP Tools| GITEA
    APP -.->|Sandbox| SGV[(gVisor\nSandbox)]

    classDef ext fill:#e8eaf6,stroke:#3f51b5;
    classDef sys fill:#c8e6c9,stroke:#2e7d32;
    classDef sandbox fill:#fff3e0,stroke:#ef6c00;

    class USER,GITEA ext;
    class APP sys;
    class SGV sandbox;
```

**System Boundary**: Orchestra Application receives webhooks, runs agents in
sandboxes, and acts on Gitea via MCP.

---

## C4 Container Diagram

```mermaid
flowchart TB
    subgraph APP [Orchestra Application]
        WH[Webhook Handler\nFastAPI + HMAC]
        LOCK[File Lock Manager]
        STATE[State Manager\n.agent-workflow/]
        
        subgraph ROLES [Role Agents]
            ARCH[Architect\nClaude CLI]
            CODER[Coder\nClaude CLI + Sandbox]
            REV[Reviewer\nClaude CLI]
            DEV[DevOps\nClaude CLI]
            SEC[Security\nClaude CLI]
        end
        
        SANDBOX[Sandbox Executor\ngVisor/runsc]
        MCP[Gitea MCP Client\nAnthropic SDK]
    end

    WH -->|Validate| LOCK
    LOCK -->|Acquire| STATE
    STATE -->|Init| ARCH
    ARCH -.->|Handoff| CODER
    CODER -->|Clone/Build/Test| SANDBOX
    CODER -.->|Handoff| REV
    REV -.->|Direct Interaction| CODER
    REV -.->|Handoff| DEV
    DEV -.->|Handoff| SEC
    SEC -.->|Direct Interaction| ARCH
    SEC -.->|Direct Interaction| CODER
    SEC -.->|Complete| STATE
    STATE -.->|Cleanup| SANDBOX
    ROLES --> MCP
    MCP --> GITEA[(Gitea)]

    classDef fastapi fill:#e3f2fd,stroke:#1565c0;
    classDef role fill:#fff3e0,stroke:#ef6c00;
    classDef infra fill:#e8f5e9,stroke:#2e7d32;
    classDef state fill:#fce4ec,stroke:#c2185b;
    classDef external fill:#e8eaf6,stroke:#3f51b5;

    class WH fastapi;
    class ARCH,CODER,REV,DEV,SEC role;
    class SANDBOX,MCP infra;
    class LOCK,STATE state;
    class GITEA external;
```

---

## C4 Component Diagram (Role Internals)

```mermaid
flowchart TB
    subgraph ROLE [Role Agent (per phase)]
        PROP[Propose Mode\nread-only MCP tools]
        APPLY[Apply Mode\nwrite MCP tools]
        SDK[Claude Code SDK\nclaude-code-sdk Python]
        PROMPT[.claude/prompts/<role>.md]
    end

    PROP -->|loads| SDK
    APPLY -->|loads| SDK
    SDK -->|reads| PROMPT
    SDK -->|calls| PROP
    SDK -->|calls| APPLY

    classDef mode fill:#e3f2fd,stroke:#1565c0;
    classDef sdk fill:#fff3e0,stroke:#ef6c00;
    classDef prompt fill:#e8f5e9,stroke:#2e7d32;

    class PROP,APPLY mode;
    class SDK sdk;
    class PROMPT prompt;
```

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

```mermaid
flowchart TB
    subgraph DOCKER [Docker Compose]
        GIT[Gitea 28.4\nSQLite]
        REDIS[Redis 7-alpine]
        RUNNER[ai-orchestra-runner\nFastAPI + gVisor]
    end

    RUNNER -.->|runsc| SAND[(Sandbox\nWorkspaces)]
    RUNNER -->|MCP| GIT
    RUNNER -->|Locks/Queue| REDIS
    RUNNER -->|State| FS[(Host FS\n.agent-workflow/)]

    classDef svc fill:#e3f2fd,stroke:#1565c0;
    classDef data fill:#e8f5e9,stroke:#2e7d32;
    classDef sandbox fill:#fff3e0,stroke:#ef6c00;

    class GIT,REDIS,RUNNER svc;
    class FS data;
    class SAND sandbox;
```

Full deployment diagram: [deployment.md](deployment.md).

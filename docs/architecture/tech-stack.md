# Technology Stack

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

```plantuml
@startuml
left to right direction
rectangle "FastAPI (async)\nWeb Framework" as FW
rectangle "Pydantic Settings v2\n(src/config.py)" as CFG
rectangle "Claude Code CLI\n(claude-code-sdk)" as LLM
rectangle "gVisor (runsc)\nSandbox" as SBC
rectangle "Anthropic SDK\n+ Gitea MCP Server" as MCP
database "File-based JSON/Markdown\n(.agent-workflow/)" as STORE
database "File-based Locks\n(<id>/locks/)" as LOCK
rectangle "structlog\nPrometheus\nOpenTelemetry" as OBS
rectangle "pytest\npytest-asyncio" as TEST

FW --> CFG
LLM --> MCP
SBC ..> LLM
STORE ..> LOCK
OBS ..> FW
TEST ..> FW
@enduml
```

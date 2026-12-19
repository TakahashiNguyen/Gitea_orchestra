# Deployment Diagram

## Docker Compose Topology

```plantuml
@startuml
' direction: flowchart TB
package "Host Machine" as HOST {
database "Host FS .agent-workflow/" as FS
rectangle "/var/run/docker.sock" as DOCKER_SOCK
}
package "Docker Compose Network: orchestra-network" as COMPOSE {
package "gitea:3000" as GITEA_SVC {
rectangle "Gitea 28.4" as GIT_APP
database "SQLite /data/gitea/gitea.db" as GIT_DB
}
package "redis:6379" as REDIS_SVC {
rectangle "Redis 7-alpine" as REDIS_APP
database "Redis DB 0" as REDIS_DB
}
package "ai-orchestra-runner:5678" as RUNNER_SVC {
rectangle "FastAPI App" as RUNNER_APP
rectangle "SandboxExecutor" as SANDBOX_EXEC
package "gVisor Sandboxes (ephemeral)" as SANDBOXES {
rectangle "/tmp/orchestra-sandbox/issue-1/" as SAND1
rectangle "/tmp/orchestra-sandbox/issue-2/" as SAND2
rectangle "..." as SANDN
}
}
}
' Connections
GIT_APP --> GIT_DB
REDIS_APP --> REDIS_DB
RUNNER_APP --> GITEA_SVC : MCP HTTP
RUNNER_APP --> REDIS_SVC : Locks/Queue
RUNNER_APP --> FS : State I/O
RUNNER_APP --> DOCKER_SOCK : Docker API
RUNNER_APP ..> SANDBOXES : runsc
SANDBOXES ..> GITEA_SVC : git push
SANDBOXES ..> FS : state symlink
' style stripped: classDef svc fill:#e3f2fd,stroke:#1565c0;
' style stripped: classDef db fill:#e8f5e9,stroke:#2e7d32;
' style stripped: classDef host fill:#e8eaf6,stroke:#3f51b5;
' style stripped: classDef sandbox fill:#fff3e0,stroke:#ef6c00;
' style stripped: class GIT_APP,REDIS_APP,RUNNER_APP svc;
' style stripped: class GIT_DB,REDIS_DB db;
' style stripped: class FS,DOCKER_SOCK host;
' style stripped: class SANDBOXES sandbox;
@enduml```

---

## Service Details

### Gitea (gitea:3000)
- **Image**: `gitea/gitea:28.4`
- **Database**: SQLite at `/data/gitea/gitea.db` (volume `gitea-data`)
- **Config**: `/etc/gitea` (volume `gitea-config`)
- **Ports**: 3000 (HTTP), 22 (SSH)
- **Webhook**: Points to `http://ai-orchestra-runner:5678/webhook`
- **MCP Server**: Runs in same container, accessible at `http://gitea:3000/mcp`

### Redis (redis:6379)
- **Image**: `redis:7-alpine`
- **DB**: Database 0 (volume `redis-data`)
- **Usage**: Distributed locking, task queue, pub/sub for multi-instance runner

### AI Orchestra Runner (ai-orchestra-runner:5678)
- **Build**: Local `Dockerfile`
- **Ports**: 5678 (FastAPI)
- **Volumes**:
  - `runner-workspace` → `/workspace` (sandbox base)
  - `./skills` → `/app/skills:ro` (agent skills)
  - `/var/run/docker.sock` → `/var/run/docker.sock:ro` (for gVisor)
- **Security**: `seccomp:unconfined` (required for `runsc` re-exec)
- **Health**: `curl -sf http://localhost:5678/healthz`

---

## Sandbox Architecture

```plantuml
@startuml
' direction: flowchart TB
package "ai-orchestra-runner" as RUNNER_CONTAINER {
rectangle "SandboxExecutor" as SANDBOX_EXEC
package "Issue 1 Workspace" as ISSUE_1 {
rectangle "repo/ shallow clone develop" as REPO1
WS1[workspace/ --> repo/]
STATE_SYMLINK1[.agent-workflow/ --> host FS]
rectangle ".claude/ minimal config" as CLAUDE1
}
package "Issue N Workspace" as ISSUE_N {
rectangle "repo/" as REPON
rectangle "workspace/" as WSN
rectangle ".agent-workflow/" as STATE_SYMLINKN
rectangle ".claude/" as CLAUDEN
}
}
HOST_FS[(Host FS\n.agent-workflow/)] <--symlink --> STATE_SYMLINK1
HOST_FS <--symlink --> STATE_SYMLINKN
SANDBOX_EXEC --> ISSUE_1 : runsc run
SANDBOX_EXEC --> ISSUE_N : runsc run
' style stripped: classDef exec fill:#e3f2fd,stroke:#1565c0;
' style stripped: classDef ws fill:#fff3e0,stroke:#ef6c00;
' style stripped: classDef host fill:#e8eaf6,stroke:#3f51b5;
' style stripped: class SANDBOX_EXEC exec;
' style stripped: class REPO1,WS1,STATE_SYMLINK1,CLAUDE1,REPON,WSN,STATE_SYMLINKN,CLAUDEN ws;
' style stripped: class HOST_FS host;
@enduml```

### Sandbox Filesystem Layout

```
/tmp/orchestra-sandbox/<issue_id>/
├── repo/                      # Shallow clone of target repo (branch: develop)
│   ├── .git/
│   ├── src/
│   ├── tests/
│   └── ...
├── workspace/                 # Symlink -> repo/ (working directory)
├── .agent-workflow/           # Symlink -> host .agent-workflow/<issue_id>/
│   ├── state.json
│   ├── context.md
│   ├── proposals/
│   ├── locks/
│   └── history/
└── .claude/                   # Minimal Claude CLI config (NO tokens)
    └── settings.json
```

**Lifecycle**:
1. Created at CODER_PROPOSE start (`SandboxExecutor.setup_workspace`)
2. Used for all Coder/DevOps/Security sandbox work
3. Deleted at CLEANUP_SANDBOX after user merges `develop` -> `main`
   (triggered by `pull_request` webhook with `action: merged`)

---

## Network Flows

| From | To | Protocol | Purpose |
|------|-----|----------|---------|
| User Browser | Gitea:3000 | HTTPS | Web UI, slash commands |
| Gitea | Runner:5678 | HTTP | Webhook POST `/webhook` |
| Runner | Gitea:3000 | HTTP | MCP tool calls (REST) |
| Runner | Redis:6379 | RESP | Locks, queue, pub/sub |
| Runner | Host FS | POSIX | `.agent-workflow/` state |
| Runner | Docker Socket | HTTP | gVisor sandbox management |
| Sandbox | Gitea:3000 | HTTPS | `git push` (feature branch) |
| Sandbox | Host FS | POSIX | Symlinked state access |

---

## Ports Summary

| Service | Internal | External (Host) | Protocol |
|---------|----------|-----------------|----------|
| Gitea HTTP | 3000 | `${GITEA_HTTP_PORT}` (default 3000) | HTTP |
| Gitea SSH | 22 | `${GITEA_SSH_PORT}` (default 2222) | SSH |
| Redis | 6379 | (internal only) | RESP |
| Runner | 5678 | `${RUNNER_PORT}` (default 5678) | HTTP |
| Sandbox | (ephemeral) | (none) | gVisor internal |

---

## Volumes

| Volume | Mount Point | Purpose |
|--------|-------------|---------|
| `gitea-data` | `/data` | Gitea SQLite DB, repos, attachments |
| `gitea-config` | `/etc/gitea` | Gitea config (`app.ini`) |
| `redis-data` | `/data` | Redis persistence |
| `runner-workspace` | `/workspace` | Sandbox base directory |
| (bind) `./skills` | `/app/skills:ro` | Agent skill definitions |
| (bind) `/var/run/docker.sock` | `/var/run/docker.sock:ro` | Docker API for `runsc` |

---

## Health Checks

| Service | Check | Interval | Timeout | Retries | Start Period |
|---------|-------|----------|---------|---------|--------------|
| Gitea | `wget -q --spider http://localhost:3000/api/healthz` | 30s | 10s | 3 | 40s |
| Redis | `redis-cli ping` | 30s | 10s | 3 | 10s |
| Runner | `curl -sf http://localhost:5678/healthz` | 30s | 10s | 3 | 30s |

---

## Environment Variables (Runner)

Key variables injected into `ai-orchestra-runner`:

| Variable | Source | Purpose |
|----------|--------|---------|
| `GITEA_URL` | compose | `http://gitea:3000` |
| `GITEA_TOKEN` / `GITEA_RUNNER_TOKEN` | `.env` | Gitea PAT for MCP |
| `GITEA_WEBHOOK_SECRET` | `.env` | HMAC verification |
| `ANTHROPIC_API_KEY` | `.env` | Claude API access |
| `CLAUDE_MODEL` | `.env` | Model selector (e.g., `claude-sonnet-5-5`) |
| `REDIS_URL` | compose | `redis://redis:6379/0` |
| `SANDBOX_RUNTIME` | compose | `runsc` |
| `SANDBOX_WORKSPACE` | compose | `/workspace` |
| `OTEL_ENABLED` | `.env` | OpenTelemetry toggle |

---

## Failure Domains

| Component Failure | Impact | Mitigation |
|-------------------|--------|------------|
| Gitea down | No webhooks, no MCP | Gitea SQLite is single-node; HA not configured |
| Redis down | No locks, no queue | Redis is single-node; use `orchestra_max_concurrent_jobs=1` |
| Runner down | No processing | Single replica; restart policy `unless-stopped` |
| gVisor (`runsc`) unavailable | Coder/DevOps/Security fail | Mock sandbox mode for tests (`LLM_MOCK=true`) |
| Host FS full | State write fails | TTL cleanup, monitoring |

---

## Scaling Notes

- **Runner**: Single instance (file locks on host FS require single writer).
  For HA: move locks to Redis, run multiple runners behind load balancer.
- **Sandbox**: One per issue, created on-demand, cleaned up after merge.
  Max concurrent: `orchestra_max_concurrent_jobs` (default 3).
- **Gitea**: Single SQLite instance. For scale: PostgreSQL + Gitea HA.
